#!/bin/bash
set -e

# 1. Clone ComfyUI
if [ ! -d "ComfyUI" ]; then
    git clone https://github.com/comfyanonymous/ComfyUI.git
fi
cd ComfyUI
pip install -r requirements.txt
cd ..

# 2. Download SDXL Turbo model
mkdir -p ComfyUI/models/checkpoints
if [ ! -f "ComfyUI/models/checkpoints/sd_xl_turbo_1.0.safetensors" ]; then
    wget -q --show-progress -O ComfyUI/models/checkpoints/sd_xl_turbo_1.0.safetensors \
        "https://huggingface.co/stabilityai/sdxl-turbo/resolve/main/sd_xl_turbo_1.0.safetensors"
fi

# 3. Install Python deps untuk apps
pip install -r requirements.txt

# 4. Buat workflow SDXL Turbo minimal
cat > ComfyUI/workflows/sdxl_turbo_t2i.json << 'EOF'
{
  "3": {"inputs": {"seed": 0, "steps": 1, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}, "class_type": "KSampler"},
  "4": {"inputs": {"ckpt_name": "sd_xl_turbo_1.0.safetensors"}, "class_type": "CheckpointLoaderSimple"},
  "5": {"inputs": {"width": 1024, "height": 1792, "batch_size": 1}, "class_type": "EmptyLatentImage"},
  "6": {"inputs": {"text": "", "clip": ["4", 1]}, "class_type": "CLIPTextEncode"},
  "7": {"inputs": {"text": "low quality, blur, deformed, ugly, bad anatomy, extra limbs, text, watermark, signature, anime, cartoon, illustration, 3d render", "clip": ["4", 1]}, "class_type": "CLIPTextEncode"},
  "8": {"inputs": {"samples": ["3", 0], "vae": ["4", 2]}, "class_type": "VAEDecode"},
  "9": {"inputs": {"filename_prefix": "wallpaper", "images": ["8", 0]}, "class_type": "SaveImage"}
}
EOF

echo "Setup selesai. Jalankan: ./scripts/run_dev.sh"