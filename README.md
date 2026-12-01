# DuckyCH552

Simple app: **paste DuckyScript → Upload** to a CH552.

```
DuckyCH552/
  ducky_ch552.py          # GUI
  tools/
    compiler/             # arduino-cli + ch55xduino (installed on first launch)
    flasher/ch55x_flash.py
    drivers/
```

## Use

```bash
pip install pyusb
python ducky_ch552.py
```

1. **First launch** asks to install the compiler (one-time, internet).
2. Paste DuckyScript.
3. Put CH552 in **BOOT** mode.
4. Press **Upload** (convert → compile → flash).

**Settings…** = install toolchain, Zadig, detect chip.

## Windows drivers

BOOT mode device (VID 4348 / 1A86, PID 55E0) → Zadig → **libusb-win32**.

## Build EXE

```bat
build_exe.bat
```
