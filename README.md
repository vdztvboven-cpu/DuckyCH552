# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.9.6** - Plain desktop UI: system UI font, compact toolbar, low-saturation colours. The action bar wraps onto extra lines when the window gets narrow, so no button is ever cut off.

## UI

- **Dark** by default (flat grey); **Light** and **Cyber** (dark/red) optional
- System UI font for controls, monospace only for the script editor and log
- Compact toolbar: **Upload** is the primary action, the rest are standard buttons in one bar
- Short status line at the bottom; details and errors go to the log
- Toolbar wraps onto extra lines instead of clipping on narrow windows

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- Templates, Find / Replace / Go to line (`Ctrl+F` · `Ctrl+H` · `Ctrl+G`)
- **Compile** then auto-flash when BOOT is detected
- Export: full package · firmware only · source zip · script
- Portable mode + toolchain install
- CI: Windows + Linux releases

## Run

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (network) when needed.
2. Paste DuckyScript or pick **New** template.
3. **Compile**, put CH552 in **BOOT**, or press **Upload**.

## Drivers (Windows)

BOOT device VID `4348` / `1A86`, PID `55E0` → [Zadig](https://zadig.akeo.ie/) → **libusb-win32**.

## Build EXE

See `build_exe.bat` / GitHub Actions releases.
