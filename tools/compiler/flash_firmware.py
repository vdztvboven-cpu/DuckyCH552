#!/usr/bin/env python3
"""
Flash a .hex/.bin to CH552 using arduino-cli + ch55xduino upload tool
(no pyusb required).

Usage:
  python flash_firmware.py path/to/payload.ino.hex
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI_DIR = HERE / "arduino-cli"
DATA_DIR = HERE / "arduino-data"
FQBN = "CH55xDuino:mcs51:ch552:clock=24internal,usb_settings=user148"


def find_cli() -> Path:
    name = "arduino-cli.exe" if platform.system() == "Windows" else "arduino-cli"
    exe = CLI_DIR / name
    if exe.is_file():
        return exe
    import shutil

    found = shutil.which("arduino-cli")
    if found:
        return Path(found)
    raise SystemExit(f"arduino-cli not found at {exe}\nRun: python setup_ch55xduino.py")


def win_kwargs() -> dict:
    if platform.system() != "Windows":
        return {}
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    kwargs["startupinfo"] = si
    return kwargs


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: flash_firmware.py firmware.hex", file=sys.stderr)
        return 2
    fw = Path(sys.argv[1]).resolve()
    if not fw.is_file():
        print(f"Not found: {fw}", file=sys.stderr)
        return 2

    exe = find_cli()
    env = os.environ.copy()
    if DATA_DIR.is_dir():
        env["ARDUINO_DIRECTORIES_DATA"] = str(DATA_DIR)
        env["ARDUINO_DIRECTORIES_DOWNLOADS"] = str(DATA_DIR / "staging")
        env["ARDUINO_DIRECTORIES_USER"] = str(DATA_DIR / "user")

    # Prefer --input-file for hex/bin produced by compile --export-binaries
    cmd = [
        str(exe),
        "upload",
        "--fqbn", FQBN,
        "--input-file", str(fw),
    ]
    print(">", " ".join(cmd), flush=True)
    print("Put CH552 in BOOT mode if not already.", flush=True)

    try:
        # arduino-cli retries forever when no bootloader is attached, so cap
        # the upload attempt instead of hanging the GUI.
        r = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=35,
            **win_kwargs(),
        )
    except subprocess.TimeoutExpired as e:
        for stream in (e.stdout, e.stderr):
            if stream:
                txt = stream.decode("utf-8", errors="replace") if isinstance(stream, bytes) else stream
                print(txt, end="" if txt.endswith("\n") else "\n", flush=True)
        print("upload timed out after 35s (is the CH552 in BOOT mode?)", file=sys.stderr, flush=True)
        return 1
    if r.stdout:
        print(r.stdout, end="" if r.stdout.endswith("\n") else "\n", flush=True)
    if r.stderr:
        print(r.stderr, end="" if r.stderr.endswith("\n") else "\n", flush=True)
    if r.returncode != 0:
        print(f"upload exit {r.returncode}", flush=True)
        # Fallback message for pyusb path users
        print(
            "Tip: chip in BOOT mode. Linux/macOS: install libusb. Windows: Zadig libusb on PID 55E0.",
            flush=True,
        )
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
