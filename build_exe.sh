#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install --upgrade pip pyinstaller pyusb
pyinstaller --noconfirm --onefile --windowed --name DuckyCH552 \
  --add-data "tools:tools" \
  --hidden-import=usb --hidden-import=usb.core --hidden-import=usb.util \
  ducky_ch552.py
echo "Built: dist/DuckyCH552"
