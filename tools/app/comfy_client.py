import asyncio
import json
import os
import random
import re
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional

import httpx

COMFY_URL = os.getenv("COMFY_URL", "http://localhost:18188")
COMFY_OUTPUT_DIR = Path(os.getenv("COMFY_OUTPUT_DIR", "/workspace/ComfyUI/output"))
COMFY_TEMP_DIR = Path(os.getenv("COMFY_TEMP_DIR", "/workspace/ComfyUI/temp"))
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:14b")
CLIENT_ID = str(uuid.uuid4())
POLL_TIMEOUT_SECONDS = float(os.getenv("COMFY_POLL_TIMEOUT", "600"))

NEGATIVE_PROMPT = (
    "low quality, blur, deformed, ugly, bad anatomy, extra limbs, text, watermark, "
    "signature, anime, cartoon, illustration, 3d render, oversaturated, cartoonish"
)

WALLPAPER_SYSTEM_PROMPT = """Anda adalah prompt engineer untuk ComfyUI Qwen-Image-2.1 (text-to-image).
Generate prompt wallpaper HP 9:16 (portrait) untuk manusia realistis perempuan Indonesia.

ATURAN WAJIB:
- Aspect ratio 9:16 (portrait), resolusi {width}x{height}
- Subjek: Perempuan Indonesia, wajah & kulit realistis (bukan anime/illustration)
- Variasi hijab: random (pakai hijab stylish / tidak pakai hijab)
- Outfit: random unik per generate (gym wear, hotel robe, casual street, traditional modern, evening dress, dll)
- Bahan kain: eksplisit sebutkan (denim/jeans, polyester, cotton, silk, linen, chiffon, velvet, leather, mesh, wool, satin, organza, dll)
- Pose: atraktif, natural, kontekstual dengan setting (gym: squat/stretch; hotel: duduk tepi ranjang/melengkung; outdoor: jalan/berpose)
- Lighting: cinematic, natural, golden hour, studio, neon, dll (random)
- Background: detail, support narasi (gym equipment, hotel interior, city street, nature, dll)
- Prompt ditulis dalam bahasa Inggris yang deskriptif, photorealistic, high detail.
- Negative: {negative_prompt}

OUTPUT FORMAT (valid JSON object with "prompts" array, NO markdown, NO extra text):
{{
  "prompts": [
    {{"prompt": "...", "negative_prompt": "{negative_prompt}", "width": {width}, "height": {height}, "steps": 25, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", "seed": -1}}
  ]
}}"""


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


def build_ollama_t2t_workflow(
    count: int,
    theme: str = "",
    width: int = 1024,
    height: int = 1792,
    model: str = OLLAMA_MODEL,
    ollama_url: str = OLLAMA_URL,
) -> Dict:
    """API graph for ComfyUI-Ollama text-to-text prompt generation.

    Uses keep_alive=0 so Ollama unloads LLM VRAM immediately before Qwen Image runs.
    """
    system_prompt = WALLPAPER_SYSTEM_PROMPT.format(
        width=width,
        height=height,
        negative_prompt=NEGATIVE_PROMPT,
    )
    theme_note = f" Theme/style focus: {theme.strip()}." if theme and theme.strip() else ""
    user_prompt = (
        f"Generate exactly {count} distinct, creative wallpaper prompts for Indonesian women, "
        f"9:16 portrait ({width}x{height}), realistic photo style.{theme_note} "
        f"Return ONLY a valid JSON object with key 'prompts' containing {count} items."
    )
    return {
        "10": {
            "class_type": "OllamaConnectivityV2",
            "inputs": {
                "url": ollama_url,
                "model": model,
                "keep_alive": 0,
                "keep_alive_unit": "minutes",
            },
        },
        "12": {
            "class_type": "OllamaGenerateV2",
            "inputs": {
                "connectivity": ["10", 0],
                "system": system_prompt,
                "prompt": user_prompt,
                "think": False,
                "keep_context": False,
                "format": "json",
            },
        },
        "13": {
            "class_type": "OllamaSaveContext",
            "inputs": {
                "context": ["12", 0],
                "filename": "wallpaper_prompts",
            },
        },
    }


def extract_text_from_history(history: Dict) -> str:
    """Extract text output returned by OllamaSaveContext in ComfyUI history."""
    for node_out in history.get("outputs", {}).values():
        if "context" in node_out:
            val = node_out["context"]
            if isinstance(val, list):
                return "".join(str(x) for x in val)
            return str(val)
        if "text" in node_out:
            val = node_out["text"]
            if isinstance(val, list):
                return "".join(str(x) for x in val)
            return str(val)
    raise RuntimeError("ComfyUI text-to-text job finished without text output")


def parse_generated_prompts(
    raw_text: str,
    count: int,
    width: int = 1024,
    height: int = 1792,
) -> List[Dict]:
    """Parse and normalize JSON prompt list from LLM text output."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()

    data = json.loads(cleaned)
    if isinstance(data, dict):
        items = data.get("prompts") or data.get("items") or [data]
    elif isinstance(data, list):
        items = data
    else:
        raise ValueError("LLM output is not a JSON list or object")

    normalized: List[Dict] = []
    for item in items[:count]:
        if isinstance(item, str):
            prompt_text = item.strip()
            item = {}
        elif isinstance(item, dict):
            prompt_text = str(item.get("prompt", "")).strip()
        else:
            continue
        if not prompt_text:
            continue
        normalized.append(
            {
                "prompt": prompt_text,
                "negative_prompt": str(item.get("negative_prompt") or NEGATIVE_PROMPT),
                "width": int(item.get("width") or width),
                "height": int(item.get("height") or height),
                "steps": int(item.get("steps") or 25),
                "cfg": float(item.get("cfg") or 1.0),
                "sampler": str(item.get("sampler") or "euler"),
                "scheduler": str(item.get("scheduler") or "simple"),
                "seed": int(item.get("seed") if item.get("seed") is not None else -1),
            }
        )

    if not normalized:
        raise ValueError("Tidak ada prompt valid yang dihasilkan oleh LLM")
    return normalized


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

    async def generate_prompts(
        self,
        count: int,
        theme: str = "",
        width: int = 1024,
        height: int = 1792,
        model: Optional[str] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> List[Dict]:
        if should_cancel and should_cancel():
            raise GenerationCancelled()
        workflow = build_ollama_t2t_workflow(
            count=count,
            theme=theme,
            width=width,
            height=height,
            model=model or OLLAMA_MODEL,
        )
        prompt_id = await self.queue_prompt(workflow)
        if should_cancel and should_cancel():
            await self.cancel_all()
            raise GenerationCancelled()
        history = await self.poll_history(prompt_id, should_cancel=should_cancel)
        raw_text = extract_text_from_history(history)
        return parse_generated_prompts(raw_text, count=count, width=width, height=height)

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
