#!/usr/bin/env python3
"""
DuckyCH552 launcher — restores full app from _payload/ then runs it.
Repo ships compressed payload to stay within GitHub API limits for tooling.
"""
from __future__ import annotations

import base64
import runpy
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FULL = ROOT / ".ducky_ch552_full.py"
MARKER = b'APP_VERSION = "1.7.0"'


def _restore() -> Path:
    parts_dir = ROOT / "_payload"
    parts = sorted(parts_dir.glob("p*.b64"))
    if not parts:
        sys.stderr.write("Missing _payload/p*.b64 — re-clone the repo.\n")
        sys.exit(1)
    blob = "".join(p.read_text(encoding="ascii") for p in parts)
    raw = zlib.decompress(base64.b64decode(blob))
    if MARKER not in raw:
        sys.stderr.write("Payload corrupt — APP_VERSION marker missing.\n")
        sys.exit(1)
    FULL.write_bytes(raw)
    return FULL


def main() -> None:
    # Prefer already-restored full source if present and valid
    if FULL.is_file():
        try:
            data = FULL.read_bytes()
            if MARKER in data and b"def show_templates_menu" in data:
                target = FULL
            else:
                target = _restore()
        except OSError:
            target = _restore()
    else:
        target = _restore()
    sys.argv[0] = str(target)
    runpy.run_path(str(target), run_name="__main__")


if __name__ == "__main__":
    main()
