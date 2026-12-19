#!/bin/bash
set -e

# Start ComfyUI di background (port 8188)
cd ComfyUI
python main.py --port 8188 --enable-cors-header &
COMFY_PID=$!
cd ..

# Tunggu ComfyUI ready
echo "Menunggu ComfyUI siap..."
while ! curl -s http://localhost:8188/system_stats > /dev/null; do sleep 1; done

# Start Apps (port 8080)
cd app
python main.py &
APP_PID=$!
cd ..

echo "ComfyUI PID: $COMFY_PID"
echo "Apps PID: $APP_PID"
echo "Akses: http://localhost:8080"

# Cleanup on exit
trap "kill $COMFY_PID $APP_PID" EXIT
wait