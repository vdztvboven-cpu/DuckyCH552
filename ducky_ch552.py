#!/usr/bin/env python3
"""DuckyCH552 v1.8.0 — expands payload then runs full app."""
from __future__ import annotations
import base64, runpy, sys, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent
FULL = ROOT / "_ducky_runtime.py"
MARKER = b'APP_VERSION = "1.8.0"'

def load_blob() -> bytes:
    parts = sorted((ROOT / "_payload").glob("p*.b64"))
    if parts:
        return zlib.decompress(base64.b64decode("".join(p.read_text(encoding="ascii") for p in parts)))
    one = ROOT / "ducky_ch552.py.zlib.b64"
    if one.is_file():
        return zlib.decompress(base64.b64decode(one.read_text(encoding="ascii")))
    sys.stderr.write("Missing _payload or ducky_ch552.py.zlib.b64\n")
    sys.exit(1)

def main() -> None:
    if not FULL.is_file() or MARKER not in FULL.read_bytes():
        raw = load_blob()
        if MARKER not in raw:
            sys.stderr.write("Bad payload (not v1.8.0)\n")
            sys.exit(1)
        FULL.write_bytes(raw)
    sys.argv[0] = str(FULL)
    runpy.run_path(str(FULL), run_name="__main__")

if __name__ == "__main__":
    main()
