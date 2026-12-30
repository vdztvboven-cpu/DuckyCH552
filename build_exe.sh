#!/bin/sh
set -e
cd "$(dirname "$0")"
python3 -m pip install --upgrade pip pyinstaller pyusb
python3 -m PyInstaller --noconfirm --onefile --windowed --name DuckyCH552 \
  --add-data "tools:tools" \
  --add-data "_payload:_payload" \
  --hidden-import=usb --hidden-import=usb.core --hidden-import=usb.util \
  --hidden-import=usb.backend.libusb1 \
  --hidden-import=urllib --hidden-import=urllib.request --hidden-import=urllib.error \
  --hidden-import=urllib.parse --hidden-import=http --hidden-import=http.client \
  --hidden-import=ssl --hidden-import=tarfile --hidden-import=zipfile \
  --hidden-import=platform --hidden-import=json --hidden-import=threading \
  --hidden-import=tempfile \
  --hidden-import=tkinter --hidden-import=tkinter.ttk \
  --hidden-import=tkinter.filedialog --hidden-import=tkinter.font \
  --hidden-import=tkinter.messagebox --hidden-import=tkinter.scrolledtext \
  ducky_ch552.py
if [ "$(uname -s)" = "Darwin" ]; then
  rm -f dist/DuckyCH552-macos.zip
  ditto -c -k --keepParent dist/DuckyCH552.app dist/DuckyCH552-macos.zip
  echo "Built: dist/DuckyCH552.app (zipped: dist/DuckyCH552-macos.zip)"
else
  echo "Built: dist/DuckyCH552"
fi
