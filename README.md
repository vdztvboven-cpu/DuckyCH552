# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.8.0** — Apple HIG–inspired UI (dark/light), quiet status bar, compile-then-auto-flash on BOOT.

## UI

- Default theme **dark** (system-like surfaces, blue primary, green status)
- **light** theme and optional **cyber**
- Clear hierarchy, calmer labels, more spacing
- Status bottom-left (green) instead of noisy success dialogs

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT**
- Syntax highlighting, autocomplete, snippets, live script check
- Templates, Find / Replace / Go to line (`Ctrl+F` · `Ctrl+H` · `Ctrl+G`)
- **Compile** then auto-flash when BOOT is detected
- Export: full package · firmware only · source zip · script
- Portable mode + update check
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
