# DuckyCH552

Turn a **CH552 USB microcontroller board** into a programmable USB keyboard with **DuckyScript**.

You write a short script in the desktop app, click **Compile**, put the board into
**BOOT** mode, and the app builds and flashes the firmware over USB. After that,
plugging the board into a computer makes it act like a keyboard and type the script.

**Version:** v1.10.0 · **Platforms:** Windows, Linux, macOS (Intel and Apple Silicon) · **License:** not specified (no `LICENSE` file is included in this repository)

> **Use only on computers and devices you own or have clear permission to test.**
> A DuckyCH552 board acts as a real USB keyboard: it can open terminals, type
> commands, and change settings on whatever computer it is plugged into. Test with
> harmless scripts first (for example, typing "Hello" into an empty text editor).
> Do not leave a programmed board plugged into an unattended computer.

---

## Contents

1. [What you need](#1-what-you-need)
2. [How DuckyCH552 works](#2-how-duckych552-works)
3. [Quick start: flash your first script](#3-quick-start-flash-your-first-script)
4. [Installing USB access (drivers)](#4-installing-usb-access-drivers)
5. [BOOT mode: getting the chip ready to flash](#5-boot-mode-getting-the-chip-ready-to-flash)
6. [Using the app](#6-using-the-app)
7. [DuckyScript basics](#7-duckyscript-basics)
8. [Troubleshooting](#8-troubleshooting)
9. [FAQ](#9-faq)
10. [Run from source](#10-run-from-source)
11. [Manual command line](#11-manual-command-line)
12. [Build and release](#12-build-and-release)
13. [Project layout](#13-project-layout)

---

## 1. What you need

### Hardware

- **A CH552 board with a USB connection.** Common examples are CH552G / CH552E /
  CH552T development boards, "CH552 USB stick" boards, or small CH552 macro-pads.
  The chip has USB built in, so no separate USB-to-serial adapter or programmer is
  required.
- **A USB data cable** (or a direct USB-A plug on the board). Some micro-USB /
  USB-C cables are **charge-only** and cannot flash or type. If the board lights
  up but the computer never notices it, try a different cable first.
- **A host computer** running Windows 10/11, Linux, or macOS, with a free USB port.
  Prefer a port directly on the computer, not a hub or dock, while flashing.
- **A way to put your board into BOOT mode.** Most boards have a small **BOOT**
  button. Some have a magnet/hall-sensor trigger. Bare boards may need a pair of
  pads shorted. See [BOOT mode](#5-boot-mode-getting-the-chip-ready-to-flash).

### Software and downloads

- **The DuckyCH552 app:** download it from the
  [GitHub Releases page](https://github.com/vdztvboven-cpu/DuckyCH552/releases).
  You do not need Python or the Arduino IDE to use a packaged release.
- **Internet access on the host computer, once:** on first run the app downloads
  the open-source **arduino-cli** tool and the **CH55xDuino** board package
  (including the SDCC compiler). This is roughly 50–100 MB and is kept for later
  use. The target computer does **not** need internet, Python, or any drivers.
- **USB driver/access setup on the host computer, once per computer:** Zadig on
  Windows, a udev rule on Linux, or libusb on macOS. The app can help with this;
  details are in [Installing USB access](#4-installing-usb-access-drivers).

### What a CH552 is (in one paragraph)

A CH552 is a tiny, inexpensive 8-bit microcontroller made by WCH with a built-in
USB controller. It has a small amount of flash memory (about 14 KB usable for
your program). Inside the chip is a **factory USB bootloader**: a permanent
program that listens over USB for new firmware. You do not need to "burn a
bootloader" or buy a hardware programmer. `DuckyCH552` converts your script into
firmware, compiles it with SDCC/ch55xduino, and sends it to that bootloader.

---

## 2. How DuckyCH552 works

1. **You write DuckyScript** in the app, for example `STRING Hello` or
   `GUI r` followed by `STRING notepad`.
2. **The app converts the script** into a small C program for the CH552 and
   compiles it with `arduino-cli` + `CH55xDuino` + `SDCC`. This happens on your
   host computer, not on the CH552.
3. **You put the CH552 into BOOT mode.** It then shows up as a USB device with
   vendor/product ID `4348:55E0` or `1A86:55E0` instead of as a keyboard.
4. **The app flashes the compiled firmware** to the CH552 over USB.
5. **The CH552 restarts** and runs the new firmware. From then on, whenever it is
   plugged into a USB port, it enumerates as a standard USB HID keyboard, waits
   for the **Boot delay**, and types your script. It stores the script in its
   firmware; there is no SD card and no driver on the target computer.

The board types the script **once each time it powers up**. To run it again,
unplug the board and plug it back in. To change the script, repeat the compile
and flash steps from the host computer.

> The app's top-right status shows `● BOOT ...` only while the chip is in BOOT
> mode. After a successful flash the board restarts as a keyboard, the BOOT device
> disappears, and that indicator is supposed to go away.

---

## 3. Quick start: flash your first script

This walkthrough is written for someone who has never flashed a microcontroller.
Do it in order. The first flash takes a few minutes because of the one-time
compiler download; later flashes are much faster.

### Step 1 — Download and start the app

Go to the [Releases page](https://github.com/vdztvboven-cpu/DuckyCH552/releases)
and pick the file for your computer:

| Your computer | Download this | How to start |
|---|---|---|
| Windows 10/11 | `DuckyCH552-windows.exe` | Double-click it. If Windows SmartScreen appears, click **More info → Run anyway** (the build is not code-signed). |
| Linux x86_64 | `DuckyCH552-linux` | Run `chmod +x DuckyCH552-linux` once, then `./DuckyCH552-linux`. You may need `libusb-1.0-0` and `python3-tk` from your package manager. |
| macOS, Intel | `DuckyCH552-macos-x64.zip` | Unzip, drag `DuckyCH552.app` to Applications. First launch: right-click the app → **Open** → **Open**. |
| macOS, Apple Silicon (M1/M2/M3/M4) | `DuckyCH552-macos-arm64.zip` | Same as macOS Intel, but use this zip. |

**macOS notes**

- The builds are unsigned and not notarized. If right-click → Open is refused, go
  to **System Settings → Privacy & Security** and click **Open Anyway**. As a last
  resort run: `xattr -dr com.apple.quarantine /Applications/DuckyCH552.app`.
- Install **libusb** once for USB communication: `brew install libusb`
  (install [Homebrew](https://brew.sh) first if you do not have it).
- On Apple Silicon, the CH55xDuino compiler toolchain is x86_64-only. Install
  Rosetta 2 once if firmware compilation fails:
  `softwareupdate --install-rosetta --agree-to-license`.
  The desktop app itself runs natively on Apple Silicon.
- The packaged app includes `pyusb`. You only need `python3 -m pip install pyusb`
  if you run the app from source.

**Linux notes**

- Install USB access and runtime libraries if needed. On Debian/Ubuntu:

  ```bash
  sudo apt install libusb-1.0-0 python3-tk
  ```

  Fedora uses `libusb1` and `python3-tkinter`; Arch uses `libusb` and `tk`.
- No Python installation is required for the packaged binary, but the one-file
  binary still uses the system Tk/libusb libraries shown above.

**Where the app stores its data**

The app is portable by default. If it can write next to itself, it keeps
`ducky_ch552_config.json`, `payload_library.json`, and the downloaded compiler in
that folder. If the app is in a read-only place (for example `/Applications` on
macOS, `/usr/local/bin` on Linux, or `Program Files` on Windows), it uses a
per-user folder instead:

| Platform | Fallback data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\DuckyCH552` |
| macOS | `~/Library/Application Support/DuckyCH552` |
| Linux | `~/.local/share/DuckyCH552` (`$XDG_DATA_HOME/DuckyCH552`) |

You can see the exact folder the app is using in **Settings** under **DATA**.

### Step 2 — Install the compiler

The first time the app starts, it asks:

> Compiler tools are not installed yet. Install arduino-cli + CH55xDuino (SDCC) now?

Click **Yes**. Wait for the download and installation to finish (progress is
shown in the log at the bottom of the window). You need internet for this step.
When it finishes you will see a **Toolchain installed** message.

If you click **No**, you can install it later from **Settings → Install compiler
(arduino-cli + ch55xduino)**. You do not need to install the Arduino IDE, SDCC,
or Python separately; the app does it for you.

### Step 3 — Install USB access (drivers) on the host

This is the step that usually trips people up. The CH552 bootloader is not a
normal keyboard or serial port, so the operating system needs permission or a
compatible driver to talk to it. Do this **once per host computer** (repeat after
switching to a different USB port only if you used a port-specific tool; normally
once is enough).

The easiest route is the app: open **Settings → Install drivers**. Follow the
platform-specific instructions in [Installing USB access](#4-installing-usb-access-drivers)
below.

> On Windows this launches **Zadig**, and you must have the board plugged in while
> in **BOOT mode** so the bootloader appears in Zadig's device list. It is normal
> for the bootloader to disappear after a few seconds; see the BOOT mode section.

### Step 4 — Write a harmless first script

Close any important unsaved documents on the host computer. In the editor, replace
the example script with this minimal, harmless payload:

```text
REM My first payload
STRING Hello from DuckyCH552!
ENTER
```

What each line means:

- `REM ...` is a comment; it does nothing.
- `STRING Hello from DuckyCH552!` types the text one character at a time.
- `ENTER` presses the Enter key.

Leave the **Layout** dropdown matching the keyboard layout of the **target**
computer. For most US/UK setups `us` or `uk` is right; for Germany choose `de`,
for France/Belgium-style layouts choose `az`, and so on. The full list is in
[DuckyScript basics](#7-duckyscript-basics).

Keep **Auto-upload on BOOT** checked (it is on by default), and leave
**Boot delay** at `500` for now. Click **Check** if you want to validate the
script; the bottom status line should say `● Script OK`. Fix anything reported in
the log before continuing.

> **Before the first flash:** this script is designed to be safe. It only types
> text. When flashing finishes, the board restarts and may immediately type that
> text into whatever window has focus on the host computer. That is expected. If
> you want to watch it work in a controlled way, flash first, then unplug the
> board, open an empty text editor, click inside it, and plug the board back in.

### Step 5 — Compile the firmware

Click **Compile** (not **Upload** yet).

- The app converts the script, builds the `.ino` firmware, and logs the compiler
  output. The first compile can take 10–30 seconds.
- With **Auto-upload on BOOT** checked, the app then says
  `Compiled, waiting for BOOT` in the status line and watches for the board. This
  is the best mode for a beginner because the bootloader only stays available for
  a short time.
- If Auto-upload is unchecked, the status says `Compiled, press Upload`. You will
  then press **Upload** after entering BOOT mode. The app remembers the compiled
  firmware if the script and settings have not changed.

### Step 6 — Put the CH552 into BOOT mode

Use the method that matches your board:

- **Most boards with a BOOT button:** unplug the board. Hold **BOOT** down, plug
  the USB cable into the computer, wait about one second, then release **BOOT**.
- **Boards with BOOT and RESET buttons:** hold **BOOT**, press and release
  **RESET**, then release **BOOT**. Or hold BOOT while plugging in.
- **Boards with a hall sensor / magnet trigger:** with the board unplugged, hold a
  small magnet against the marked sensor end (often near the USB plug), plug the
  board in, and hold the magnet there for about a second. Then remove it.
- **A brand-new, never-programmed CH552:** it often starts in BOOT automatically
  the first time it is plugged in.
- **Bare boards with no button and no magnet:** look for two pads labelled `R12`
  (or your board's BOOT/pad documentation). Short those pads with tweezers or a
  paper clip while plugging the board in. Do not short random pads or anything
  marked 5V/VBUS. If your board uses a specific pin instead, follow the board's
  own schematic (`P1.5` to GND or `P3.6`/D+ to 3.3 V on some bare CH552G designs).

Full details and variations are in [BOOT mode](#5-boot-mode-getting-the-chip-ready-to-flash).

When the board is in BOOT mode, the device list on the host will show a USB device
with **VID `4348` or `1A86` and PID `55E0`** (it may be named "USB Module" or
similar). The app's top-right label briefly changes to `● BOOT ...` and the
device is detected within about a second.

> **Important:** the CH552 bootloader only listens for a few seconds after it is
> connected if nobody starts flashing. That is why you compile **first**, then plug
> the board in. If you wait too long, unplug the board and plug it in again while
> holding BOOT / the magnet.

### Step 7 — Flash

With **Auto-upload on BOOT** checked and the firmware already compiled, the app
sees the BOOT device, switches to `Flashing…`, and finishes with **`● FLASH OK`**.

If Auto-upload is unchecked, click **Upload** immediately after plugging the board
in, while it is still in BOOT mode.

During the flash:

- Do not unplug the board or close the app.
- The progress bar moves through compile/flash stages and the log shows the
  flasher output.
- If the first upload method fails, the app automatically tries a built-in pyusb
  fallback flasher.

If the board is not in BOOT mode when **Upload** is pressed, the app either says
`Compiled, waiting for BOOT` (when it had to compile first) or shows a
`Flash failed` / `Not in BOOT mode` message (when it used already-compiled
firmware). That is not a crash: put the board into BOOT mode and press **Upload**
again (or let Auto-upload detect it).

### Step 8 — Test the payload

After a successful flash, the CH552 restarts into keyboard mode. The BOOT indicator
will disappear from the app because the chip is no longer a bootloader; it is now a
USB keyboard.

1. Unplug the board from the host.
2. On the target computer (it can be the same computer), open a plain text editor
   with an empty document, such as Notepad, TextEdit, gedit, or Kate.
3. Click inside the empty document so it has keyboard focus.
4. Plug the CH552 into the target. After the **Boot delay** (500 ms by default) it
   types the text and presses Enter.

You should see `Hello from DuckyCH552!` appear. If you do, everything worked. If
the characters are wrong, see [Troubleshooting](#8-troubleshooting); the usual
cause is that the Layout dropdown does not match the target's keyboard layout.

### Changing the script and flashing again

Edit the script, click **Compile**, then repeat the BOOT-mode step. The board is
running keyboard firmware now, so it will not enter BOOT by itself: unplug it,
hold BOOT or the magnet, and plug it back in while the app is waiting (or press
**Compile** again first and then enter BOOT). Auto-upload will detect it and flash
the new firmware.

### What if my board has no BOOT button?

That is common. See [BOOT mode](#5-boot-mode-getting-the-chip-ready-to-flash) for
the magnet/hall-sensor method and the R12/P1.5 pad method. If you are unsure which
method your board uses, check the board's printed labels and seller documentation
before shorting anything. If your board has a "BOOT" or "KEY" button, use that.

---

## 4. Installing USB access (drivers)

The CH552 bootloader uses vendor/product IDs:

- VID `4348` or `1A86`
- PID `55E0`

These instructions are for the **host computer** you flash from. The target
computer needs no drivers at all; it just sees a standard USB keyboard. USB access
only matters while the chip is in BOOT mode.

### Windows 10/11

1. Put the CH552 into **BOOT** mode (hold BOOT while plugging it in, or hold the
   magnet while plugging it in).
2. Open **Settings → Install drivers** in DuckyCH552. The app downloads and opens
   **Zadig** (elevated). If you prefer, download Zadig yourself from
   <https://zadig.akeo.ie/> and run it as Administrator.
3. In Zadig, enable **Options → List All Devices**.
4. In the device dropdown, select the entry whose USB ID is **4348** or **1A86**
   and **55E0**. It is often called "USB Module" or "USB Device". Check the IDs
   before doing anything else.
5. Choose target driver **libusb-win32** (recommended; **WinUSB** also works for
   most users) and click **Install Driver** / **Replace Driver**.
6. Wait until Zadig reports success, close Zadig, and unplug/replug the board in
   BOOT mode.

> **Do not replace drivers for any other device.** If the selected entry is your
> mouse, keyboard, webcam, audio interface, or a hub rather than `4348`/`1A86` +
> `55E0`, stop and select the correct entry. Replacing the wrong driver can break
> that device until you uninstall its driver in Device Manager.

**If the board disappears from Zadig too quickly:** the CH552 bootloader times out
after a few seconds. You can pre-install the driver without the board connected:
in Zadig choose **Device → Create New Device**, set the USB ID to `4348` and
`55E0`, choose **libusb-win32**, and click **Install Driver**. Then plug the board
in in BOOT mode. (If your version of Zadig does not offer this option, simply keep
re-plugging the board in BOOT mode and select it quickly.)

Windows should install the driver once. After that, `Settings → Detect CH552 in
BOOT` should report the device.

### Linux

No proprietary driver is needed. Linux only needs permission to access the USB
device, normally via a udev rule, plus `libusb`.

The easy way: put nothing special in place, open **Settings → Install drivers** in
DuckyCH552, and enter your password if `pkexec` asks. The app installs the rule for
you.

Manual method (works for the packaged binary and from source):

```bash
sudo tee /etc/udev/rules.d/99-ch55x.rules >/dev/null <<'EOF'
SUBSYSTEM=="usb", ATTRS{idVendor}=="4348", ATTRS{idProduct}=="55e0", MODE="0666"
SUBSYSTEM=="usb", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55e0", MODE="0666"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
```

Then unplug and replug the board in BOOT mode. If you are running from a source
checkout, `sudo bash tools/drivers/install_udev.sh` does the same thing.

Make sure libusb is installed; on Debian/Ubuntu:

```bash
sudo apt install libusb-1.0-0
```

Check that the bootloader is visible with `lsusb | grep -i 55e0`. You should see
an entry with `4348:55e0` or `1a86:55e0`. If nothing shows up, the issue is cable,
BOOT entry, or hardware, not permissions.

### macOS

No vendor driver is needed for the CH552 bootloader. Install libusb and (if you
run from source) pyusb:

```bash
brew install libusb
python3 -m pip install pyusb   # only needed when running from source
```

The packaged app already bundles pyusb. The app checks the usual Homebrew and
MacPorts locations (`/opt/homebrew/lib`, `/usr/local/lib`, `/opt/local/lib`, and
the Command Line Tools library folder) for `libusb-1.0.dylib`.

Open **Settings → Install drivers** to let the app check for libusb, or use
**Settings → Detect CH552 in BOOT** while the board is in BOOT mode. On Apple
Silicon, remember to install Rosetta 2 if you have not done so already:

```bash
softwareupdate --install-rosetta --agree-to-license
```

### After installing drivers

Enter BOOT mode on the board and use **Settings → Detect CH552 in BOOT**. If it
reports `● BOOT detected`, you are ready to flash. Unplug and replug once if the
old device state seems stuck.

---

## 5. BOOT mode: getting the chip ready to flash

BOOT mode is a special startup mode built into the CH552. It runs before your
firmware and accepts new firmware over USB. The app can only flash while the board
is in BOOT mode.

### How to enter BOOT mode

Always start with the board **unplugged** from USB. Then use one of these methods:

| Board type | What to do |
|---|---|
| **BOOT button** (most common) | Hold **BOOT** down. Plug the USB cable in. Wait about one second, then release **BOOT**. The board should appear as a bootloader device, not a keyboard. |
| **BOOT + RESET buttons** | Hold **BOOT**. Press and release **RESET** briefly. Release **BOOT**. Alternatively hold BOOT while plugging in. |
| **Hall sensor / magnet trigger** | Some CH552 "USB dongle" boards have a hall sensor instead of a button. With the board unplugged, hold a small magnet against the sensor/USB end. Plug the board in while keeping the magnet in place for about one second, then remove it. |
| **Never-programmed CH552** | A factory-fresh chip with no user firmware usually starts in BOOT automatically on first plug-in. Once you flash it, you must use the button/magnet/pads to get back into BOOT. |
| **Bare CH552G / pads only** | Look for `R12` pads or your board's labelled BOOT pads. Short the two pads with metal tweezers or a paper clip while plugging the board in, then remove the short. On some bare designs the boot pin is `P1.5` to GND or `P3.6`/D+ pulled to 3.3 V through a resistor. Use your board's documentation; do not short random pads or power rails. |

### Important timing rule

The CH552 bootloader gives you only a short window (a few seconds) to start
flashing after it powers up. For reliable flashing:

1. **Compile first** while the board is unplugged. Wait for the compiler to
   finish (`Compiled, waiting for BOOT` with Auto-upload enabled).
2. Then enter BOOT mode. With Auto-upload on, the app checks for the device about
   twice per second and starts flashing as soon as it sees it.
3. If the bootloader still times out, unplug the board and re-enter BOOT mode;
   the firmware is already compiled, so just plug it in again.

If you plug the board into BOOT mode *before* clicking Compile, it will often
leave BOOT mode while the compiler is still working. That is normal; re-enter BOOT
mode after compilation finishes.

### How to tell it is in BOOT mode

- The app's top-right status changes to `● BOOT ...` (for example `● BOOT BOOT
  ready (VID 4348:55E0)` or similar).
- **Linux:** `lsusb` shows `4348:55e0` or `1a86:55e0`.
- **Windows:** Device Manager / Zadig shows a USB device with VID `4348` or `1A86`
  and PID `55E0` (often "USB Module" or "Unknown device").
- **macOS:** System Information → USB shows the device, or use **Settings → Detect
  CH552 in BOOT**.
- The board may not light any LED and will **not** type anything while in BOOT
  mode. That is normal.

After a successful flash the board restarts as a normal USB keyboard. The BOOT
device disappears, and the app's `● BOOT` indicator turns off. This is expected.

### Re-entering BOOT mode after flashing

The DuckyCH552 firmware does not leave a serial port or bootloader command
interface running. To reflash, always unplug the board and force BOOT mode again
with the button, magnet, or pads.

### Can I brick the CH552?

The factory USB bootloader is separate from your application flash and is not
erased by normal firmware uploads. If a flash is interrupted or fails, the usual
recovery is simply: re-enter BOOT mode and flash again. You would need physical
damage or an unusual hardware fault to make the chip unrecoverable. This app does
not back up the firmware that was on the board before you flashed it; flashing
replaces that firmware.

---

## 6. Using the app

The window is intentionally simple: script editor at the top, status and options
below it, and the log at the bottom.

### Top controls

| Control | What it does |
|---|---|
| **Layout** | Keyboard layout the **target** computer uses. Must match the target's OS keyboard layout, otherwise symbols come out wrong. The dropdown uses short codes (`us`, `az`, `de`, `uk`, `es`, `it`, `pt`, `se`, `no`, `br`). |
| **Key delay** | Extra hold/gap time in milliseconds around each key press. Default `2`. If a slow target misses or repeats characters, try `10`–`20`. |
| **Boot delay** | Time in milliseconds the firmware waits after USB initialisation before typing. Default `500`. Increase to `1500`–`3000` for slow booting computers or BIOS/UEFI, then recompile and reflash. |
| **Runtime estimate** | Approximate time the payload will take after the boot delay, shown next to the controls. |
| **Auto-upload on BOOT** | When checked, a compiled firmware is flashed automatically as soon as a board enters BOOT mode. Leave this on unless you have a reason to disable it. |

### Buttons

| Button | What it does |
|---|---|
| **Upload** | Compiles the script if there is no up-to-date firmware, then flashes. If the script and settings have not changed since the last compile, it reuses the compiled firmware. |
| **Compile** | Converts and compiles the script into firmware. With Auto-upload on, also arms automatic flashing when BOOT is detected. |
| **Check** | Runs the script validator and reports errors/warnings without building or flashing. |
| **Save .ino** | Saves the generated Arduino `.ino` source to a file. |
| **Open** | Loads a DuckyScript text file into the editor. |
| **New** | Opens the template menu. Templates include **Documentation header**, **Open PowerShell**, **Open CMD**, **Open Notepad**, **Run dialog + type**, **Hello World (Notepad)**, **Rickroll**, **WiFi profile dump (skeleton)**, and **Empty**. The Windows templates use `GUI r` (the Windows Run dialog), so adapt them for macOS/Linux. |
| **Snippets** | Inserts reusable snippets such as `gui-r`, `notepad`, `cmd`, `powershell`, `save-desktop`, `select-all`, `copy`, and `paste`. |
| **Find** | Find, replace, and Go to line dialogs. Keyboard shortcuts: `Ctrl+F` find, `Ctrl+H` replace, `Ctrl+G` go to line. |
| **Library** | Save named payloads and load/delete them later. Stored in `payload_library.json` in the data folder shown under Settings. |
| **Export** | **Full package (.zip: script + .ino + firmware)**, **Firmware only (.hex / .bin)**, **Source zip (script + .ino)**, or **Save DuckyScript (.txt)**. Exporting firmware requires the compiler to be installed. |
| **Shortcuts** | Shows the keyboard shortcuts and BOOT-mode reminder. |
| **Settings** | Install the compiler, install drivers, detect CH552 in BOOT, view the data folder, and choose the theme. |

### Themes and shortcuts

- **Dark** (default), **Light**, and **Cyber** (dark/red) themes.
- `Ctrl+Z` / `Ctrl+Y` undo/redo; `Ctrl+Shift+Z` redo too.
- `Tab` or `Ctrl+Space` triggers autocomplete in the editor.
- The bottom log shows compiler output, flashing details, and errors. If something
  fails, open the log panel and read the last lines before changing anything.

### Typical status messages

| Message | Meaning |
|---|---|
| `Ready` | App is idle. |
| `○ Not in bootloader` / `No device` | No CH552 bootloader currently visible; normal while the board is unplugged or running keyboard firmware. |
| `● BOOT ...` | Bootloader detected; the chip is ready to receive firmware. |
| `Compiling…` | Compiler is running. |
| `Compiled, waiting for BOOT` | Firmware built; Auto-upload is armed; plug the board in while holding BOOT/magnet. |
| `Compiled, press Upload` | Firmware built; Auto-upload is off; enter BOOT mode and press Upload. |
| `Flashing…` | Upload is in progress. Do not unplug the board. |
| `● FLASH OK` | Flash completed successfully; the board should restart as a keyboard. |
| `Compile failed` / `Flash failed` | See the log panel and the Troubleshooting section. |

---

## 7. DuckyScript basics

DuckyScript is a simple line-based language. Commands are case-insensitive for
keywords; text after `STRING` is kept as typed. Blank lines are ignored.

```text
REM Comment lines start with REM
DELAY 500
GUI r
DELAY 500
STRING notepad
ENTER
DELAY 900
STRING Hello from DuckyCH552!
ENTER
```

### Supported commands

| Command | Example | Description |
|---|---|---|
| `REM` | `REM my payload` | Comment; ignored. |
| `DELAY` | `DELAY 1000` | Wait that many milliseconds (1000 = 1 second). Long delays are sent in chunks automatically. |
| `DEFAULT_DELAY` / `DEFAULTDELAY` | `DEFAULT_DELAY 20` | Extra pause in milliseconds after each command (max 255). Default `0`. |
| `STRING` | `STRING hello world` | Types the rest of the line. Spaces and punctuation are included; do not add quotes unless you want quotes typed. |
| `STRINGLN` | `STRINGLN hello world` | Types the text and presses Enter. |
| `ENTER`, `TAB`, `ESC` | `ENTER` | Press a special key. Also supported: `SPACE`, `BACKSPACE`, `DELETE`/`DEL`, `INSERT`, `HOME`, `END`, `PAGEUP`, `PAGEDOWN`, `UP`/`UPARROW`, `DOWN`/`DOWNARROW`, `LEFT`/`LEFTARROW`, `RIGHT`/`RIGHTARROW`, `CAPSLOCK`, `PRINTSCREEN`, `SCROLLLOCK`, `PAUSE`, `MENU`, and `F1`–`F12`. |
| Modifiers | `CTRL c`, `CTRL ALT t`, `GUI r`, `SHIFT F10` | Hold modifiers while pressing a key. Supported modifiers: `CTRL`/`CONTROL`, `SHIFT`, `ALT`, `GUI`/`WINDOWS`/`COMMAND`, and right-side variants `RCTRL`, `RSHIFT`, `RALT`. |
| `REPEAT` | `REPEAT 3` | Repeats the previous action/command three more times. For example, `DOWN` followed by `REPEAT 2` sends Down three times total. |
| Trailing repeat count | `DOWN 3` | Key commands also accept a trailing count to press the key multiple times. |

Key combinations use spaces, not `+`: write `CTRL ALT t`, not `CTRL+ALT+t`.
`GUI` is the Windows key on Windows and the Command key on macOS.

Supported keyboard layouts in the **Layout** dropdown:

| Code | Full layout name |
|---|---|
| `us` | US QWERTY |
| `az` | Belgian AZERTY |
| `de` | German QWERTZ |
| `uk` | UK QWERTY |
| `es` | Spanish QWERTY |
| `it` | Italian QWERTY |
| `pt` | Portuguese QWERTY |
| `se` | Swedish QWERTY |
| `no` | Norwegian QWERTY |
| `br` | Brazilian ABNT2 |

### Layout rules

- Pick the layout of the **target** computer. If your keyboard is German but the
  target Windows/macOS is set to US English, choose `us`.
- ASCII letters/digits/symbols are mapped to the target layout's real keys. Some
  characters require Shift or AltGr combinations on the target, and the app emits
  those modifiers for you.
- Non-ASCII characters (`ä`, `ö`, `ü`, `é`, `€`, etc.) are only typed when the
  selected layout has a mapping for them. If a character cannot be typed, the app
  warns you and skips that character. The `us` layout only supports ASCII.
- In shortcut combinations, letters are layout-aware: `CTRL c` presses the key
  that produces `c` on the selected layout. Digits and symbols in shortcuts use
  their physical US key position, so `CTRL 1` means Ctrl+1 on every layout.

### What is not supported

This is a small subset of DuckyScript designed for a 14 KB CH552, not the full
Hak5 DuckyScript language. It does **not** support mouse movement, media/consumer
keys, conditional logic, loops other than `REPEAT`, variables, or reading files
from an SD card. The script is compiled into firmware; the board cannot load new
scripts from a USB drive.

### Writing a good first payload

1. Open a plain text editor on the target and click inside it (so the payload has
   a safe place to type).
2. Use `DELAY` commands between steps that open windows or load programs. Slow
   machines may need `DELAY 1500` or more after opening an app.
3. Keep `Boot delay` at `500` ms on fast SSDs, or raise it to `1500`–`3000` ms if
   the target boots slowly or you are typing into BIOS/UEFI screens.
4. If characters are dropped or repeated on an old/slow target, raise `Key delay`
   to `10`–`20` and recompile.
5. The app checks script errors and estimates runtime; the compiler log reports
   firmware size. Very long strings/scripts can exceed the CH552's program flash
   and fail to compile with a size message; shorten the script or split it into
   multiple payloads.

---

## 8. Troubleshooting

Start by reading the log at the bottom of the app window. It contains the exact
compiler/flasher error.

### The app does not see the CH552 in BOOT mode

Check in this order:

1. **Is the board actually in BOOT mode?** Unplug it, hold BOOT (or the magnet /
   short the pads), plug it in, and keep holding for about a second. A normal
   keyboard firmware board will not show up as BOOT.
2. **Is the cable a data cable?** Charge-only cables power the board but carry no
   USB data. Try a cable known to work with a phone or printer, and plug directly
   into the computer (no hub/dock).
3. **Is the driver/access set up?** Windows: run **Settings → Install drivers**
   and select `4348`/`1A86` PID `55E0` in Zadig (libusb-win32). Linux: install the
   udev rule and run `lsusb | grep -i 55e0`. macOS: `brew install libusb`.
4. **Did the bootloader time out?** It only waits a few seconds. Compile first,
   then enter BOOT mode. With Auto-upload on, plug it in while holding BOOT/the
   magnet and remove your hand/magnet once it is plugged in.
5. **Try `Settings → Detect CH552 in BOOT`** while the board is plugged in. On
   Windows it also checks PnP device IDs, on Linux sysfs, and on macOS the USB
   registry, even if pyusb has a backend issue.
6. **Try another USB port or computer.** Some USB 3 ports/hubs are fussy; a
   direct USB 2 port or a different cable is a quick sanity check.

### The board disappears during flashing or says "Not in BOOT mode"

The bootloader timed out or the board restarted before the flasher started. Make
sure **Auto-upload on BOOT** is checked and the firmware is already compiled
(`Compiled, waiting for BOOT`). Then unplug and re-enter BOOT mode. If using
Upload manually, click **Upload** immediately after plugging the board in while it
is in BOOT mode. Do not click Compile after entering BOOT mode; compile first.

Also close other programs that might claim the USB device (Zadig, WCHISPStudio,
Arduino IDE, virtual machines with USB passthrough, browser WebUSB tabs).

### "Compile failed"

- Make sure the compiler finished installing: **Settings → Install compiler
  (arduino-cli + ch55xduino)**. It needs internet on the host.
- Check the log for the actual SDCC/arduino-cli error. A common first-run issue
  is a firewall/proxy blocking GitHub downloads; retry the install from Settings.
- If the error is about program storage space, the script is too large for the
  CH552; shorten it (see the compiler log for the sketch size).
- On Apple Silicon, install Rosetta 2 if the compiler binary is x86_64:
  `softwareupdate --install-rosetta --agree-to-license`.
- If you moved the app to a new folder and it cannot write there, use a writable
  folder or let it use the per-user data folder shown under **Settings → DATA**.

### "Flash failed" / upload error after BOOT was detected

- Retry: unplug the board, re-enter BOOT mode, and flash again. The compiled
  firmware is still cached. Failed flashes normally do not damage the bootloader.
- Keep the board in BOOT mode while flashing; do not release the magnet/button
  before plugging it in. Do not unplug the USB cable during the flash.
- Try a different USB port/cable. Close other USB tools.
- On Windows check the selected driver in Zadig; `libusb-win32` is the most
  compatible with both upload methods. On Linux verify the udev rule. On macOS
  verify `libusb` is installed.
- The app tries the arduino-cli upload tool first and then its built-in pyusb
  flasher. Both need a working libusb/driver setup.

### Nothing is typed on the target

- The board must be **restarted** after flashing to run the new firmware, and it
  runs the script once per power-up. Unplug and replug it.
- Click inside a text editor on the target first. The board types into whichever
  window has keyboard focus.
- Make sure the board is not still in BOOT mode. In BOOT mode it is not a
  keyboard. Entering BOOT mode always requires unplugging/replugging with
  BOOT/magnet; after a flash the board restarts into keyboard mode automatically.
- Increase **Boot delay** (for example to `2000`) and **Key delay** (to `10`) if
  the target is slow or misses characters, then recompile and reflash.
- The target computer must accept USB keyboards. Some locked-down systems disable
  USB HID devices; no firmware can bypass that. Test on a normal computer with a
  text editor first.

### The typed characters are wrong

The **Layout** dropdown did not match the target computer's keyboard layout, or
the target OS is set to a different layout. Match the target's actual layout (for
example `de` for German QWERTZ, `uk` for UK English, `az` for Belgian AZERTY).
Recompile and reflash after changing the layout. For US layout, non-ASCII
characters are skipped with a warning; use a layout that supports them or stick to
ASCII.

### The script typed only part of the text, or keys repeat/drop

Raise **Key delay** (try `10` or `20`) and add `DELAY` lines after commands that
open programs or windows. Slow virtual machines, remote desktops, and BIOS screens
need more time. Recompile and reflash after changing delays.

### macOS: app will not open, or compile fails on Apple Silicon

- Unsigned app: right-click `DuckyCH552.app` → **Open** → **Open**, or allow it in
  **System Settings → Privacy & Security**. If needed:
  `xattr -dr com.apple.quarantine /Applications/DuckyCH552.app`.
- Make sure you downloaded `DuckyCH552-macos-arm64.zip` for Apple Silicon (not the
  x64 zip). The app itself runs natively on Apple Silicon.
- Install Rosetta 2 for the x86_64 CH55xDuino/SDCC compiler:
  `softwareupdate --install-rosetta --agree-to-license`.
- Install libusb for USB access: `brew install libusb`.

### Linux: app does not start or has no USB permission

- `chmod +x DuckyCH552-linux` and run it from a terminal to see any missing
  library message.
- Install `libusb-1.0-0` and `python3-tk` (names vary by distribution).
- Install the udev rule (Settings → Install drivers or the manual commands in
  [Installing USB access](#4-installing-usb-access-drivers)), then unplug and
  replug the board. `lsusb` is your friend.

### Windows: I replaced the driver for the wrong device

Open **Device Manager**, find the device you accidentally changed (it may appear
under a "libusb-win32" or "WinUSB" category), right-click it → **Uninstall
device**, check **Delete the driver software for this device**, and replug it so
Windows can reinstall its normal driver. Then install the CH552 bootloader driver
again, carefully selecting only VID `4348` or `1A86` + PID `55E0`.

### "Where do I see the compiler log?"

It is the log panel at the bottom of the main window. Scroll to the last lines
after a failure; the message there is much more specific than the popup dialog.

---

## 9. FAQ

**Do I need to install the Arduino IDE?**
No. DuckyCH552 downloads and runs `arduino-cli` and the CH55xDuino board package
by itself in Settings.

**Do I need Python on the target computer?**
No. The target only needs to accept a USB keyboard. Python, pyusb, and libusb are
only for the host computer running DuckyCH552 and flashing the board.

**Does the target computer need drivers or software?**
No. After flashing, the CH552 enumerates as a standard USB HID keyboard. No
software is installed on the target.

**Can I run the payload without re-flashing every time?**
No. The script is compiled into the firmware; to change the text or keys, compile
and flash again. The board has no SD card or USB-storage script loading.

**Does the script run more than once?**
It runs once after each power-up (USB plug-in). `loop()` is empty, so it does not
loop forever. Unplug and replug to run it again.

**Will flashing erase the existing firmware?**
Yes. Flashing replaces the application firmware on the CH552. The app does not
back up whatever was on the board before. The separate factory USB bootloader
remains available for future flashes.

**Can I brick the CH552 by flashing over USB?**
Normally no: the factory bootloader is protected and you can always re-enter BOOT
mode and try again as long as the hardware is not damaged. If a flash fails,
re-enter BOOT mode and retry. Only your application firmware is replaced.

**What is the magnet for?**
Some CH552 USB boards use a hall-effect sensor instead of a physical BOOT button:
holding a magnet near the sensor while plugging in pulls the boot pin and forces
BOOT mode. If your board has a BOOT button, use the button; you do not need a
magnet.

**Can I use it in BIOS/UEFI or on a computer that is not booted?**
It appears as a normal USB keyboard, so it can type wherever a USB keyboard works,
including many BIOS/UEFI screens and installers. Timing varies a lot by machine;
increase **Boot delay** (for example to `2000`–`5000` ms) and recompile/reflash if
characters are lost before the screen is ready.

**Can I write anything I want?**
You can write any supported DuckyScript, but you are responsible for what it does.
Only test on your own machines or systems you are authorized to test. Avoid
destructive payloads, and do not leave a programmed board plugged in where someone
could be affected unexpectedly.

**Is there a license?**
This repository does not currently contain a license file. Do not assume you can
redistribute it commercially; contact the repository owner if you need terms.

---

## 10. Run from source

This section is for developers or users who want to modify the app. If you just
want to flash a script, use a release package and skip this section.

Requirements:

- Python **3.10 or newer** (3.12 is used by CI) with Tkinter
- `pyusb`
- Internet access on first run to download the compiler toolchain

```bash
python3 -m pip install pyusb
python3 ducky_ch552.py
```

On Linux you may also need your distribution's Tk package (`python3-tk` on
Debian/Ubuntu) and `libusb-1.0-0`. On macOS, `brew install libusb`.

How the source layout works:

- `ducky_ch552.py` is the launcher. It embeds the full application in compressed,
  base64-encoded pieces under `_payload/`.
- On first run it expands `_ducky_runtime.py` next to itself (or into the
  per-user data folder if the app folder is read-only) and runs it.
- The app's own source is `_ducky_runtime.py` in this repository. If you edit it,
  regenerate the `_payload/p*.b64` chunks so the launcher's payload matches the
  runtime; otherwise the launcher may keep extracting the old runtime.
- Always run `python3 -m py_compile ducky_ch552.py _ducky_runtime.py
  tools/compiler/*.py tools/flasher/ch55x_flash.py` after editing.

The first launch from source still offers to install the compiler to
`tools/compiler/` (arduino-cli and arduino-data, both git-ignored). If you move
the source tree, copy that folder along with it or reinstall from Settings.

---

## 11. Manual command line

Everything the GUI does can also be done with the helper scripts (from a source
checkout, after `tools/compiler` is installed or `setup_ch55xduino.py` has run).

Install the compiler:

```bash
python3 tools/compiler/setup_ch55xduino.py
```

Compile a sketch folder containing `.ino` file(s). The compiler needs a folder
with a `.ino` file inside it and prints the produced `.hex`/`.bin` paths:

```bash
python3 tools/compiler/compile_sketch.py /path/to/sketch --out /path/to/out
```

Flash a `.hex`/`.bin` with the chip in BOOT mode (uses arduino-cli's upload tool;
times out after 35 seconds if the board is not in BOOT):

```bash
python3 tools/compiler/flash_firmware.py /path/to/out/payload.ino.hex
```

Optional pyusb flasher (no arduino-cli upload step; needs libusb and pyusb):

```bash
python3 tools/flasher/ch55x_flash.py /path/to/payload.ino.hex
python3 tools/flasher/ch55x_flash.py --detect
```

The GUI's **Export** menu is the easiest way to get `.ino` and firmware files
without running these commands by hand.

---

## 12. Build and release

### Local builds

Build prerequisites: Python 3.12, Tkinter, `pyinstaller`, and `pyusb`. Install with:

```bash
python3 -m pip install pyinstaller pyusb
```

Linux/macOS:

```bash
./build_exe.sh
# PyInstaller output:
#   Linux:  dist/DuckyCH552
#   macOS:  dist/DuckyCH552.app and dist/DuckyCH552-macos.zip
```

Windows:

```bat
build_exe.bat
:: Output: dist\DuckyCH552.exe
```

The builds bundle the `tools/` helpers and the compressed `_payload/` app into a
single executable/app. On macOS the `.app` is unsigned; first launch needs
right-click → Open.

### Automatic GitHub release

`.github/workflows/build-release.yml` runs on every push to `main`, on tags
matching `v*`, and on manual `workflow_dispatch`. It builds:

- Windows: `windows-latest` → `DuckyCH552-windows.exe`
- Linux: `ubuntu-latest` → `DuckyCH552-linux`
- macOS Intel: `macos-15-intel` → `DuckyCH552-macos-x64.zip`
- macOS Apple Silicon: `macos-26` → `DuckyCH552-macos-arm64.zip`

The release is published as soon as the Windows and Linux jobs finish; each macOS
zip is attached by a follow-up job when its runner finishes, so a slow macOS queue
never blocks the release. Pushing a tag creates a release with that tag as its
name; a branch push creates a unique tag in the form
`v<version>-build.<run_number>` (for example `v1.10.0-build.68`). The workflow runs
with `contents: write` permission and uses the automatically provided
`GITHUB_TOKEN`, so tags it creates do not trigger another workflow run.

### Version numbering

The app version lives in `_ducky_runtime.py` (`APP_VERSION`) and must match
`ducky_ch552.py` (`APP_VERSION` and the `MARKER` it checks). When bumping the
version, update both files, regenerate `_payload/p*.b64` (and `_payload/README.txt`),
and update this README. Non-tag release tags automatically use the version from
`_ducky_runtime.py`.

---

## 13. Project layout

```text
DuckyCH552/
├── ducky_ch552.py              # small launcher; expands and runs the app
├── _ducky_runtime.py           # full desktop app (GUI, DuckyScript converter, flashing)
├── _payload/                   # zlib+base64 chunks of _ducky_runtime.py for the launcher
├── tools/
│   ├── compiler/
│   │   ├── setup_ch55xduino.py # downloads arduino-cli + CH55xDuino core
│   │   ├── compile_sketch.py   # compiles an .ino folder to .hex/.bin
│   │   ├── flash_firmware.py   # flashes a firmware file via arduino-cli upload
│   │   └── patches/sdcc.sh     # portable/ash-compatible SDCC wrapper patch
│   ├── flasher/
│   │   └── ch55x_flash.py      # optional pyusb USB ISP flasher / detector
│   └── drivers/
│       ├── install_udev.sh     # Linux udev rule installer
│       ├── 99-ch55x.rules      # Linux udev rule (VID 4348/1A86, PID 55e0)
│       └── README.txt          # short driver notes for all platforms
├── build_exe.sh                # PyInstaller build for Linux/macOS
├── build_exe.bat               # PyInstaller build for Windows
├── .github/workflows/
│   └── build-release.yml       # CI: builds + publishes releases
└── README.md
```

Generated/downloaded folders are ignored by git: `tools/compiler/arduino-cli/`,
`tools/compiler/arduino-data/`, `tools/compiler/last_build/`, `build/`, `dist/`,
`__pycache__/`, and local `*.spec` files.

---

## Quick reference card

| Task | Do this |
|---|---|
| Flash a new script | Paste script → **Compile** → wait for `Compiled, waiting for BOOT` → hold BOOT/magnet and plug in board → wait for `● FLASH OK` |
| Reflash after edits | Edit script → **Compile** → unplug board, hold BOOT/magnet, plug in → wait for `● FLASH OK` |
| Run payload again | Unplug board from target and plug it back in (runs once per power-up) |
| Change target layout | Set **Layout** → **Compile** → re-enter BOOT → flash |
| Make typing slower | Raise **Key delay** and/or **Boot delay** → **Compile** → re-enter BOOT → flash |
| Check USB driver | Put board in BOOT → **Settings → Detect CH552 in BOOT** → should show `● BOOT detected` |
| See logs | Check the log panel at the bottom of the app with the most recent error lines |
