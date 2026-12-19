#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

COMFY_PORT="${COMFY_PORT:-8188}"
APP_PORT="${APP_PORT:-17888}"

cd ComfyUI
python main.py --port "$COMFY_PORT" --enable-cors-header &
COMFY_PID=$!
cd "$ROOT_DIR"

echo "Menunggu ComfyUI siap..."
while ! curl -sf "http://localhost:${COMFY_PORT}/system_stats" > /dev/null; do sleep 1; done

cd app
export COMFY_URL="http://localhost:${COMFY_PORT}"
export APP_PORT
export COMFY_OUTPUT_DIR="${COMFY_OUTPUT_DIR:-$ROOT_DIR/ComfyUI/output}"
python main.py &
APP_PID=$!
cd "$ROOT_DIR"

echo "ComfyUI PID: $COMFY_PID"
echo "Apps PID: $APP_PID"
echo "Akses: http://localhost:${APP_PORT}"

trap 'kill $COMFY_PID $APP_PID' EXIT
wait
