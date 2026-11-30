# DuckyCH552

Simple app: **paste DuckyScript → Upload** to a CH552 (convert + compile with ch55xduino + flash).

```
DuckyCH552/
  ducky_ch552.py
  tools/
    compiler/             # installs arduino-cli + CH55xDuino on first launch
    flasher/              # optional pyusb ISP fallback
    drivers/
```

## Download (Windows EXE)

GitHub Actions builds an EXE on every push to `main` and publishes it under
[**Releases**](https://github.com/vdztvboven-cpu/DuckyCH552/releases).

- Push to `main` → prerelease tag `build-<sha>`
- Tag `v1.0.0` (etc.) → full release with that version

## Run from source

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (one-time, needs internet).
2. Paste DuckyScript.
3. Put CH552 in **BOOT** mode.
4. Press **Upload**.

**Settings…** = reinstall toolchain, open Zadig, detect chip.

## Windows drivers

BOOT device (VID 4348 / 1A86, PID 55E0). Prefer the WCH/ch55xduino upload tool (used by Upload).
For the pyusb fallback: Zadig → **libusb-win32**.

## Build EXE locally

```bat
build_exe.bat
```

Toolchain data installs next to the EXE under `tools/compiler/` (not fully embedded).

## Manual CLI

```bash
python tools/compiler/setup_ch55xduino.py
python tools/compiler/compile_sketch.py /path/to/sketch --out /path/to/out
python tools/compiler/flash_firmware.py /path/to/out/*.hex
```
