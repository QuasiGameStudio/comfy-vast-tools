#!/bin/bash
# onstart.sh — Vast.ai + vastai/comfy:v0.37.0-cuda-12.9-py312
# 1) provisioning Qwen Image 2.1
# 2) entrypoint Vast
# 3) clone app, download LLM, install deps
# 4) start wallpaper app di port internal 17888

set -euo pipefail

LOG_FILE="${ONSTART_LOG:-/workspace/onstart-apps.log}"
mkdir -p /workspace
exec > >(tee -a "$LOG_FILE") 2>&1

echo "=== [onstart] $(date -Is) starting ==="

WORKSPACE="${WORKSPACE:-/workspace}"
APP_REPO_DIR="${APP_REPO_DIR:-$WORKSPACE/app_repo}"
APP_REPO_URL="${APP_REPO_URL:-https://github.com/QuasiGameStudio/comfy-vast-tools.git}"
APP_PORT="${APP_PORT:-17888}"
COMFY_URL="${COMFY_URL:-http://127.0.0.1:18188}"
COMFY_WAIT_SECONDS="${COMFY_WAIT_SECONDS:-2400}"
MIN_FREE_GB="${MIN_FREE_GB:-20}"

# Workflow + input Qwen yang sebelumnya di-set di template Vast.
export PROVISIONING_COMFYUI_WORKFLOWS="${PROVISIONING_COMFYUI_WORKFLOWS:-https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/templates/image_qwen_image_2_1_t2i.json;https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/templates/image_qwen_image_2_1_image_edit.json;https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/templates/image_qwen_image_2_1_background_removal.json}"
export PROVISIONING_DOWNLOADS="${PROVISIONING_DOWNLOADS:-https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/input/angry_broccoli.png|${WORKSPACE}/ComfyUI/input/angry_broccoli.png;https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/input/clothing_light_blue_denim_shirt.png|${WORKSPACE}/ComfyUI/input/clothing_light_blue_denim_shirt.png;https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/tags/v0.11.66/input/portrait_model_denim.png|${WORKSPACE}/ComfyUI/input/portrait_model_denim.png}"

free_gb() {
    df -BG --output=avail "$WORKSPACE" | tail -1 | tr -dc '0-9'
}

echo "=== [onstart] Disk free: $(free_gb) GB ==="
if (( $(free_gb) < MIN_FREE_GB )); then
    echo "ERROR: disk free terlalu kecil. Set disk template ke 50 GB."
    exit 1
fi

ENTRYPOINT_BIN=""
for candidate in /opt/instance-tools/bin/entrypoint.sh "$(command -v entrypoint.sh || true)"; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then
        ENTRYPOINT_BIN="$candidate"
        break
    fi
done

if [[ -z "$ENTRYPOINT_BIN" ]]; then
    echo "ERROR: entrypoint Vast tidak ditemukan. Jangan panggil /workspace/entrypoint.sh."
    exit 1
fi

echo "=== [onstart] Starting Vast entrypoint: $ENTRYPOINT_BIN ==="
"$ENTRYPOINT_BIN" &
ENTRYPOINT_PID=$!

echo "=== [onstart] Waiting for ComfyUI API ($COMFY_URL) ==="
ready=0
for ((i=1; i<=COMFY_WAIT_SECONDS; i++)); do
    if curl -sf "$COMFY_URL/system_stats" >/dev/null; then
        echo "ComfyUI ready after ${i}s"
        ready=1
        break
    fi
    if ! kill -0 "$ENTRYPOINT_PID" 2>/dev/null; then
        echo "ERROR: entrypoint exited before ComfyUI became ready"
        wait "$ENTRYPOINT_PID" || true
        exit 1
    fi
    if (( i % 30 == 0 )); then
        echo "Still waiting for ComfyUI... ${i}s, disk free $(free_gb) GB"
    fi
    sleep 1
done

if (( ready == 0 )); then
    echo "ERROR: ComfyUI did not become ready within ${COMFY_WAIT_SECONDS}s"
    exit 1
fi

echo "=== [onstart] Syncing apps repo ==="
if [[ -d "$APP_REPO_DIR/.git" ]]; then
    git -C "$APP_REPO_DIR" fetch --depth 1 origin main
    git -C "$APP_REPO_DIR" reset --hard origin/main
else
    rm -rf "$APP_REPO_DIR"
    git clone --depth 1 "$APP_REPO_URL" "$APP_REPO_DIR"
fi

TOOLS_DIR="$APP_REPO_DIR/tools"
cd "$TOOLS_DIR"

echo "=== [onstart] Installing LLM ==="
bash scripts/download_llm.sh

echo "=== [onstart] Installing app Python deps ==="
bash scripts/install_deps.sh

echo "=== [onstart] Starting app on port $APP_PORT ==="
cd "$TOOLS_DIR/app"
export COMFY_URL
export APP_PORT
export COMFY_OUTPUT_DIR="${COMFY_OUTPUT_DIR:-$WORKSPACE/ComfyUI/output}"
export LLM_MODEL_PATH="${LLM_MODEL_PATH:-$WORKSPACE/models/Qwen2.5-14B-Instruct-Q4_K_M.gguf}"
mkdir -p "$COMFY_OUTPUT_DIR"

python main.py &
APPS_PID=$!

echo "=== [onstart] Waiting for app health ==="
app_ready=0
for ((i=1; i<=60; i++)); do
    if curl -sf "http://127.0.0.1:${APP_PORT}/api/health" >/dev/null; then
        echo "App ready"
        app_ready=1
        break
    fi
    if ! kill -0 "$APPS_PID" 2>/dev/null; then
        echo "ERROR: app exited during startup"
        wait "$APPS_PID" || true
        exit 1
    fi
    sleep 1
done

if (( app_ready == 0 )); then
    echo "ERROR: app did not become ready on port $APP_PORT"
    exit 1
fi

echo "=== [onstart] All services started ==="
echo "ComfyUI: $COMFY_URL"
echo "Apps:    http://127.0.0.1:${APP_PORT}"
echo "Log:     $LOG_FILE"

trap 'kill "$ENTRYPOINT_PID" "$APPS_PID" 2>/dev/null || true' EXIT
wait
