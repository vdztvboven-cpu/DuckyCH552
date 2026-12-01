# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.4** — dark UI, flat controls, syntax-aware editor extras.

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- Undo / redo (**Ctrl+Z** / **Ctrl+Y**)
- Live **BOOT** device status (VID/PID 55E0)
- Progress bar (convert → compile → flash)
- Dark / light / nord / monokai / solarized / evil themes
- Auto-update check against GitHub Releases
- CI builds for **Windows** and **Linux**

## Download

[Releases](https://github.com/vdztvboven-cpu/DuckyCH552/releases) — Windows EXE and Linux binary.

## Run from source

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (one-time, needs internet).
2. Paste DuckyScript (or use snippets / New + template).
3. Put CH552 in **BOOT** mode (status shows ready).
4. Press **Upload**.

**Settings** = install toolchain, Zadig, detect chip, theme.

## Windows drivers

BOOT mode device (VID `4348` / `1A86`, PID `55E0`) → [Zadig](https://zadig.akeo.ie/) → **libusb-win32**.

## Build EXE locally

```bat
build_exe.bat
```

## Repo layout

```text
DuckyCH552/
  ducky_ch552.py              # GUI + converter
  tools/
    compiler/                 # arduino-cli + ch55xduino (first-launch install)
    flasher/ch55x_flash.py
    drivers/
  .github/workflows/          # Windows + Linux release builds
```
