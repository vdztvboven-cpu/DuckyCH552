#!/usr/bin/env python3
"""DuckyCH552 v1.10.0 - expands payload then runs full app (works frozen + source)."""
from __future__ import annotations

import base64
import os
import runpy
import sys
import zlib
from pathlib import Path

APP_VERSION = "1.10.0"
MARKER = f'APP_VERSION = "{APP_VERSION}"'.encode("ascii")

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


def _user_data_dir() -> Path:
    """Writable per-user data directory (macOS .app bundles are read-only)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "DuckyCH552"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "DuckyCH552"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "DuckyCH552"


def _dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_test_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _runtime_dir() -> Path:
    """Prefer the app folder when writable, else the user data folder."""
    if getattr(sys, "frozen", False):
        preferred = Path(sys.executable).resolve().parent
    else:
        preferred = Path(__file__).resolve().parent
    if _dir_writable(preferred):
        return preferred
    fallback = _user_data_dir()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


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
        runtime_dir = _runtime_dir()
        full = runtime_dir / "_ducky_runtime.py"

        need_extract = True
        if full.is_file():
            try:
                if MARKER in full.read_bytes():
                    need_extract = False
            except Exception:
                need_extract = True

        if need_extract:
            raw = load_blob()
            if MARKER not in raw:
                _err("Bad payload (version marker not found)")
                sys.exit(1)
            tmp = full.with_name(f"._ducky_runtime.{os.getpid()}.tmp")
            try:
                tmp.write_bytes(raw)
                os.replace(tmp, full)
            finally:
                try:
                    if tmp.exists():
                        tmp.unlink()
                except OSError:
                    pass

        sys.argv[0] = str(full)
        runpy.run_path(str(full), run_name="__main__")
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        _err(f"Launch error:\n{e}\n\n{tb}")
        sys.exit(1)


if __name__ == "__main__":
    main()
