#!/bin/bash
# Runs Beat Foundry from source (first run installs the dependencies).
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python main.py "$@"
