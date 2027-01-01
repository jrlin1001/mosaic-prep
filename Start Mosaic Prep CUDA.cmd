@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist .venv-cuda\Scripts\python.exe goto setup
echo Mosaic Prep requires 64-bit Python 3.12.
py -3.12 -m venv .venv-cuda
if errorlevel 1 python -m venv .venv-cuda
if not exist .venv-cuda\Scripts\python.exe goto problem
:setup
set "PY=.venv-cuda\Scripts\python.exe"
"%PY%" -c "import sys;assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32" || goto problem
if exist .venv-cuda\ready-cu126 goto launch
echo Setting up CUDA 12.6 dependencies. This can take several minutes.
"%PY%" -m pip install --upgrade pip || goto problem
"%PY%" -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu126 || goto problem
"%PY%" -m pip install -r requirements.txt || goto problem
"%PY%" -m pip check || goto problem
"%PY%" -c "import torch,stitch,basicpy,app,cellpose,quant" || goto problem
echo ok>.venv-cuda\ready-cu126
:launch
echo Keep this window open while using Mosaic Prep. Press Ctrl+C to quit.
"%PY%" -c "import torch,sys;sys.exit(0 if torch.cuda.is_available() else 'No compatible GPU detected. Use the CPU launcher or update the NVIDIA driver.')" || goto problem
"%PY%" app.py %*
if errorlevel 1 goto problem
exit /b 0
:problem
echo Check the error above and see README.md for setup help.
pause
exit /b 1
