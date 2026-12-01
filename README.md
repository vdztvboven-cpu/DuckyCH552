# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.6.0** — cyber terminal UI, neon red on black (original layout — not a clone of other tools).

## Look

- Black background, neon red outlines/text
- Monospace (Consolas) throughout
- Uppercase section labels (PAYLOAD · BOOT · FLASH)
- Green status for READY / BOOT connected
- Themes: **cyber** (default), **black**, **crimson**, **light**

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- Undo / redo (**Ctrl+Z** / **Ctrl+Y**)
- Live BOOT device status
- Progress bar + auto-upload on BOOT
- CI: Windows + Linux releases

## Run

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (network).
2. Paste DuckyScript.
3. CH552 in **BOOT** mode.
4. Press **▶ UPLOAD**.

## Drivers (Windows)

BOOT device VID `4348` / `1A86`, PID `55E0` → [Zadig](https://zadig.akeo.ie/) → **libusb-win32**.
