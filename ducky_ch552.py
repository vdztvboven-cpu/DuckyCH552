#!/usr/bin/env python3
"""DuckyCH552 v1.9.6 - expands payload then runs full app (works frozen + source)."""
from __future__ import annotations

import base64
import runpy
import sys
import zlib
from pathlib import Path

# Pre-import tkinter submodules used dynamically by _ducky_runtime.py so PyInstaller
# bundles them in frozen builds (e.g., avoids ImportError: cannot import name 'font').
if getattr(sys, "frozen", False):
    try:
        import tkinter as _tk  # noqa: F401
        from tkinter import filedialog, font, messagebox, scrolledtext, ttk  # noqa: F401
    except Exception:
        pass


def _err(msg: str) -> None:
    """Show error even when stderr is None or when running as --windowed EXE."""
    try:
        if sys.stderr is not None:
            sys.stderr.write(msg + "\n")
            sys.stderr.flush()
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("DuckyCH552", msg)
        root.destroy()
    except Exception:
        pass


def _resource_root() -> Path:
    """Return the folder that contains _payload (works for source and PyInstaller)."""
    if getattr(sys, "frozen", False):
        # PyInstaller one-file: data is extracted to _MEIPASS
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def load_blob() -> bytes:
    root = _resource_root()
    parts = sorted((root / "_payload").glob("p*.b64"))
    if parts:
        data = "".join(p.read_text(encoding="ascii") for p in parts)
        return zlib.decompress(base64.b64decode(data))

    # Fallback single file
    one = root / "ducky_ch552.py.zlib.b64"
    if one.is_file():
        return zlib.decompress(base64.b64decode(one.read_text(encoding="ascii")))

    _err(f"Missing _payload folder.\nLooked in:\n{root}")
    sys.exit(1)


def main() -> None:
    try:
        # Runtime file is always written next to the EXE / script (writable)
        if getattr(sys, "frozen", False):
            runtime_dir = Path(sys.executable).resolve().parent
        else:
            runtime_dir = Path(__file__).resolve().parent

        full = runtime_dir / "_ducky_runtime.py"
        marker = b'APP_VERSION = "1.9.6"'

        need_extract = True
        if full.is_file():
            try:
                if marker in full.read_bytes():
                    need_extract = False
            except Exception:
                need_extract = True

        if need_extract:
            raw = load_blob()
            if marker not in raw:
                _err("Bad payload (version marker not found)")
                sys.exit(1)
            full.write_bytes(raw)

        sys.argv[0] = str(full)
        runpy.run_path(str(full), run_name="__main__")
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        _err(f"Launch error:\n{e}\n\n{tb}")
        sys.exit(1)


if __name__ == "__main__":
    main()
