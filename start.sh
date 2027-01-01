#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3.12 -m venv .venv
PY=.venv/bin/python
if [ ! -f .venv/ready-090 ]; then
  "$PY" -m pip install --upgrade pip
  if [ "$(uname -s)" = Linux ]; then
    "$PY" -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
  fi
  "$PY" -m pip install -r requirements.txt
  "$PY" -m pip check
  "$PY" -c 'import torch,stitch,basicpy,app,cellpose,quant'
  touch .venv/ready-090
fi
exec "$PY" app.py "$@"
