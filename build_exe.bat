@echo off
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install pyinstaller pyusb
pyinstaller --noconfirm --onefile --windowed --name DuckyCH552 ^
  --add-data "tools;tools" ^
  --add-data "_payload;_payload" ^
  --hidden-import=usb --hidden-import=usb.core --hidden-import=usb.util ^
  --hidden-import=urllib --hidden-import=urllib.request --hidden-import=urllib.error ^
  --hidden-import=urllib.parse --hidden-import=http --hidden-import=http.client ^
  --hidden-import=ssl --hidden-import=certifi ^
  --hidden-import=tarfile --hidden-import=zipfile --hidden-import=platform ^
  --hidden-import=json --hidden-import=threading --hidden-import=tempfile ^
  --hidden-import=ducky_core ducky_ch552.py
echo.
echo Built: dist\DuckyCH552.exe
echo On first run, tools are copied next to the EXE and the compiler installs there.
pause
