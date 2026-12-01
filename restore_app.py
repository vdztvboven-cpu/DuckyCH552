#!/usr/bin/env python3
"""Rebuild ducky_ch552.py from _payload/*.b64 (zlib+base64)."""
from __future__ import annotations
import base64, sys, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
parts = sorted((ROOT / "_payload").glob("p*.b64"))
if not parts:
    sys.exit("No _payload/p*.b64 found")
data = "".join(p.read_text(encoding="ascii") for p in parts)
raw = zlib.decompress(base64.b64decode(data))
out = ROOT / "ducky_ch552.py"
out.write_bytes(raw)
print(f"Restored {out} ({len(raw)} bytes)")
