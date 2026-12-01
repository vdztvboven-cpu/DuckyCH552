# DuckyCH552

A lightweight desktop GUI for converting DuckyScript payloads, compiling them with `ch55xduino`, and flashing them directly onto a WCH CH552 microcontroller.

## Project Structure

```text
DuckyCH552/
├── ducky_ch552.py              # Main GUI application
└── tools/
    ├── compiler/               # arduino-cli + ch55xduino core (downloaded on first run)
    ├── flasher/
    │   └── ch55x_flash.py      # USB bootloader flashing script
    └── drivers/                # Driver utilities (Zadig)
```

## Quick Start

Install the Python dependency and launch the GUI:

```bash
pip install pyusb
python ducky_ch552.py
```

1. **Install toolchain:** On first launch, the app will prompt you to download `arduino-cli` and the `ch55xduino` board core (requires an internet connection).
2. **Write payload:** Paste or type your DuckyScript into the editor.
3. **Enter bootloader:** Connect your CH552 board in **BOOT** mode.
4. **Flash:** Click **Upload** to automatically convert the script to C/Arduino code, compile the binary, and flash it over USB.

You can manage the toolchain, launch Zadig, or check if your chip is detected anytime via the **Settings** menu.

## Windows Driver Setup

To allow `pyusb` to communicate with the CH552 bootloader on Windows, you need to bind the `libusb-win32` driver:

1. Put the CH552 into **BOOT** mode and plug it in.
2. Open **Zadig** (available via **Settings** or in `tools/drivers/`).
3. Select the bootloader device (`VID: 4348` or `1A86`, `PID: 55E0`).
4. Install **libusb-win32** as the target driver.

*Note: On Linux, make sure your user has permissions for the USB device (via a `udev` rule for `1a86:55e0` or `4348:55e0`) so you don't have to run the script as root.*

## Building a Standalone Executable (Windows)

To package the app into a standalone `.exe`:

```bat
build_exe.bat
```
