#!/usr/bin/env python3
"""Restore full app from _payload and run it."""
from __future__ import annotations
import base64, runpy, sys, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent
FULL = ROOT / "ducky_ch552.py"
MARKER = b'APP_VERSION = "1.8.0"'

def restore() -> None:
    parts = sorted((ROOT / "_payload").glob("p*.b64"))
    if not parts:
        sys.stderr.write("Missing _payload/p*.b64\n")
        sys.exit(1)
    raw = zlib.decompress(base64.b64decode("".join(p.read_text(encoding="ascii") for p in parts)))
    if MARKER not in raw:
        sys.stderr.write("Payload corrupt — expected v1.8.0\n")
        sys.exit(1)
    FULL.write_bytes(raw)
    print(f"Restored {FULL} ({len(raw)} bytes)")

if __name__ == "__main__":
    if not FULL.is_file() or MARKER not in FULL.read_bytes():
        restore()
    sys.argv[0] = str(FULL)
    runpy.run_path(str(FULL), run_name="__main__")
