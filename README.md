
[Code Guide](code-guide.md)

# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.7.0** — cyber terminal UI, templates, Find/Replace, richer export, portable mode, auto-update.

## Look

- Black background, neon red outlines/text
- Monospace (Consolas) throughout
- Uppercase section labels (PAYLOAD · BOOT · FLASH)
- Green status for READY / BOOT connected
- Themes: **cyber** (default), **black**, **crimson**, **light**

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- **Templates** (NEW menu): PowerShell, CMD, Notepad, Run, Hello World, Rickroll, WiFi skeleton, docs header
- **Find / Replace / Go to line** — `Ctrl+F` · `Ctrl+H` · `Ctrl+G`
- Undo / redo (**Ctrl+Z** / **Ctrl+Y**)
- **Export menu**: full package zip · firmware only (.hex/.bin) · source zip · save .txt
- Live BOOT device status + auto-upload on BOOT
- Portable mode (data next to the app)
- Auto-update check against GitHub releases
- CI: Windows + Linux releases

## Run

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (network).
2. Paste DuckyScript (or pick a template under **NEW**).
3. CH552 in **BOOT** mode.
4. Press **▶ UPLOAD**.

## Drivers (Windows)

BOOT device VID `4348` / `1A86`, PID `55E0` → [Zadig](https://zadig.akeo.ie/) → **libusb-win32**.

## Shortcuts

| Key | Action |
|-----|--------|
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Ctrl+F | Find |
| Ctrl+H | Replace |
| Ctrl+G | Go to line |
| Ctrl+Space / Tab | Autocomplete |
| Ctrl+Shift+P style menus | NEW templates · SNIPPETS · EXPORT |
