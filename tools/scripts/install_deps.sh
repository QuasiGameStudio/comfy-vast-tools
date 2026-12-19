#!/bin/bash
# install_deps.sh — install app deps into Vast /venv/main

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f /venv/main/bin/activate ]]; then
    # shellcheck disable=SC1091
    . /venv/main/bin/activate
fi

PYTHON_BIN="${PYTHON_BIN:-python}"
PIP_INSTALL=("$PYTHON_BIN" -m pip install --no-cache-dir)

echo "Python: $("$PYTHON_BIN" -c 'import sys; print(sys.executable)')"

# Install non-llama deps first so a llama.cpp compile failure is obvious.
grep -vE '^[[:space:]]*llama-cpp-python' requirements.txt > /tmp/app-req-nollama.txt
"${PIP_INSTALL[@]}" -r /tmp/app-req-nollama.txt

if "$PYTHON_BIN" -c "import llama_cpp" >/dev/null 2>&1; then
    echo "llama-cpp-python already installed"
    exit 0
fi

echo "Installing llama-cpp-python with CUDA wheel fallback..."
if ! "${PIP_INSTALL[@]}" llama-cpp-python==0.3.16 \
    --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124; then
    echo "CUDA wheel unavailable, compiling llama-cpp-python with GGML_CUDA=on"
    CMAKE_ARGS="-DGGML_CUDA=on" FORCE_CMAKE=1 \
        "${PIP_INSTALL[@]}" llama-cpp-python==0.3.16
fi

"$PYTHON_BIN" -c "import llama_cpp; print('llama-cpp-python OK')"
