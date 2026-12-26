import asyncio
import csv
import io
import json
import os
import random
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import uvicorn
from fastapi import BackgroundTasks, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from comfy_client import (
    COMFY_OUTPUT_DIR,
    COMFY_TEMP_DIR,
    NEGATIVE_PROMPT,
    OLLAMA_MODEL,
    GenerationCancelled,
    comfy_client,
)
from prompt_loader import load_prompts_from_bytes

APP_PORT = int(os.getenv("APP_PORT", "17888"))
STATIC_DIR = Path(__file__).resolve().parent / "static"

COMFY_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
COMFY_TEMP_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/outputs", StaticFiles(directory=str(COMFY_OUTPUT_DIR)), name="outputs")
templates = Jinja2Templates(directory=str(STATIC_DIR))

sse_clients: List[asyncio.Queue] = []
generated_prompts_cache: List[Dict] = []
job_state: Dict = {
    "status": "idle",
    "total": 0,
    "completed": 0,
    "images": [],
    "error": None,
    "cancel_requested": False,
}


def is_cancel_requested() -> bool:
    return bool(job_state.get("cancel_requested"))


async def sse_event(event: str, data: dict):
    for q in list(sse_clients):
        await q.put(f"event: {event}\ndata: {json.dumps(data)}\n\n")


def public_image_url(img_path: Path) -> str:
    resolved = img_path.resolve()
    for prefix, base in (("output", COMFY_OUTPUT_DIR), ("temp", COMFY_TEMP_DIR)):
        try:
            rel = resolved.relative_to(base.resolve())
            return f"/api/image/{prefix}/{rel.as_posix()}"
        except ValueError:
            continue
    return f"/api/image/output/{img_path.name}"


def resolve_image_file(kind: str, file_path: str) -> Path:
    base = COMFY_TEMP_DIR if kind == "temp" else COMFY_OUTPUT_DIR
    candidate = (base / file_path).resolve()
    if not str(candidate).startswith(str(base.resolve())):
        raise FileNotFoundError(file_path)
    if not candidate.is_file():
        raise FileNotFoundError(file_path)
    return candidate


def image_file_from_public_url(url: str) -> Path:
    prefix = "/api/image/"
    if not url.startswith(prefix):
        raise FileNotFoundError(url)
    kind, _, file_path = url[len(prefix) :].partition("/")
    if not kind or not file_path:
        raise FileNotFoundError(url)
    return resolve_image_file(kind, file_path)


@app.get("/api/health")
async def api_health():
    return {"status": "ok", "port": APP_PORT}


@app.get("/api/status")
async def api_status():
    return JSONResponse(job_state)


@app.get("/api/image/{kind}/{file_path:path}")
async def api_image(kind: str, file_path: str):
    try:
        path = resolve_image_file(kind, file_path)
    except FileNotFoundError:
        return JSONResponse({"status": "error", "message": "image not found"}, status_code=404)
    return FileResponse(path)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.post("/api/preview")
async def api_preview(file: UploadFile = File(...)):
    content = await file.read()
    try:
        prompts = load_prompts_from_bytes(file.filename or "", content)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)
    return JSONResponse(
        {
            "filename": file.filename,
            "count": len(prompts),
            "prompts": [item["prompt"][:120] for item in prompts[:8]],
        }
    )


@app.post("/api/generate")
async def api_generate(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    batch_per_prompt: int = Form(1),
):
    if job_state["status"] == "running":
        return JSONResponse({"status": "error", "message": "Generate masih berjalan"}, status_code=409)

    content = await file.read()
    try:
        prompts = load_prompts_from_bytes(file.filename or "", content)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)

    batch_per_prompt = max(1, batch_per_prompt)
    total = len(prompts) * batch_per_prompt
    job_state.update(
        {
            "status": "running",
            "total": total,
            "completed": 0,
            "images": [],
            "error": None,
            "cancel_requested": False,
        }
    )
    print(f"[generate] start file={file.filename} prompts={len(prompts)} total={total}", flush=True)
    await sse_event(
        "start",
        {
            "total": total,
            "num_prompts": len(prompts),
            "batch_per_prompt": batch_per_prompt,
            "filename": file.filename,
        },
    )
    background_tasks.add_task(run_generation, prompts, batch_per_prompt)
    return JSONResponse({"status": "started", "total": total, "num_prompts": len(prompts)})


@app.post("/api/generate-prompts")
async def api_generate_prompts(request: Request):
    global generated_prompts_cache
    body = await request.json()
    count = max(1, min(30, int(body.get("count", 5))))
    theme = str(body.get("theme", "") or "").strip()
    width = int(body.get("width", 1024))
    height = int(body.get("height", 1792))
    model = str(body.get("model") or OLLAMA_MODEL).strip()

    try:
        prompts = await comfy_client.generate_prompts(
            count=count,
            theme=theme,
            width=width,
            height=height,
            model=model,
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)

    generated_prompts_cache = prompts
    return JSONResponse({"status": "ok", "count": len(prompts), "prompts": prompts})


@app.get("/api/download-prompts")
async def api_download_prompts():
    if not generated_prompts_cache:
        return JSONResponse({"status": "error", "message": "Belum ada prompt yang di-generate"}, status_code=404)

    fieldnames = [
        "prompt",
        "negative_prompt",
        "width",
        "height",
        "steps",
        "cfg",
        "sampler",
        "scheduler",
        "seed",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for item in generated_prompts_cache:
        writer.writerow({k: item.get(k, "") for k in fieldnames})

    filename = f"wallpaper-prompts-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/generate-from-prompts")
async def api_generate_from_prompts(request: Request, background_tasks: BackgroundTasks):
    if job_state["status"] == "running":
        return JSONResponse({"status": "error", "message": "Generate masih berjalan"}, status_code=409)

    body = await request.json()
    raw_prompts = body.get("prompts") or []
    batch_per_prompt = max(1, int(body.get("batch_per_prompt", 1)))

    prompts: List[Dict] = []
    for item in raw_prompts:
        if not isinstance(item, dict):
            continue
        text = str(item.get("prompt", "")).strip()
        if not text:
            continue
        prompts.append(
            {
                "prompt": text,
                "negative_prompt": str(item.get("negative_prompt") or NEGATIVE_PROMPT),
                "width": int(item.get("width") or 1024),
                "height": int(item.get("height") or 1792),
                "steps": int(item.get("steps") or 25),
                "cfg": float(item.get("cfg") or 1.0),
                "sampler": str(item.get("sampler") or "euler"),
                "scheduler": str(item.get("scheduler") or "simple"),
                "seed": int(item.get("seed") if item.get("seed") is not None else -1),
            }
        )

    if not prompts:
        return JSONResponse({"status": "error", "message": "Daftar prompt kosong"}, status_code=400)

    total = len(prompts) * batch_per_prompt
    job_state.update(
        {
            "status": "running",
            "total": total,
            "completed": 0,
            "images": [],
            "error": None,
            "cancel_requested": False,
        }
    )
    print(f"[generate] start from-prompts prompts={len(prompts)} total={total}", flush=True)
    await sse_event(
        "start",
        {
            "total": total,
            "num_prompts": len(prompts),
            "batch_per_prompt": batch_per_prompt,
            "filename": "comfyui-ollama-prompts",
        },
    )
    background_tasks.add_task(run_generation, prompts, batch_per_prompt)
    return JSONResponse({"status": "started", "total": total, "num_prompts": len(prompts)})


@app.post("/api/cancel")
async def api_cancel():
    if job_state["status"] != "running":
        return JSONResponse({"status": "error", "message": "Tidak ada generate yang berjalan"}, status_code=409)
    job_state["cancel_requested"] = True
    print("[generate] cancel requested", flush=True)
    await comfy_client.cancel_all()
    await sse_event("cancelling", {"completed": job_state["completed"], "total": job_state["total"]})
    return JSONResponse({"status": "cancelling", "completed": job_state["completed"]})


@app.get("/api/download-all")
async def api_download_all():
    images = job_state.get("images") or []
    if not images:
        return JSONResponse({"status": "error", "message": "Belum ada gambar untuk diunduh"}, status_code=404)

    buffer = io.BytesIO()
    used_names = set()
    added = 0
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, item in enumerate(images, start=1):
            try:
                path = image_file_from_public_url(item.get("path", ""))
            except FileNotFoundError:
                continue
            name = path.name
            if name in used_names:
                name = f"{index:03d}_{name}"
            used_names.add(name)
            archive.write(path, arcname=name)
            added += 1

    if added == 0:
        return JSONResponse({"status": "error", "message": "File gambar tidak ditemukan"}, status_code=404)

    buffer.seek(0)
    filename = f"wallpapers-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def run_generation(prompts: List[dict], batch_per_prompt: int):
    try:
        total = len(prompts) * batch_per_prompt

        for prompt_data in prompts:
            for _batch in range(batch_per_prompt):
                if is_cancel_requested():
                    raise GenerationCancelled()
                job = dict(prompt_data)
                if int(job.get("seed", -1)) < 0:
                    job["seed"] = random.randint(1, 2**32 - 1)
                print(f"[generate] queue seed={job['seed']}", flush=True)
                images = await comfy_client.generate(job, should_cancel=is_cancel_requested)
                for img_path in images:
                    item = {
                        "index": job_state["completed"] + 1,
                        "total": total,
                        "path": public_image_url(img_path),
                        "prompt": job["prompt"][:100] + "...",
                        "hash": img_path.name,
                    }
                    job_state["images"].append(item)
                    job_state["completed"] = item["index"]
                    print(f"[generate] image {item['index']}/{total} {item['path']}", flush=True)
                    await sse_event("image", item)

        job_state["status"] = "complete"
        print(f"[generate] complete {job_state['completed']}", flush=True)
        await sse_event("complete", {"total": job_state["completed"]})
    except GenerationCancelled:
        job_state["status"] = "cancelled"
        job_state["error"] = None
        print(f"[generate] cancelled after {job_state['completed']}", flush=True)
        await sse_event("cancelled", {"total": job_state["completed"]})
    except Exception as e:
        if is_cancel_requested():
            job_state["status"] = "cancelled"
            job_state["error"] = None
            print(f"[generate] cancelled after {job_state['completed']}: {e}", flush=True)
            await sse_event("cancelled", {"total": job_state["completed"]})
        else:
            job_state["status"] = "error"
            job_state["error"] = str(e)
            print(f"[generate] error {e}", flush=True)
            await sse_event("job-error", {"message": str(e)})
    finally:
        job_state["cancel_requested"] = False


@app.get("/api/stream")
async def sse_stream(request: Request):
    queue = asyncio.Queue()
    sse_clients.append(queue)

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15)
                    yield data
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if queue in sse_clients:
                sse_clients.remove(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/upload-selected")
async def api_upload_selected(request: Request):
    data = await request.json()
    hashes = data.get("hashes", [])
    results = []
    for h in hashes:
        results.append(
            {
                "hash": h,
                "status": "mock_uploaded",
                "gcs_path": f"gs://mock-bucket/{h}.png",
            }
        )
    return JSONResponse({"results": results})


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=APP_PORT)
