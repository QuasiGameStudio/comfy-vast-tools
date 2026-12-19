#!/bin/bash
# download_llm.sh — Download Qwen2.5-14B-Instruct GGUF untuk production

set -e

MODEL_DIR="models"
mkdir -p "$MODEL_DIR"

MODEL_FILE="Qwen2.5-14B-Instruct-Q4_K_M.gguf"
MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF/resolve/main/Qwen2.5-14B-Instruct-Q4_K_M.gguf"
DEST="$MODEL_DIR/$MODEL_FILE"

if [ -f "$DEST" ]; then
    echo "Model already exists: $DEST"
    exit 0
fi

echo "Downloading $MODEL_FILE (~9GB)..."
wget -q --show-progress -O "$DEST" "$MODEL_URL"

echo "Done: $DEST"