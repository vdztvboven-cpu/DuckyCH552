#!/usr/bin/env python3
"""Assemble full app source from _payload parts (for PyInstaller)."""
from pathlib import Path
import base64

HERE = Path(__file__).resolve().parent
parts = sorted((HERE / "_payload").glob("p*.b64"))
data = b"".join(base64.b64decode(p.read_text(encoding="ascii")) for p in parts)
out = HERE / "ducky_ch552_full.py"
out.write_bytes(data)
print("wrote", out, len(data), "bytes")
