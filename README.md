# DuckyCH552

Paste **DuckyScript** → **Upload** to a CH552 (convert + compile with ch55xduino + flash).

**v1.10.0** — cross-platform desktop app for **Windows, Linux and macOS** (Intel + Apple Silicon): thread-safe UI updates, portable per-user data fallback for read-only app bundles, complete layout maps, safer firmware, macOS USB detection, and automatic GitHub releases on every push.

## UI

- **Dark** by default (flat grey); **Light** and **Cyber** (dark/red) optional
- System UI font for controls, monospace only for the script editor and log
- Compact toolbar: **Upload** is the primary action, the rest are standard buttons in one bar
- Short status line at the bottom; details and errors go to the log
- Toolbar wraps onto extra lines instead of clipping on narrow windows

## Features

- Layouts: **US, AZERTY, DE, UK, ES, IT, PT, SE, NO, BR**
- Syntax highlighting, autocomplete, snippets, live script check
- Templates, Find / Replace / Go to line (`Ctrl+F` · `Ctrl+H` · `Ctrl+G`)
- **Compile** then auto-flash when BOOT is detected
- Export: full package · firmware only · source zip · script
- Portable mode + toolchain install
- CI: Windows + Linux + macOS (x64 & arm64 `.app`) releases on every push

## Run

```bash
pip install pyusb
python ducky_ch552.py
```

1. First launch installs the compiler (network) when needed.
2. Paste DuckyScript or pick **New** template.
3. **Compile**, put CH552 in **BOOT**, or press **Upload**.

Windows/Linux/macOS packages are attached to every GitHub Release.
- **Windows:** `DuckyCH552-windows.exe`
- **Linux:** `DuckyCH552-linux` (`chmod +x`, needs `python3-tk` and `libusb-1.0-0`)
- **macOS Intel:** `DuckyCH552-macos-x64.zip` (unzip, move to Applications)
- **macOS Apple Silicon:** `DuckyCH552-macos-arm64.zip` (unzip, move to Applications)

macOS unsigned builds: right-click the app → **Open** the first time. On Apple
Silicon the CH55xDuino compiler toolchain is x86_64 only, so install Rosetta 2
once for firmware compilation: `softwareupdate --install-rosetta --agree-to-license`.
The desktop app itself runs natively on Apple Silicon.

## Drivers

BOOT device VID `4348` / `1A86`, PID `55E0`.

- **Windows:** [Zadig](https://zadig.akeo.ie/) → **libusb-win32** (or WinUSB)
- **Linux:** `sudo bash tools/drivers/install_udev.sh` and `libusb-1.0-0`
- **macOS:** `brew install libusb` + `python3 -m pip install pyusb` (no vendor driver needed)

## Build locally

```bash
./build_exe.sh        # Linux/macOS
build_exe.bat         # Windows
```

GitHub Actions (`.github/workflows/build-release.yml`) builds all platforms and
creates a release for every push. Non-tag pushes get a unique
`v<version>-build.<run_number>` tag.
