#!/bin/bash
# onstart.sh — Production untuk Vast.ai base image vastai/comfy:v0.37.0-cuda-12.9-py312
# Jalankan entrypoint.sh (ComfyUI + Qwen model) + clone apps + install LLM + start apps

set -e

echo "=== [onstart] Starting ComfyUI entrypoint (background) ==="
# Base image entrypoint: download workflows, Qwen models, start ComfyUI di port 18188
/workspace/entrypoint.sh &
ENTRYPOINT_PID=$!

# Tunggu ComfyUI API siap di port 18188
echo "=== [onstart] Waiting for ComfyUI API (port 18188) ==="
for i in {1..60}; do
    if curl -s http://localhost:18188/system_stats > /dev/null; then
        echo "ComfyUI ready"
        break
    fi
    sleep 2
done

echo "=== [onstart] Cloning apps repo ==="
cd /workspace
git clone https://github.com/QuasiGameStudio/comfy-vast-tools.git app_repo
cd app_repo/tools

echo "=== [onstart] Installing LLM (Qwen2.5-14B-Instruct GGUF) ==="
bash scripts/download_llm.sh

echo "=== [onstart] Installing apps Python deps ==="
pip install -r requirements.txt

echo "=== [onstart] Starting Apps (port 8080) ==="
cd app
# Ganti COMFY_URL ke port 18188 (base image ComfyUI port)
export COMFY_URL="http://localhost:18188"
python main.py &
APPS_PID=$!

echo "=== [onstart] All services started ==="
echo "ComfyUI: http://localhost:18188 (via entrypoint.sh)"
echo "Apps:    http://localhost:8080"

# Keep alive
trap "kill $ENTRYPOINT_PID $APPS_PID" EXIT
wait