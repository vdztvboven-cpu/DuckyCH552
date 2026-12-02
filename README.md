# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.9.2** — Refined Apple HIG UI (system colors, typography hierarchy, breathing room, quiet status).

## UI (Apple Design principles)

- Default **dark** theme uses systemBackground / secondarySystemBackground / label hierarchy
- Primary action (**Upload**) is the clear accent; secondary actions stay calm
- SF Pro / Segoe UI / system fonts, generous padding, flat controls (no XP bevel)
- Status lives bottom-left in green — no success dialogs cluttering the flow
- Optional **light** and **cyber** (red/black) themes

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
