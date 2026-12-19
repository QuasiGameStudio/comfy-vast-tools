@echo off
REM setup_venv_comfy.bat — Jalankan di PowerShell / CMD
REM Buat venv Python terpisah untuk ComfyUI (hindari App Control Windows)

set VENV_DIR=venv_comfy
set PYTHON_EXE=python

echo === Setup ComfyUI Virtual Environment ===

REM 1. Cek python tersedia
where %PYTHON_EXE% >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: python tidak ditemukan di PATH.
    echo Install Python 3.11+ dari https://python.org (centang "Add to PATH")
    echo Atau: winget install Python.Python.3.11
    pause
    exit /b 1
)

%PYTHON_EXE% -c "import sys; print(f'Found python: {sys.version_info.major}.{sys.version_info.minor}')"

REM 2. Buat venv
if not exist %VENV_DIR% (
    echo Creating venv at %VENV_DIR%...
    %PYTHON_EXE% -m venv %VENV_DIR%
) else (
    echo Venv already exists, skipping create.
)

REM 3. Activate & upgrade pip
call %VENV_DIR%\Scripts\activate.bat
python -m pip install --upgrade pip

REM 4. Install PyTorch CUDA 12.1
echo Installing PyTorch CUDA 12.1...
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121

REM 5. Install ComfyUI requirements
echo Installing ComfyUI requirements...
pip install -r ComfyUI\requirements.txt

REM 6. Install apps requirements
echo Installing apps requirements...
pip install -r requirements.txt

echo.
echo === SELESAI ===
echo Untuk jalan ComfyUI:
echo   call %VENV_DIR%\Scripts\activate.bat
echo   cd ComfyUI
echo   python main.py --port 8188 --enable-cors-header
echo.
echo Untuk jalan Apps (terminal terpisah):
echo   call %VENV_DIR%\Scripts\activate.bat
echo   cd app
echo   python main.py
pause