#!/usr/bin/env python3
"""DuckyCH552 launcher — rebuilds the full app from _payload parts, then runs it."""
from __future__ import annotations

import base64
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARTS = HERE / "_payload"
APP = PARTS / "app_runtime.py"


def ensure_app() -> Path:
    parts = sorted(PARTS.glob("p*.b64"))
    if not parts:
        sys.exit("Missing _payload/*.b64 — re-clone the repo from GitHub.")
    data = b"".join(base64.b64decode(p.read_text(encoding="ascii")) for p in parts)
    PARTS.mkdir(parents=True, exist_ok=True)
    if not APP.is_file() or APP.read_bytes() != data:
        APP.write_bytes(data)
    return APP


if __name__ == "__main__":
    target = ensure_app()
    sys.argv[0] = str(target)
    runpy.run_path(str(target), run_name="__main__")
