#!/usr/bin/env python3
"""
Compile a CH552 sketch folder with arduino-cli + CH55xDuino core
installed by setup_ch55xduino.py.

Usage:
  python compile_sketch.py /path/to/sketch_dir
  python compile_sketch.py /path/to/sketch_dir --out /path/to/out
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI_DIR = HERE / "arduino-cli"
DATA_DIR = HERE / "arduino-data"

FQBN = "CH55xDuino:mcs51:ch552:clock=24internal,usb_settings=user148"


def _win_kwargs() -> dict:
    """Avoid hangs when parent is a windowed (no-console) PyInstaller EXE."""
    if platform.system() != "Windows":
        return {}
    kwargs: dict = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    kwargs["startupinfo"] = si
    return kwargs


def find_cli() -> Path:
    name = "arduino-cli.exe" if platform.system() == "Windows" else "arduino-cli"
    exe = CLI_DIR / name
    if not exe.is_file():
        import shutil

        p = shutil.which("arduino-cli")
        if p:
            return Path(p)
        raise SystemExit(
            f"arduino-cli not found at {exe}\n"
            "Run:  python tools/compiler/setup_ch55xduino.py"
        )
    return exe


def ensure_sdcc_patch() -> None:
    import shutil

    patch = HERE / "patches" / "sdcc.sh"
    if not patch.is_file():
        return
    tools_root = DATA_DIR / "packages" / "CH55xDuino" / "tools" / "MCS51Tools"
    if not tools_root.is_dir():
        return
    for target in tools_root.glob("*/wrapper/sdcc.sh"):
        try:
            if target.read_bytes() != patch.read_bytes():
                shutil.copyfile(patch, target)
                print(f"Applied sdcc.sh patch → {target}", flush=True)
            # Always make sure the upstream/patch file is executable; a 644
            # sdcc.sh makes the toolchain fail with "permission denied".
            mode = target.stat().st_mode
            if not mode & 0o111:
                target.chmod(mode | 0o755)
                print(f"Fixed sdcc.sh permissions → {target}", flush=True)
        except OSError as e:
            print(f"Could not patch {target}: {e}", file=sys.stderr, flush=True)



def attach_hid_keyboard_library(sketch: Path) -> None:
    import shutil
    base = DATA_DIR / "packages" / "CH55xDuino" / "hardware" / "mcs51"
    candidates = sorted(base.glob("*/libraries/Generic_Examples/examples/05.USB/HidKeyboard/src"))
    if not candidates:
        candidates = sorted(base.glob("**/HidKeyboard/src"))
    if not candidates:
        print("WARNING: HidKeyboard src not found", flush=True)
        return
    src = candidates[-1]
    dst = sketch / "src"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"Attached HID sources from {src}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("sketch", type=Path, help="Sketch folder containing .ino")
    ap.add_argument("--out", type=Path, default=None, help="Output directory for binaries")
    ap.add_argument("--fqbn", default=FQBN)
    args = ap.parse_args()

    sketch = args.sketch.resolve()
    if not sketch.is_dir():
        print(f"Not a directory: {sketch}", file=sys.stderr, flush=True)
        return 2
    if not list(sketch.glob("*.ino")):
        print(f"No .ino in {sketch}", file=sys.stderr, flush=True)
        return 2

    ensure_sdcc_patch()
    attach_hid_keyboard_library(sketch)

    exe = find_cli()
    env = os.environ.copy()
    if DATA_DIR.is_dir():
        env["ARDUINO_DIRECTORIES_DATA"] = str(DATA_DIR)
        env["ARDUINO_DIRECTORIES_DOWNLOADS"] = str(DATA_DIR / "staging")
        env["ARDUINO_DIRECTORIES_USER"] = str(DATA_DIR / "user")

    out = args.out.resolve() if args.out else sketch
    out.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(exe),
        "compile",
        "--fqbn",
        args.fqbn,
        "--export-binaries",
        "--output-dir",
        str(out),
        str(sketch),
    ]
    print(">", " ".join(cmd), flush=True)

    try:
        r = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            **_win_kwargs(),
        )
    except subprocess.TimeoutExpired:
        print("compile timed out after 300s", flush=True)
        return 1

    if r.stdout:
        print(r.stdout, end="" if r.stdout.endswith("\n") else "\n", flush=True)
    if r.stderr:
        print(r.stderr, end="" if r.stderr.endswith("\n") else "\n", flush=True)

    if r.returncode != 0:
        print(f"compile failed with exit {r.returncode}", flush=True)
        return r.returncode

    bins = list(out.rglob("*.bin")) + list(out.rglob("*.hex"))
    print("Artifacts:", flush=True)
    for b in bins:
        print(" ", b, flush=True)
    if not bins:
        print("WARNING: no .bin/.hex produced", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
