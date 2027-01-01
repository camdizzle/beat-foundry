#!/bin/bash
# Builds "Beat Foundry.app" and BeatFoundry-1.5.0.dmg on macOS.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
python packaging/make_icon.py
python -m pytest tests -q
pyinstaller packaging/BeatFoundry.spec --noconfirm
"dist/Beat Foundry.app/Contents/MacOS/BeatFoundry" --selftest
rm -rf dist/dmg && mkdir -p dist/dmg
cp -R "dist/Beat Foundry.app" dist/dmg/
ln -s /Applications dist/dmg/Applications
hdiutil create -volname "Beat Foundry" -srcfolder dist/dmg -ov -format UDZO dist/BeatFoundry-1.5.0.dmg
echo "Installer: dist/BeatFoundry-1.5.0.dmg"
