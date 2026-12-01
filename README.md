# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.6.0** — cyber terminal UI, neon red on black (original layout, not a clone of other tools).

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- Undo / redo (**Ctrl+Z** / **Ctrl+Y**)
- Live **BOOT** device status
- Progress bar (convert → compile → flash)
- Themes: **cyber** (default), **black**, **crimson**, **light**
- Auto-update check against GitHub Releases
- CI builds for **Windows** and **Linux**

## Run from source

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (one-time, needs internet).
2. Paste DuckyScript.
3. Put CH552 in **BOOT** mode.
4. Press **Upload**.

**Settings** = install toolchain, Zadig, detect chip, theme.

## Windows drivers

BOOT mode device (VID `4348` / `1A86`, PID `55E0`) → [Zadig](https://zadig.akeo.ie/) → **libusb-win32**.
