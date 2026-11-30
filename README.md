# DuckyCH552

Simple app: **paste DuckyScript → Upload** to a CH552 (convert + compile with ch55xduino + flash).

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Script checker (unknown commands, empty script, huge DELAY)
- Live **BOOT device** status (VID/PID 55E0)
- Progress bar (convert → compile → flash)
- Light / dark theme
- Auto-update check against GitHub Releases
- CI builds for **Windows, Linux, macOS**

## Download

[Releases](https://github.com/vdztvboven-cpu/DuckyCH552/releases) — EXE / Linux / macOS binaries.

## Run from source

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (one-time, needs internet).
2. Paste DuckyScript (use **Check script** if you want).
3. Put CH552 in **BOOT** mode (status shows ready).
4. Press **Upload**.

## Build EXE locally

```bat
build_exe.bat
```
