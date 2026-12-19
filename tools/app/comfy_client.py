import httpx
import asyncio
import uuid
import json
from typing import Dict, List, Optional
from pathlib import Path
import os

# ComfyUI base image jalan di port 18188
COMFY_URL = os.getenv("COMFY_URL", "http://localhost:18188")
CLIENT_ID = str(uuid.uuid4())

class ComfyClient:
    def __init__(self, base_url: str = COMFY_URL):
        self.base_url = base_url
        self.client = httpx.AsyncClient(timeout=300.0)
    
    async def queue_prompt(self, workflow: Dict) -> str:
        """Submit workflow, return prompt_id"""
        payload = {"prompt": workflow, "client_id": CLIENT_ID}
        resp = await self.client.post(f"{self.base_url}/prompt", json=payload)
        resp.raise_for_status()
        return resp.json()["prompt_id"]
    
    async def poll_history(self, prompt_id: str, interval: float = 1.0) -> Dict:
        """Poll /history/{prompt_id} sampai status done"""
        while True:
            resp = await self.client.get(f"{self.base_url}/history/{prompt_id}")
            resp.raise_for_status()
            data = resp.json()
            if prompt_id in data:
                return data[prompt_id]
            await asyncio.sleep(interval)
    
    async def get_output_images(self, history: Dict) -> List[Path]:
        """Extract output file paths dari history"""
        images = []
        for node_id, node_out in history.get("outputs", {}).items():
            if "images" in node_out:
                for img in node_out["images"]:
                    # ComfyUI simpan di output/filename
                    subfolder = img.get("subfolder", "")
                    filename = img["filename"]
                    path = Path("/workspace/ComfyUI/output") / subfolder / filename
                    images.append(path)
        return images
    
    async def generate(self, prompt_data: Dict) -> List[Path]:
        """End-to-end: load Qwen workflow, inject prompt, queue, wait, return paths"""
        # Load base workflow Qwen-Image-2.1 t2i (sudah di-download entrypoint.sh)
        workflow_path = Path("/workspace/ComfyUI/workflows/image_qwen_image_2_1_t2i.json")
        if not workflow_path.exists():
            # Fallback: workflow minimal SDXL Turbo (dev)
            workflow_path = Path("ComfyUI/workflows/sdxl_turbo_t2i.json")
        
        with open(workflow_path) as f:
            workflow = json.load(f)
        
        # Inject prompt data ke node yang tepat
        # Cari node KSampler (biasanya type "KSampler" atau "KSamplerAdvanced")
        # Cari node CLIPTextEncode untuk positive/negative
        # Cari node EmptyLatentImage untuk width/height
        
        # Heuristik: find nodes by class_type
        ksampler_node = None
        positive_node = None
        negative_node = None
        latent_node = None
        
        for node_id, node in workflow.items():
            class_type = node.get("class_type", "")
            if class_type == "KSampler":
                ksampler_node = node_id
            elif class_type == "CLIPTextEncode":
                # Positive biasanya input "text" kosong / widget
                # Negative biasanya punya text default
                inputs = node.get("inputs", {})
                text = inputs.get("text", "")
                if text and ("low quality" in text or "blur" in text or "deformed" in text):
                    negative_node = node_id
                else:
                    positive_node = node_id
            elif class_type == "EmptyLatentImage":
                latent_node = node_id
        
        # Inject
        if positive_node:
            workflow[positive_node]["inputs"]["text"] = prompt_data["prompt"]
        if negative_node:
            workflow[negative_node]["inputs"]["text"] = prompt_data["negative_prompt"]
        if latent_node:
            workflow[latent_node]["inputs"]["width"] = prompt_data["width"]
            workflow[latent_node]["inputs"]["height"] = prompt_data["height"]
        if ksampler_node:
            workflow[ksampler_node]["inputs"]["steps"] = prompt_data["steps"]
            workflow[ksampler_node]["inputs"]["cfg"] = prompt_data["cfg"]
            workflow[ksampler_node]["inputs"]["sampler_name"] = prompt_data["sampler"]
            workflow[ksampler_node]["inputs"]["scheduler"] = prompt_data["scheduler"]
            workflow[ksampler_node]["inputs"]["seed"] = prompt_data["seed"]
        
        prompt_id = await self.queue_prompt(workflow)
        history = await self.poll_history(prompt_id)
        return await self.get_output_images(history)

comfy_client = ComfyClient()