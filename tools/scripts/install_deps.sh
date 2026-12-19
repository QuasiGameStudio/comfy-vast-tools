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

echo "Python: $("$PYTHON_BIN" -c 'import sys; print(sys.executable)')"
"$PYTHON_BIN" -m pip install --no-cache-dir -r requirements.txt
"$PYTHON_BIN" -c "import fastapi, uvicorn, httpx, openpyxl; print('app deps OK')"
