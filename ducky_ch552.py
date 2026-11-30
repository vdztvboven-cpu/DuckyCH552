#!/usr/bin/env python3
"""Assemble split sources on first import, then run the real app."""
from __future__ import annotations
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
PARTS_DIR = HERE / "_parts"
REAL = HERE / "_ducky_ch552_full.py"

def assemble() -> Path:
    if REAL.is_file() and REAL.stat().st_size > 10000:
        return REAL
    parts = sorted(PARTS_DIR.glob("p*.txt"), key=lambda p: int(p.stem[1:]))
    if not parts:
        raise SystemExit("Missing _parts/p*.txt — reinstall from release zip")
    text = "".join(p.read_text(encoding="utf-8") for p in parts)
    REAL.write_text(text, encoding="utf-8")
    return REAL

if __name__ == "__main__":
    path = assemble()
    sys.argv[0] = str(path)
    runpy.run_path(str(path), run_name="__main__")
