import gc
import os
import random
from typing import List, Dict
from llama_cpp import Llama
from pathlib import Path

# Path ke model GGUF. Production Vast menyimpan file ini di /workspace/models.
MODEL_PATH = Path(
    os.getenv(
        "LLM_MODEL_PATH",
        "/workspace/models/Qwen2.5-14B-Instruct-Q4_K_M.gguf",
    )
)

# System prompt untuk generate wallpaper prompt
SYSTEM_PROMPT = """Anda adalah prompt engineer untuk ComfyUI Qwen-Image-2.1 (text-to-image).
Generate prompt wallpaper HP 9:16 (portrait) untuk manusia realistis perempuan Indonesia.

ATURAN WAJIB:
- Aspect ratio 9:16 (portrait), resolusi 1024x1792 atau 1152x2048
- Subjek: Perempuan Indonesia, wajah & kulit realistis (bukan anime/illustration)
- Variasi hijab: random (pakai hijab stylish / tidak pakai hijab)
- Outfit: random unik per generate (gym wear, hotel robe, casual street, traditional modern, evening dress, dll)
- Bahan kain: eksplisit sebutkan (denim/jeans, polyester, cotton, silk, linen, chiffon, velvet, leather, mesh, wool, satin, organza, dll)
- Pose: atraktif, natural, kontekstual dengan setting (gym: squat/stretch; hotel: duduk tepi ranjang/melengkung; outdoor: jalan/berpose)
- Lighting: cinematic, natural, golden hour, studio, neon, dll (random)
- Background: detail, support narasi (gym equipment, hotel interior, city street, nature, dll)
- Negative: low quality, blur, deformed, ugly, bad anatomy, extra limbs, text, watermark, signature, anime, cartoon, illustration, 3d render

OUTPUT FORMAT (JSON array):
[
  {"prompt": "...", "negative_prompt": "...", "width": 1024, "height": 1792, "steps": 25, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", "seed": -1},
  ...
]"""

# Negative prompt fixed
NEGATIVE_PROMPT = "low quality, blur, deformed, ugly, bad anatomy, extra limbs, text, watermark, signature, anime, cartoon, illustration, 3d render, oversaturated, cartoonish"

# Global LLM instance (lazy load)
_llm = None

def get_llm() -> Llama:
    global _llm
    if _llm is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(f"LLM model not found: {MODEL_PATH}. Run download_llm.sh first.")
        print(f"Loading LLM from {MODEL_PATH}...")
        n_gpu_layers = int(os.getenv("LLM_N_GPU_LAYERS", "-1"))
        _llm = Llama(
            model_path=str(MODEL_PATH),
            n_ctx=4096,
            n_gpu_layers=n_gpu_layers,
            n_threads=8,
            verbose=False
        )
    return _llm


def unload_llm() -> None:
    """Release LLM VRAM before ComfyUI starts sampling."""
    global _llm
    if _llm is None:
        return
    del _llm
    _llm = None
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass

def generate_prompts(count: int) -> List[Dict]:
    """Generate `count` prompts menggunakan LLM"""
    llm = get_llm()
    
    user_prompt = f"Generate {count} distinct wallpaper prompts for Indonesian women, 9:16 portrait, realistic photo style. Return ONLY valid JSON array."
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt}
    ]
    
    response = llm.create_chat_completion(
        messages=messages,
        temperature=0.8,
        top_p=0.9,
        max_tokens=2048,
        response_format={"type": "json_object"}
    )
    
    content = response["choices"][0]["message"]["content"]
    
    # Parse JSON (LLM kadang bungkus di object)
    import json
    data = json.loads(content)
    if isinstance(data, dict) and "prompts" in data:
        prompts = data["prompts"]
    elif isinstance(data, list):
        prompts = data
    else:
        prompts = [data]
    
    # Validate & ensure required fields
    validated = []
    for p in prompts[:count]:
        validated.append({
            "prompt": p.get("prompt", ""),
            "negative_prompt": p.get("negative_prompt", NEGATIVE_PROMPT),
            "width": p.get("width", 1024),
            "height": p.get("height", 1792),
                "steps": p.get("steps", 25),
                "cfg": p.get("cfg", 1.0),
            "sampler": p.get("sampler", "euler"),
            "scheduler": p.get("scheduler", "simple"),
            "seed": p.get("seed", random.randint(1, 2**32 - 1))
        })
    
    return validated


# Fallback mock (kalau LLM tidak tersedia)
def generate_prompts_mock(count: int) -> List[Dict]:
    HIJAB_OPTIONS = ["pakai hijab stylish modern", "tidak pakai hijab, rambut panjang wave"]
    OUTFIT_OPTIONS = [
        "gym wear: sports bra hitam + leggings polyester hitam, detail mesh di sisi",
        "hotel robe: silk robe cream, terbuka sedikit menunjukkan camisole lace putih",
        "casual street: oversized denim jacket biru muda + crop top putih + jeans high waist",
        "traditional modern: kebaya moderen putih bordir emas + batik skirt midi",
        "evening dress: slip dress satin emerald green, spaghetti strap, side slit",
        "beachwear: swimsuit one-piece cutout terracotta + sheer cover-up linen putih",
        "office chic: blazer structured cream + tailored trousers wol + silk blouse",
        "festival: crochet top multicolor + maxi skirt chiffon bermotif abstract",
    ]
    FABRIC_OPTIONS = ["denim/jeans", "polyester", "cotton", "silk", "linen", "chiffon", "velvet", "leather", "mesh", "wool", "satin", "organza"]
    POSE_OPTIONS = [
        "duduk melengkung di tepi ranjang hotel, tangan di dahi, tatapan ke kamera",
        "berdiri di gym, tangan pegang dumbbell, tubuh miring, senyum tipis",
        "jalan di jalanan kota malam, jaket terbang, rambut tertiup angin",
        "duduk santai di cafe, cangkokan, memegang gelas kopi, tertawa",
        "berpose di tepi kolam renang, kaki dicelupin air, tangan di pinggang",
        "melengkung di sofa velvet, buku di tangan, lighting golden hour",
    ]
    LIGHTING_OPTIONS = ["cinematic studio lighting", "golden hour natural light", "neon city lights", "soft window light", "dramatic chiaroscuro", "sunset backlight"]
    BACKGROUND_OPTIONS = ["gym equipment blur background", "luxury hotel interior bokeh", "jakarta city street night bokeh", "cozy cafe interior warm tones", "poolside tropical resort", "modern living room minimalist"]
    
    prompts = []
    for _ in range(count):
        hijab = random.choice(HIJAB_OPTIONS)
        outfit = random.choice(OUTFIT_OPTIONS)
        fabric = random.choice(FABRIC_OPTIONS)
        pose = random.choice(POSE_OPTIONS)
        lighting = random.choice(LIGHTING_OPTIONS)
        background = random.choice(BACKGROUND_OPTIONS)
        
        prompt = (
            f"Masterpiece, best quality, ultra-realistic photo of Indonesian woman, {hijab}, "
            f"wearing {outfit}, fabric texture: {fabric}, {pose}, "
            f"{lighting}, {background}, "
            f"9:16 portrait aspect ratio, 8k, raw photo, sharp focus, detailed skin texture, "
            f"natural skin pores, realistic lighting, professional photography"
        )
        
        prompts.append({
            "prompt": prompt,
            "negative_prompt": NEGATIVE_PROMPT,
            "width": 1024,
            "height": 1792,
            "steps": 25,
            "cfg": 1.0,
            "sampler": "euler",
            "scheduler": "simple",
            "seed": random.randint(1, 2**32 - 1)
        })
    return prompts


# Main entry: try LLM, fallback to mock
def generate_prompts_main(count: int) -> List[Dict]:
    try:
        return generate_prompts(count)
    except Exception as e:
        print(f"LLM failed, using mock: {e}")
        return generate_prompts_mock(count)