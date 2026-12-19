import asyncio
import os
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional

import httpx

COMFY_URL = os.getenv("COMFY_URL", "http://localhost:18188")
COMFY_OUTPUT_DIR = Path(os.getenv("COMFY_OUTPUT_DIR", "/workspace/ComfyUI/output"))
COMFY_TEMP_DIR = Path(os.getenv("COMFY_TEMP_DIR", "/workspace/ComfyUI/temp"))
CLIENT_ID = str(uuid.uuid4())
POLL_TIMEOUT_SECONDS = float(os.getenv("COMFY_POLL_TIMEOUT", "600"))


class GenerationCancelled(Exception):
    """Raised when the current generate job is stopped by the user."""


def build_qwen_t2i_workflow(prompt_data: Dict) -> Dict:
    """Flat API graph for ComfyUI Qwen Image 2.1 text-to-image.

    Official templates are GUI/subgraph JSON and cannot be posted to /prompt.
    This graph matches the v0.37.0 TextEncodeQwenImage21 node.
    """
    width = int(prompt_data.get("width", 1024))
    height = int(prompt_data.get("height", 1792))
    return {
        "451": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": "qwen_image_2.1_int8_convrot.safetensors",
                "weight_dtype": "default",
            },
        },
        "453": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": "qwen3vl_8b_int8_convrot.safetensors",
                "type": "qwen_image",
                "weight_dtype": "default",
            },
        },
        "454": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"},
        },
        "456": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "474": {
            "class_type": "TextEncodeQwenImage21",
            "inputs": {
                "clip": ["453", 0],
                "vae": ["454", 0],
                "prompt": prompt_data["prompt"],
                "negative_prompt": prompt_data.get("negative_prompt", ""),
                "resolution": 1024,
            },
        },
        "458": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["451", 0],
                "seed": int(prompt_data.get("seed", 0)),
                "steps": int(prompt_data.get("steps", 25)),
                "cfg": float(prompt_data.get("cfg", 1.0)),
                "sampler_name": prompt_data.get("sampler", "euler"),
                "scheduler": prompt_data.get("scheduler", "simple"),
                "positive": ["474", 0],
                "negative": ["474", 1],
                "latent_image": ["456", 0],
                "denoise": 1.0,
            },
        },
        "457": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["458", 0], "vae": ["454", 0]},
        },
        "999": {
            "class_type": "SaveImage",
            "inputs": {
                "filename_prefix": "wallpaper",
                "images": ["457", 0],
            },
        },
    }


class ComfyClient:
    def __init__(self, base_url: str = COMFY_URL):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=300.0)

    async def queue_prompt(self, workflow: Dict) -> str:
        payload = {"prompt": workflow, "client_id": CLIENT_ID}
        resp = await self.client.post(f"{self.base_url}/prompt", json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"ComfyUI /prompt failed: {resp.status_code} {resp.text}")
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"ComfyUI rejected prompt: {data}")
        return data["prompt_id"]

    async def interrupt(self) -> None:
        try:
            await self.client.post(f"{self.base_url}/interrupt")
        except Exception as exc:
            print(f"[comfy] interrupt failed: {exc}", flush=True)

    async def clear_queue(self) -> None:
        try:
            await self.client.post(f"{self.base_url}/queue", json={"clear": True})
        except Exception as exc:
            print(f"[comfy] clear queue failed: {exc}", flush=True)

    async def cancel_all(self) -> None:
        await self.interrupt()
        await self.clear_queue()

    async def poll_history(
        self,
        prompt_id: str,
        interval: float = 1.0,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> Dict:
        elapsed = 0.0
        while elapsed <= POLL_TIMEOUT_SECONDS:
            if should_cancel and should_cancel():
                await self.cancel_all()
                raise GenerationCancelled()
            resp = await self.client.get(f"{self.base_url}/history/{prompt_id}")
            resp.raise_for_status()
            data = resp.json()
            if prompt_id in data:
                history = data[prompt_id]
                status = history.get("status", {})
                if status.get("status_str") == "error":
                    if should_cancel and should_cancel():
                        raise GenerationCancelled()
                    messages = status.get("messages") or history
                    raise RuntimeError(f"ComfyUI job failed: {messages}")
                if history.get("outputs"):
                    return history
            await asyncio.sleep(interval)
            elapsed += interval
        if should_cancel and should_cancel():
            raise GenerationCancelled()
        raise TimeoutError(f"ComfyUI job {prompt_id} timed out after {POLL_TIMEOUT_SECONDS}s")

    async def get_output_images(self, history: Dict) -> List[Path]:
        images = []
        for node_out in history.get("outputs", {}).values():
            for img in node_out.get("images", []):
                subfolder = img.get("subfolder", "")
                filename = img["filename"]
                base = COMFY_TEMP_DIR if img.get("type") == "temp" else COMFY_OUTPUT_DIR
                images.append(base / subfolder / filename)
        return images

    async def generate(
        self,
        prompt_data: Dict,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> List[Path]:
        if should_cancel and should_cancel():
            raise GenerationCancelled()
        workflow = build_qwen_t2i_workflow(prompt_data)
        prompt_id = await self.queue_prompt(workflow)
        if should_cancel and should_cancel():
            await self.cancel_all()
            raise GenerationCancelled()
        history = await self.poll_history(prompt_id, should_cancel=should_cancel)
        images = await self.get_output_images(history)
        if not images:
            raise RuntimeError(f"ComfyUI job {prompt_id} finished without images")
        return images


comfy_client = ComfyClient()
