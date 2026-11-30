#!/usr/bin/env python3
"""DuckyCH552 core: paths, converter, layouts, validation, update check."""

from __future__ import annotations

import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import webbrowser
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from urllib.request import Request, urlopen, urlretrieve  # noqa: F401

APP_VERSION = "1.1.0"
GITHUB_REPO = "vdztvboven-cpu/DuckyCH552"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ZADIG_URL = "https://zadig.akeo.ie/"

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
    BUNDLE = Path(getattr(sys, "_MEIPASS", ROOT))
else:
    ROOT = Path(__file__).resolve().parent
    BUNDLE = ROOT

BUNDLE_TOOLS = BUNDLE / "tools" if (BUNDLE / "tools").is_dir() else ROOT / "tools"
TOOLS = ROOT / "tools"
TOOLS.mkdir(parents=True, exist_ok=True)


def _ensure_tool_tree() -> None:
    if BUNDLE_TOOLS.resolve() == TOOLS.resolve():
        return
    for rel in (
        "flasher/ch55x_flash.py",
        "compiler/setup_ch55xduino.py",
        "compiler/compile_sketch.py",
        "compiler/flash_firmware.py",
        "compiler/patches/sdcc.sh",
        "drivers/README.txt",
        "drivers/install_udev.sh",
    ):
        src = BUNDLE_TOOLS / rel
        dst = TOOLS / rel
        if not src.is_file():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(src, dst)
        except OSError:
            pass


_ensure_tool_tree()

FLASHER = TOOLS / "flasher" / "ch55x_flash.py"
COMPILER_DIR = TOOLS / "compiler"
SETUP_COMPILER = COMPILER_DIR / "setup_ch55xduino.py"
COMPILE_SCRIPT = COMPILER_DIR / "compile_sketch.py"
FLASH_SCRIPT = COMPILER_DIR / "flash_firmware.py"
CONFIG_PATH = ROOT / "ducky_ch552_config.json"


def load_config() -> dict:
    if CONFIG_PATH.is_file():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


def attach_hid_keyboard_library(sketch: Path) -> bool:
    base = COMPILER_DIR / "arduino-data" / "packages" / "CH55xDuino" / "hardware" / "mcs51"
    candidates = sorted(base.glob("*/libraries/Generic_Examples/examples/05.USB/HidKeyboard/src"))
    if not candidates:
        candidates = sorted(base.glob("**/HidKeyboard/src"))
    if not candidates:
        return False
    src = candidates[-1]
    dst = sketch / "src"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return True


def toolchain_ready() -> bool:
    data = COMPILER_DIR / "arduino-data" / "packages" / "CH55xDuino"
    cli = COMPILER_DIR / "arduino-cli" / (
        "arduino-cli.exe" if sys.platform == "win32" else "arduino-cli"
    )
    return data.is_dir() and cli.is_file()


def run_python_script(script: Path, args: list | None = None, timeout: int = 600):
    args = args or []
    if not script.is_file():
        return 1, f"Missing script: {script}"
    if getattr(sys, "frozen", False):
        buf = io.StringIO()
        old_argv = sys.argv
        rc = 0
        try:
            sys.argv = [str(script), *args]
            sys.path.insert(0, str(script.parent))
            code = compile(script.read_text(encoding="utf-8"), str(script), "exec")
            glb = {"__name__": "__main__", "__file__": str(script), "__builtins__": __builtins__}
            with redirect_stdout(buf), redirect_stderr(buf):
                try:
                    exec(code, glb)
                except SystemExit as e:
                    code_ex = e.code
                    if code_ex is None:
                        rc = 0
                    elif isinstance(code_ex, int):
                        rc = code_ex
                    else:
                        rc = 1
                        buf.write(str(code_ex) + "\n")
        except Exception as e:
            rc = 1
            buf.write(f"Failed to run helper in-process: {type(e).__name__}: {e}\n")
        finally:
            sys.argv = old_argv
        return rc, buf.getvalue()
    try:
        p = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


def bootloader_present():
    try:
        import usb.core
    except Exception:
        return False, "pyusb not available"
    try:
        for vid in (0x4348, 0x1A86):
            dev = usb.core.find(idVendor=vid, idProduct=0x55E0)
            if dev is not None:
                return True, f"BOOT ready (VID {vid:04X}:55E0)"
        return False, "Not in bootloader"
    except Exception as e:
        return False, f"USB: {e}"


def _version_tuple(s: str):
    parts = []
    for p in re.split(r"[^\d]+", s.strip()):
        if p.isdigit():
            parts.append(int(p))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def check_for_update():
    try:
        req = Request(GITHUB_API, headers={"User-Agent": f"DuckyCH552/{APP_VERSION}"})
        with urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        tag = (data.get("tag_name") or "").lstrip("v")
        url = data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"
        if not tag:
            return False, "No release tag found", url
        if tag.startswith("build-"):
            return False, f"Latest is build tag {tag}", url
        if _version_tuple(tag) > _version_tuple(APP_VERSION):
            return True, f"Update available: v{tag} (you have v{APP_VERSION})", url
        return False, f"Up to date (v{APP_VERSION})", url
    except Exception as e:
        return False, f"Update check failed: {e}", f"https://github.com/{GITHUB_REPO}/releases"
