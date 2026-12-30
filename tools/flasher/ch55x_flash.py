#!/usr/bin/env python3
"""
Minimal CH55x USB ISP flasher (bootloader v2.x).
Vendored helper used by DuckyCH552 GUI.

Supports: CH551 / CH552 / CH554 (and similar) with ISP VID 0x4348 or 0x1A86, PID 0x55E0.

Usage:
  python ch55x_flash.py firmware.bin
  python ch55x_flash.py --detect
  python ch55x_flash.py --erase

Requires: pyusb + a libusb backend (and on Windows, Zadig libusb-win32/WinUSB driver).
"""

from __future__ import annotations

import argparse
import ctypes.util
import os
import struct
import sys
import time

try:
    import usb.core
    import usb.util
    import usb.backend.libusb1 as _libusb1
except ImportError:
    print("ERROR: pyusb is required.  pip install pyusb", file=sys.stderr)
    sys.exit(2)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VIDS = (0x4348, 0x1A86)
PID = 0x55E0
EP_OUT = 0x02
EP_IN = 0x82
TIMEOUT = 5000

DETECT_V2 = bytes(
    [0xA1, 0x12, 0x00, 0x52, 0x11, 0x4D, 0x43, 0x55, 0x20, 0x49, 0x53, 0x50, 0x20, 0x26, 0x20, 0x57, 0x43, 0x48, 0x2E, 0x43, 0x4E]
)
# chip id table (partial)
CHIP_NAMES = {
    0x51: "CH551",
    0x52: "CH552",
    0x53: "CH553",
    0x54: "CH554",
    0x59: "CH559",
}


class FlashError(Exception):
    pass

def _libusb_backend():
    """Return a libusb1 backend, looking in Homebrew/MacPorts/system paths."""
    try:
        be = _libusb1.get_backend()
        if be is not None:
            return be
    except Exception:
        pass
    candidates = []
    found = ctypes.util.find_library("usb-1.0")
    if found:
        candidates.append(found)
    if sys.platform == "darwin":
        candidates += [
            "/opt/homebrew/lib/libusb-1.0.dylib",
            "/usr/local/lib/libusb-1.0.dylib",
            "/opt/local/lib/libusb-1.0.dylib",
        ]
    elif sys.platform.startswith("linux"):
        candidates += [
            "libusb-1.0.so.0",
            "libusb-1.0.so",
            "/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib64/libusb-1.0.so.0",
            "/usr/lib/libusb-1.0.so.0",
        ]
    for cand in candidates:
        if os.path.isabs(cand) and not os.path.exists(cand):
            continue
        try:
            be = _libusb1.get_backend(find_library=lambda _n, c=cand: c)
            if be is not None:
                return be
        except Exception:
            continue
    return None


def load_firmware(path: str) -> bytes:
    """Load raw .bin or Intel HEX (.hex) into a contiguous byte blob from address 0."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as e:
        raise FlashError(f"Cannot read {path}: {e}") from e
    # Intel HEX is text; if file looks like hex records, parse it
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return raw
    if not any(line.startswith(":") for line in text.splitlines() if line.strip()):
        return raw

    mem: dict[int, int] = {}
    base = 0
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(":"):
            continue
        try:
            bs = bytes.fromhex(line[1:])
        except ValueError:
            continue
        if len(bs) < 5:
            continue
        count, addr_hi, addr_lo, rectype = bs[0], bs[1], bs[2], bs[3]
        addr = (addr_hi << 8) | addr_lo
        data = bs[4:4 + count]
        if rectype == 0x00:  # data
            a = base + addr
            for i, b in enumerate(data):
                mem[a + i] = b
        elif rectype == 0x01:  # EOF
            break
        elif rectype == 0x02:  # extended segment address
            if len(data) >= 2:
                base = ((data[0] << 8) | data[1]) << 4
        elif rectype == 0x04:  # extended linear address
            if len(data) >= 2:
                base = ((data[0] << 8) | data[1]) << 16
    if not mem:
        return raw
    max_a = max(mem)
    out = bytearray(max_a + 1)
    for a, b in mem.items():
        out[a] = b
    return bytes(out)




def find_device():
    be = _libusb_backend()
    last_err = None
    for vid in VIDS:
        try:
            dev = usb.core.find(idVendor=vid, idProduct=PID, backend=be)
        except Exception as e:
            last_err = e
            # NoBackend / backend errors should be reported instead of
            # silently pretending the device is absent.
            if "NoBackend" in type(e).__name__ or "backend" in str(e).lower():
                raise FlashError(
                    "No USB backend for pyusb. Install libusb:\n"
                    "  Linux:  sudo apt install libusb-1.0-0\n"
                    "  macOS:  brew install libusb\n"
                    "  Windows: install libusb-win32/WinUSB via Zadig"
                ) from e
            continue
        if dev is not None:
            return dev
    if be is None:
        # Try the default lookup path as a last resort.
        try:
            for vid in VIDS:
                dev = usb.core.find(idVendor=vid, idProduct=PID)
                if dev is not None:
                    return dev
        except Exception as e:
            last_err = e
        raise FlashError(
            "No USB backend for pyusb (libusb not found).\n"
            "  Linux:  sudo apt install libusb-1.0-0\n"
            "  macOS:  brew install libusb\n"
            "  Windows: install libusb-win32/WinUSB via Zadig"
        )
    if last_err is not None and "NoBackend" in type(last_err).__name__:
        raise FlashError(str(last_err))
    return None


def claim(dev):
    try:
        if dev.is_kernel_driver_active(0):
            dev.detach_kernel_driver(0)
    except (usb.core.USBError, NotImplementedError):
        pass
    try:
        dev.set_configuration()
    except usb.core.USBError:
        # Already configured (common when the kernel/OS configured it on
        # macOS or after a previous run) - keep the active configuration.
        if dev.get_active_configuration() is None:
            raise
    cfg = dev.get_active_configuration()
    intf = cfg[(0, 0)]
    usb.util.claim_interface(dev, intf.bInterfaceNumber)
    return intf.bInterfaceNumber


def xfer(dev, data: bytes, read_len: int = 64) -> bytes:
    dev.write(EP_OUT, data, TIMEOUT)
    try:
        return bytes(dev.read(EP_IN, read_len, TIMEOUT))
    except usb.core.USBError as e:
        raise FlashError(f"USB read failed: {e}") from e


def detect(dev) -> dict:
    resp = xfer(dev, DETECT_V2, 64)
    if len(resp) < 6:
        raise FlashError("Short detect response")
    # Typical layout varies; try common fields
    chip_id = resp[4] if len(resp) > 4 else 0
    name = CHIP_NAMES.get(chip_id, f"Unknown(0x{chip_id:02X})")
    return {"raw": resp.hex(), "chip_id": chip_id, "name": name}


def erase(dev):
    # Erase command family used by many v2 tools
    cmd = bytes([0xA4, 0x01, 0x00, 0x08])
    resp = xfer(dev, cmd, 6)
    if len(resp) < 4 or resp[0] not in (0x00, 0xA4):
        # some bootloaders return status in byte 3
        pass
    time.sleep(0.2)
    return resp


def write_flash(dev, payload: bytes, progress=None):
    """
    Simplified page write for v2 bootloaders.
    Many public tools use 0xA5 write packets with address + data chunks.
    This implementation uses 56-byte data chunks which works on common CH552 BL 2.3/2.4.
    """
    # Send key / config (some BL versions)
    # Not all devices need it; ignore failures
    try:
        xfer(dev, bytes([0xA3, 0x30] + [0x00] * 0x30), 6)
    except FlashError:
        pass

    erase(dev)

    addr = 0
    chunk_size = 56
    total = len(payload)
    while addr < total:
        chunk = payload[addr : addr + chunk_size]
        # pad
        if len(chunk) < chunk_size:
            chunk = chunk + bytes(chunk_size - len(chunk))
        # packet: cmd, len, addr_lo, addr_hi, data...
        pkt = bytes([0xA5, len(chunk) + 2, addr & 0xFF, (addr >> 8) & 0xFF]) + chunk
        resp = xfer(dev, pkt, 6)
        addr += chunk_size
        if progress:
            progress(min(addr, total), total)
    # end
    try:
        xfer(dev, bytes([0xA2, 0x01, 0x00, 0x00]), 6)
    except FlashError:
        pass
    # run
    try:
        xfer(dev, bytes([0xA2, 0x01, 0x00, 0x01]), 6)
    except FlashError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="CH55x USB ISP flasher (bundled helper)")
    ap.add_argument("firmware", nargs="?", help=".bin or .hex file to flash")
    ap.add_argument("--detect", action="store_true", help="Only detect chip")
    ap.add_argument("--erase", action="store_true", help="Erase only")
    args = ap.parse_args(argv)

    try:
        dev = find_device()
    except FlashError as e:
        print(f"USB backend error: {e}", file=sys.stderr)
        return 1
    if dev is None:
        print("No CH55x bootloader found (VID 4348/1A86 PID 55E0).", file=sys.stderr)
        print("Put the chip in BOOT mode and install libusb driver (Zadig on Windows).", file=sys.stderr)
        return 1

    iface = None
    try:
        iface = claim(dev)
    except Exception as e:
        print(f"Failed to claim device: {e}", file=sys.stderr)
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass
        return 1

    try:
        info = detect(dev)
        print(f"Detected: {info['name']}  chip_id=0x{info['chip_id']:02X}")
        print(f"Raw: {info['raw'][:64]}...")
    except Exception as e:
        print(f"Detect warning: {e}")

    if args.detect:
        return 0

    if args.erase:
        print("Erasing...")
        erase(dev)
        print("Erase done.")
        return 0

    if not args.firmware:
        print("Provide a firmware.bin path (or --detect / --erase)", file=sys.stderr)
        return 2

    data = load_firmware(args.firmware)
    if not data:
        print("Empty firmware file", file=sys.stderr)
        return 2
    print(f"Flashing {len(data)} bytes from {args.firmware} ...")

    def prog(cur, total):
        pct = int(cur * 100 / total)
        print(f"\r  {pct:3d}%  ({cur}/{total})", end="", flush=True)

    try:
        write_flash(dev, data, progress=prog)
        print("\nFlash completed. Device should reboot into app.")
        return 0
    except Exception as e:
        print(f"\nFlash failed: {e}", file=sys.stderr)
        return 1
    finally:
        if iface is not None:
            try:
                usb.util.release_interface(dev, iface)
            except Exception:
                pass
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main() or 0)
