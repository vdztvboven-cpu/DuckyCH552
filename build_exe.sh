#!/bin/sh
cd "$(dirname "$0")"
python3 -m pip install --upgrade pip pyinstaller pyusb
# Linux/macOS use : as path separator for --add-data
pyinstaller --noconfirm --onefile --windowed --name DuckyCH552 \
  --add-data "tools:tools" \
  --hidden-import=usb --hidden-import=usb.core --hidden-import=usb.util \
  ducky_ch552.py
echo "Built: dist/DuckyCH552"
