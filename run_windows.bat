@echo off
rem Runs Beat Foundry from source (first run installs the dependencies).
cd /d "%~dp0"
if not exist .venv ( py -m venv .venv || python -m venv .venv )
.venv\Scripts\python -m pip install -q -r requirements.txt
start "" .venv\Scripts\pythonw main.py %*
