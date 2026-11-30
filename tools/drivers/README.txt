CH552 / CH55x USB driver setup
==============================

The flasher talks to the chip only while it is in BOOTLOADER (ISP) mode.

Windows
-------
1. Hold the BOOT button, plug USB (or hold BOOT and press RESET), release BOOT.
2. Download Zadig: https://zadig.akeo.ie/
3. In Zadig: Options → List All Devices
4. Select "USB Module" (VID 4348 or 1A86, PID 55E0)
5. Target driver: libusb-win32  (or WinUSB)
6. Install / Replace Driver
7. Unplug and plug again still in BOOT mode.

Optional: place libusb-1.0.dll next to DuckyCH552.exe
  https://github.com/libusb/libusb/releases

Linux
-----
Install the udev rule (the main app can do this for you):

  SUBSYSTEM=="usb", ATTR{idVendor}=="4348", ATTR{idProduct}=="55e0", MODE="0666"
  SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="55e0", MODE="0666"

  sudo udevadm control --reload-rules && sudo udevadm trigger

macOS
-----
  brew install libusb
  pip install pyusb

Then put the chip in BOOT mode and use Flash from the app.
