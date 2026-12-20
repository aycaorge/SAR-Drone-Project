#!/bin/zsh
cd "$(dirname "$0")/.."
.venv/bin/python tools/find_stream.py
echo; echo "Done. You can close this window and reconnect to the internet."
