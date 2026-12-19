import asyncio
import json
import os
import random
from pathlib import Path
from typing import List

import uvicorn
from fastapi import BackgroundTasks, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from comfy_client import COMFY_OUTPUT_DIR, comfy_client
from prompt_loader import load_prompts_from_bytes

APP_PORT = int(os.getenv("APP_PORT", "17888"))
STATIC_DIR = Path(__file__).resolve().parent / "static"

COMFY_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/outputs", StaticFiles(directory=str(COMFY_OUTPUT_DIR)), name="outputs")
templates = Jinja2Templates(directory=str(STATIC_DIR))

sse_clients: List[asyncio.Queue] = []


async def sse_event(event: str, data: dict):
    for q in list(sse_clients):
        await q.put(f"event: {event}\ndata: {json.dumps(data)}\n\n")


@app.get("/api/health")
async def api_health():
    return {"status": "ok", "port": APP_PORT}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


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
    content = await file.read()
    try:
        prompts = load_prompts_from_bytes(file.filename or "", content)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)

    batch_per_prompt = max(1, batch_per_prompt)
    total = len(prompts) * batch_per_prompt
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


async def run_generation(prompts: List[dict], batch_per_prompt: int):
    try:
        completed = 0
        total = len(prompts) * batch_per_prompt

        for prompt_data in prompts:
            for _batch in range(batch_per_prompt):
                job = dict(prompt_data)
                if int(job.get("seed", -1)) < 0:
                    job["seed"] = random.randint(1, 2**32 - 1)
                images = await comfy_client.generate(job)
                for img_path in images:
                    completed += 1
                    rel_path = img_path.resolve().relative_to(COMFY_OUTPUT_DIR.resolve())
                    await sse_event(
                        "image",
                        {
                            "index": completed,
                            "total": total,
                            "path": f"/outputs/{rel_path.as_posix()}",
                            "prompt": job["prompt"][:100] + "...",
                            "hash": None,
                        },
                    )

        await sse_event("complete", {"total": completed})
    except Exception as e:
        await sse_event("error", {"message": str(e)})


@app.get("/api/stream")
async def sse_stream(request: Request):
    queue = asyncio.Queue()
    sse_clients.append(queue)

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                data = await queue.get()
                yield data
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
