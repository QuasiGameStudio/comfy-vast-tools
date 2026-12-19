import asyncio
import json
import random
from pathlib import Path
from typing import List
from fastapi import FastAPI, Request, Form, BackgroundTasks
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import uvicorn

from prompt_generator import generate_prompts
from comfy_client import comfy_client
from gcp_uploader import upload_file, check_uploaded

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/outputs", StaticFiles(directory="../ComfyUI/output"), name="outputs")
templates = Jinja2Templates(directory="static")

# SSE connections
sse_clients: List[asyncio.Queue] = []

async def sse_event(event: str, data: dict):
    for q in sse_clients:
        await q.put(f"event: {event}\ndata: {json.dumps(data)}\n\n")

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/api/generate")
async def api_generate(
    background_tasks: BackgroundTasks,
    num_prompts: int = Form(3),
    batch_per_prompt: int = Form(2)
):
    total = num_prompts * batch_per_prompt
    await sse_event("start", {"total": total, "num_prompts": num_prompts, "batch_per_prompt": batch_per_prompt})
    
    background_tasks.add_task(run_generation, num_prompts, batch_per_prompt)
    return JSONResponse({"status": "started", "total": total})

async def run_generation(num_prompts: int, batch_per_prompt: int):
    try:
        prompts = generate_prompts(num_prompts)
        completed = 0
        
        for i, prompt_data in enumerate(prompts):
            for batch in range(batch_per_prompt):
                # Vary seed per batch
                prompt_data["seed"] = random.randint(1, 2**32 - 1)
                
                images = await comfy_client.generate(prompt_data)
                for img_path in images:
                    completed += 1
                    rel_path = img_path.relative_to("ComfyUI/output")
                    await sse_event("image", {
                        "index": completed,
                        "total": num_prompts * batch_per_prompt,
                        "path": f"/outputs/{rel_path}",
                        "prompt": prompt_data["prompt"][:100] + "...",
                        "hash": None  # akan diisi setelah upload
                    })
        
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
                data = await queue.get()
                yield data
        finally:
            sse_clients.remove(queue)
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.post("/api/upload-selected")
async def api_upload_selected(request: Request):
    data = await request.json()
    hashes = data.get("hashes", [])
    results = []
    for h in hashes:
        # Find file by hash (simplified: scan outputs)
        # In production, maintain hash->path mapping
        results.append({"hash": h, "status": "mock_uploaded", "gcs_path": f"gs://mock-bucket/{h}.png"})
    return JSONResponse({"results": results})

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)