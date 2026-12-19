#!/bin/bash
# setup_venv_comfy.sh — Jalankan di Git Bash / WSL / MSYS2
# Buat venv Python terpisah untuk ComfyUI (hindari App Control Windows)

set -e

VENV_DIR="venv_comfy"
PYTHON_VERSION="3.11"

echo "=== Setup ComfyUI Virtual Environment ==="

# 1. Cek python3 tersedia
if ! command -v python3 &> /dev/null; then
    echo "ERROR: python3 tidak ditemukan. Install Python 3.11+ dari python.org / winget / choco"
    echo "  winget install Python.Python.3.11"
    echo "  atau download dari https://python.org"
    exit 1
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Found python3: $PY_VER"

# 2. Buat venv
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating venv at $VENV_DIR..."
    python3 -m venv "$VENV_DIR"
else
    echo "Venv already exists, skipping create."
fi

# 3. Activate & upgrade pip
source "$VENV_DIR/bin/activate"
pip install --upgrade pip

# 4. Install PyTorch CUDA 12.1 (sesuaikan GPU kamu)
echo "Installing PyTorch CUDA 12.1..."
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121

# 5. Install ComfyUI requirements
echo "Installing ComfyUI requirements..."
pip install -r ComfyUI/requirements.txt

# 6. Install apps requirements
echo "Installing apps requirements..."
pip install -r requirements.txt

echo ""
echo "=== SELESAI ==="
echo "Untuk jalan ComfyUI:"
echo "  source $VENV_DIR/bin/activate"
echo "  cd ComfyUI"
echo "  python main.py --port 8188 --enable-cors-header"
echo ""
echo "Untuk jalan Apps (terminal terpisah):"
echo "  source $VENV_DIR/bin/activate"
echo "  cd app"
echo "  python main.py"