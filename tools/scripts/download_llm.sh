#!/bin/bash
# download_llm.sh — Download Qwen2.5-14B-Instruct GGUF ke /workspace/models

set -euo pipefail

WORKSPACE="${WORKSPACE:-/workspace}"
MODEL_DIR="${LLM_MODEL_DIR:-$WORKSPACE/models}"
mkdir -p "$MODEL_DIR"

MODEL_FILE="Qwen2.5-14B-Instruct-Q4_K_M.gguf"
MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF/resolve/main/Qwen2.5-14B-Instruct-Q4_K_M.gguf"
DEST="$MODEL_DIR/$MODEL_FILE"
PART="$DEST.part"

if [[ -f "$DEST" ]]; then
    echo "Model already exists: $DEST"
    exit 0
fi

echo "Downloading $MODEL_FILE (~9GB) to $DEST ..."
wget --tries=5 --retry-connrefused --waitretry=5 --timeout=30 \
    --show-progress -O "$PART" "$MODEL_URL"
mv "$PART" "$DEST"

echo "Done: $DEST"
