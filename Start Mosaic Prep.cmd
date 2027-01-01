@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist .venv\Scripts\python.exe goto setup
echo Mosaic Prep requires 64-bit Python 3.12.
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist .venv\Scripts\python.exe goto problem
:setup
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys;assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32" || goto problem
if exist .venv\ready-090 goto launch
echo Setting up local CPU dependencies. This can take several minutes.
"%PY%" -m pip install --upgrade pip || goto problem
"%PY%" -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu || goto problem
"%PY%" -m pip install -r requirements.txt || goto problem
"%PY%" -m pip check || goto problem
"%PY%" -c "import torch,stitch,basicpy,app,cellpose,quant" || goto problem
echo ok>.venv\ready-090
:launch
echo Keep this window open while using Mosaic Prep. Press Ctrl+C to quit.
"%PY%" app.py %*
if errorlevel 1 goto problem
exit /b 0
:problem
echo Check the error above and see README.md for setup help.
pause
exit /b 1
