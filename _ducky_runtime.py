#!/usr/bin/env python3
"""
DuckyCH552 – paste DuckyScript → Upload to CH552
Layouts, script check, bootloader status, progress, theme, toolchain install.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen, urlretrieve  # noqa: F401

import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, scrolledtext, ttk

APP_VERSION = "1.10.0"
GITHUB_REPO = "vdztvboven-cpu/DuckyCH552"
ZADIG_URL = "https://zadig.akeo.ie/"

# ---------------------------------------------------------------------------
# Paths (portable next to the app when writable, user data dir otherwise)
# ---------------------------------------------------------------------------

def _user_data_dir() -> Path:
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


if getattr(sys, "frozen", False):
    _EXE_DIR = Path(sys.executable).resolve().parent
    BUNDLE = Path(getattr(sys, "_MEIPASS", _EXE_DIR))
    ROOT = _EXE_DIR if _dir_writable(_EXE_DIR) else _user_data_dir()
else:
    ROOT = Path(__file__).resolve().parent
    BUNDLE = ROOT

BUNDLE_TOOLS = BUNDLE / "tools" if (BUNDLE / "tools").is_dir() else ROOT / "tools"
TOOLS = ROOT / "tools"
TOOLS.mkdir(parents=True, exist_ok=True)

# Never copy the downloaded toolchain / build results from the bundle.
_SKIP_TOOL_DIRS = {"arduino-cli", "arduino-data", "last_build", "__pycache__"}


def _ensure_tool_tree() -> None:
    if BUNDLE_TOOLS.resolve() == TOOLS.resolve():
        return
    for src in BUNDLE_TOOLS.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(BUNDLE_TOOLS)
        if any(part in _SKIP_TOOL_DIRS for part in rel.parts):
            continue
        dst = TOOLS / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            if dst.is_file() and dst.read_bytes() == src.read_bytes():
                continue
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


def _find_libusb() -> str | None:
    """Locate libusb-1.0 on Linux/macOS (Homebrew/MacPorts paths included)."""
    import ctypes.util

    found = ctypes.util.find_library("usb-1.0")
    if found:
        return found
    candidates = []
    if sys.platform == "darwin":
        candidates = [
            "/opt/homebrew/lib/libusb-1.0.dylib",
            "/usr/local/lib/libusb-1.0.dylib",
            "/opt/local/lib/libusb-1.0.dylib",
            "/Library/Developer/CommandLineTools/usr/lib/libusb-1.0.dylib",
        ]
    elif sys.platform.startswith("linux"):
        candidates = [
            "libusb-1.0.so.0",
            "libusb-1.0.so",
            "/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib64/libusb-1.0.so.0",
            "/usr/lib/libusb-1.0.so.0",
        ]
    for cand in candidates:
        if os.path.isabs(cand) and not os.path.exists(cand):
            continue
        return cand
    return None


def _libusb_backend():
    try:
        import usb.backend.libusb1 as libusb1  # type: ignore
    except Exception:
        return None
    try:
        be = libusb1.get_backend()
        if be is not None:
            return be
    except Exception:
        pass
    lib = _find_libusb()
    if lib:
        try:
            return libusb1.get_backend(find_library=lambda _name: lib)
        except Exception:
            return None
    return None


def _subprocess_kwargs() -> dict:
    """Hide console windows for child processes on Windows."""
    if sys.platform != "win32":
        return {}
    kwargs: dict = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
    except Exception:
        pass
    return kwargs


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

PAYLOAD_LIB = ROOT / "payload_library.json"


def load_payload_library() -> list[dict]:
    if PAYLOAD_LIB.is_file():
        try:
            data = json.loads(PAYLOAD_LIB.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def save_payload_library(items: list[dict]) -> None:
    try:
        PAYLOAD_LIB.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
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


def run_python_script(script: Path, args: list[str] | None = None, timeout: int = 600) -> tuple[int, str]:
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
        p = subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            **_subprocess_kwargs(),
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 1, f"Helper timed out after {timeout}s: {script.name}"
    except Exception as e:
        return 1, str(e)


def _bootloader_pyusb() -> tuple[bool, str]:
    """Try pyusb. Returns (found, message)."""
    try:
        import usb.core  # type: ignore
    except Exception:
        return False, "pyusb not installed (pip install pyusb)"
    # Prefer libusb1 backend when available (Windows needs Zadig + libusb)
    try:
        be = _libusb_backend()
        if be is not None:
            for vid in (0x4348, 0x1A86):
                dev = usb.core.find(idVendor=vid, idProduct=0x55E0, backend=be)
                if dev is not None:
                    return True, f"BOOT ready (VID {vid:04X}:55E0)"
            return False, "Not in bootloader"
    except Exception:
        pass
    try:
        for vid in (0x4348, 0x1A86):
            dev = usb.core.find(idVendor=vid, idProduct=0x55E0)
            if dev is not None:
                return True, f"BOOT ready (VID {vid:04X}:55E0)"
        return False, "Not in bootloader"
    except Exception as e:
        name = type(e).__name__
        if "NoBackend" in name or "backend" in str(e).lower():
            return False, "No USB backend (install libusb / Zadig)"
        return False, f"USB: {e}"


def _bootloader_windows_pnp() -> tuple[bool, str]:
    """
    Windows fallback without pyusb: look for VID_4348/VID_1A86 + PID_55E0
    in present PnP devices (works even when the wrong driver is bound).
    """
    if sys.platform != "win32":
        return False, "n/a"
    ps = (
        "Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
        "Where-Object { $_.InstanceId -match 'VID_4348|VID_1A86' } | "
        "ForEach-Object { $_.InstanceId }"
    )
    try:
        p = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                ps,
            ],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        text = (p.stdout or "") + "\n" + (p.stderr or "")
        up = text.upper()
        # Prefer explicit boot PID 55E0
        if "PID_55E0" in up or "PID_55E0" in up.replace(" ", ""):
            vid = "4348" if "VID_4348" in up else "1A86"
            return True, f"BOOT ready (PnP VID_{vid}:55E0)"
        # Some boards only show VID without PID in InstanceId formatting
        if "VID_4348" in up or "VID_1A86" in up:
            # Heuristic: if present and user put device in boot, treat as candidate
            if "55E0" in up:
                return True, "BOOT ready (PnP 55E0)"
        return False, "Not in bootloader"
    except Exception as e:
        return False, f"PnP: {e}"


def _bootloader_linux_sysfs() -> tuple[bool, str]:
    if not sys.platform.startswith("linux"):
        return False, "n/a"
    base = Path("/sys/bus/usb/devices")
    if not base.is_dir():
        return False, "no sysfs"
    try:
        for d in base.iterdir():
            try:
                vid = (d / "idVendor").read_text().strip().lower()
                pid = (d / "idProduct").read_text().strip().lower()
            except OSError:
                continue
            if vid in ("4348", "1a86") and pid == "55e0":
                return True, f"BOOT ready (sysfs {vid}:55e0)"
        return False, "Not in bootloader"
    except Exception as e:
        return False, f"sysfs: {e}"


def _bootloader_macos_ioreg() -> tuple[bool, str]:
    """macOS fallback without pyusb: inspect the USB device tree via IOKit."""
    if sys.platform != "darwin":
        return False, "n/a"
    try:
        import plistlib

        p = subprocess.run(
            ["ioreg", "-p", "IOUSB", "-l", "-w", "0", "-a"],
            capture_output=True,
            timeout=5,
        )
        if p.returncode == 0 and p.stdout:
            data = plistlib.loads(p.stdout)
            stack = [data]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    vid = node.get("idVendor")
                    pid = node.get("idProduct")
                    if vid in (0x4348, 0x1A86) and pid == 0x55E0:
                        return True, f"BOOT ready (IORegistry VID {vid:04X}:55E0)"
                    stack.extend(node.values())
                elif isinstance(node, list):
                    stack.extend(node)
        return False, "Not in bootloader"
    except Exception as e:
        return False, f"ioreg: {e}"


def bootloader_present() -> tuple[bool, str]:
    """
    Return (found, message).
    Order: pyusb → OS fallback (Windows PnP / Linux sysfs / macOS IOKit).
    """
    ok, msg = _bootloader_pyusb()
    if ok:
        return True, msg
    # Backend / not found → try OS fallbacks (still useful for auto-detect UI)
    if sys.platform == "win32":
        ok2, msg2 = _bootloader_windows_pnp()
        if ok2:
            return True, msg2
        # Prefer more specific error if pyusb failed hard
        if "backend" in msg.lower() or "not installed" in msg.lower():
            return False, msg
        return False, msg2 if msg2 != "n/a" else msg
    if sys.platform.startswith("linux"):
        ok3, msg3 = _bootloader_linux_sysfs()
        if ok3:
            return True, msg3
        return False, msg if "Not in bootloader" not in msg else msg3
    if sys.platform == "darwin":
        ok4, msg4 = _bootloader_macos_ioreg()
        if ok4:
            return True, msg4
        return False, msg if "Not in bootloader" not in msg else msg4
    return False, msg




# ---------------------------------------------------------------------------
# Layout maps: char -> [us_key_char, shift_level]  0=none 1=shift 2=altgr
# ---------------------------------------------------------------------------

def _map_letters(swap: dict[str, str] | None = None) -> dict[str, list]:
    swap = swap or {}
    out: dict[str, list] = {}
    for c in "abcdefghijklmnopqrstuvwxyz":
        k = swap.get(c, c)
        out[c] = [k, 0]
        out[c.upper()] = [k, 1]
    return out


# Raw HID usage for the ISO "Non-US \ and |" key (left of Z). ch55xduino's
# Keyboard_press() treats values >= 136 as raw HID usages (k - 136).
_ISO_BSLASH = 136 + 0x64  # 0xEC


def _build_azerty() -> dict[str, list]:
    m = _map_letters({"a": "q", "q": "a", "z": "w", "w": "z", "m": ";"})
    for d in "0123456789":
        m[d] = [d, 1]
    for r in [
        ["&", "1", 0], ["!", "8", 0], ["(", "5", 0], ['"', "3", 0], ["'", "4", 0],
        ["-", "=", 0], ["_", "=", 1], ["$", "]", 0], ["*", "]", 1], ["%", "'", 1],
        [",", "m", 0], ["?", "m", 1], [";", ",", 0], [".", ",", 1], [":", ".", 0],
        ["/", ".", 1], ["=", "/", 0], ["+", "/", 1], [")", "-", 0],
        ["|", "1", 2], ["@", "2", 2], ["#", "3", 2], ["^", "6", 2],
        ["{", "9", 2], ["}", "0", 2], ["[", "[", 2], ["]", "]", 2],
        ["`", "\\", 2], ["~", "/", 2], ["\\", _ISO_BSLASH, 2],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_de() -> dict[str, list]:
    # German QWERTZ → US key positions
    m = _map_letters({"y": "z", "z": "y"})
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["§", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["ß", "-", 0], ["?", "-", 1], ["\\", "-", 2],
        ["ü", "[", 0], ["Ü", "[", 1], ["+", "]", 0], ["*", "]", 1], ["~", "]", 2],
        ["ö", ";", 0], ["Ö", ";", 1], ["ä", "'", 0], ["Ä", "'", 1],
        ["#", "\\", 0], ["'", "\\", 1],
        ["´", "=", 0], ["`", "=", 1], ["^", "`", 0], ["°", "`", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["@", "q", 2], ["€", "e", 2], ["{", "7", 2], ["[", "8", 2],
        ["]", "9", 2], ["}", "0", 2],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], ["|", _ISO_BSLASH, 2],
        [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_uk() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["£", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["^", "6", 1], ["&", "7", 1], ["*", "8", 1],
        ["(", "9", 1], [")", "0", 1], ["_", "-", 1], ["+", "=", 1],
        ["-", "-", 0], ["=", "=", 0], ["[", "[", 0], ["{", "[", 1],
        ["]", "]", 0], ["}", "]", 1], [";", ";", 0], [":", ";", 1],
        ["'", "'", 0], ["@", "'", 1], ["#", "\\", 0], ["~", "\\", 1],
        [",", ",", 0], ["<", ",", 1], [".", ".", 0], [">", ".", 1],
        ["/", "/", 0], ["?", "/", 1], ["`", "`", 0], ["€", "4", 2],
        ["\\", _ISO_BSLASH, 0], ["|", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_es() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["·", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["?", "-", 0], ["¡", "-", 1], ["'", "'", 0], ["¨", "'", 1],
        ["+", "]", 0], ["*", "]", 1], ["[", "[", 2], ["]", "]", 2],
        ["{", "[", 1], ["}", "]", 1], ["^", "[", 0], ["`", "[", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["ñ", ";", 0], ["Ñ", ";", 1], ["ç", "'", 2], ["Ç", "'", 2],
        ["@", "2", 2], ["#", "3", 2], ["|", "1", 2], ["€", "e", 2],
        ["~", "4", 2], ["\\", "ç", 2],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_it() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["£", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["'", "-", 0], ["?", "-", 1], ["ì", "-", 2], ["^", "-", 2],
        ["è", "[", 0], ["é", "[", 1], ["+", "]", 0], ["*", "]", 1],
        ["[", "[", 2], ["]", "]", 2], ["{", "[", 1], ["}", "]", 1],
        ["ò", ";", 0], ["ç", ";", 1], ["@", ";", 2], ["#", ";", 2],
        ["à", "'", 0], ["°", "'", 1], ["ù", "\\", 0], ["§", "\\", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["€", "e", 2], ["~", "à", 2], ["`", "\\", 2],
        ["\\", "`", 0], ["|", "`", 1],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_pt() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["#", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["'", "-", 0], ["?", "-", 1], ["«", "-", 2], ["»", "=", 2],
        ["+", "]", 0], ["*", "]", 1], ["[", "[", 2], ["]", "]", 2],
        ["{", "[", 1], ["}", "]", 1], ["^", "[", 0], ["~", "[", 1],
        ["ç", ";", 0], ["Ç", ";", 1], ["º", "'", 0], ["ª", "'", 1],
        ["\\", ";", 2], ["|", ";", 2],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["@", "2", 2], ["£", "3", 2], ["§", "4", 2], ["€", "e", 2],
        ["`", "\\", 2],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m



def _build_se() -> dict[str, list]:
    """Swedish QWERTY."""
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["#", "3", 1], ["¤", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["+", "-", 0], ["?", "-", 1], ["\\", "-", 2],
        ["å", "[", 0], ["Å", "[", 1], ["ä", "'", 0], ["Ä", "'", 1],
        ["ö", ";", 0], ["Ö", ";", 1], ["§", "`", 0], ["½", "`", 1],
        ["'", "#", 0], ["*", "#", 1], ["`", "=", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], ["|", _ISO_BSLASH, 2],
        ["$", "4", 2], ["€", "5", 2], ["@", "2", 2], ["£", "3", 2],
        ["{", "7", 2], ["[", "8", 2], ["]", "9", 2], ["}", "0", 2],
        ["^", "]", 1], ["~", "]", 2],
        [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_no() -> dict[str, list]:
    """Norwegian QWERTY."""
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ['"', "2", 1], ["#", "3", 1], ["¤", "4", 1],
        ["%", "5", 1], ["&", "6", 1], ["/", "7", 1], ["(", "8", 1],
        [")", "9", 1], ["=", "0", 1],
        ["+", "-", 0], ["?", "-", 1], ["\\", "-", 2],
        ["å", "[", 0], ["Å", "[", 1], ["ø", ";", 0], ["Ø", ";", 1],
        ["æ", "'", 0], ["Æ", "'", 1], ["§", "`", 0], ["½", "`", 1],
        ["'", "#", 0], ["*", "#", 1], ["`", "=", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], ["|", _ISO_BSLASH, 2],
        ["$", "4", 2], ["€", "5", 2], ["@", "2", 2], ["£", "3", 2],
        ["{", "7", 2], ["[", "8", 2], ["]", "9", 2], ["}", "0", 2],
        ["^", "]", 1], ["~", "]", 2],
        [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_br() -> dict[str, list]:
    """Brazilian ABNT2 (common chars)."""
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["!", "1", 1], ["@", "2", 1], ["#", "3", 1], ["$", "4", 1],
        ["%", "5", 1], ["¨", "6", 1], ["&", "7", 1], ["*", "8", 1],
        ["(", "9", 1], [")", "0", 1], ["_", "-", 1], ["+", "=", 1],
        ["-", "-", 0], ["=", "=", 0], ["§", "=", 2],
        ["'", "'", 0], ['"', "'", 1], ["[", "'", 2], ["]", "'", 2],
        ["{", "'", 2], ["}", "'", 2],
        ["´", "`", 0], ["`", "`", 1], ["^", "`", 2], ["~", "`", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["/", "q", 2], ["?", "w", 2],
        ["ç", ";", 0], ["Ç", ";", 1],
        ["á", "a", 2], ["é", "e", 2], ["í", "i", 2], ["ó", "o", 2], ["ú", "u", 2],
        ["ã", "a", 1], ["õ", "o", 1], ["â", "a", 2], ["ê", "e", 2], ["ô", "o", 2],
        ["à", "a", 2], ["ü", "u", 2],
        ["£", "3", 2], ["¢", "4", 2], ["¬", "6", 2], ["|", "\\", 2],
        ["\\", _ISO_BSLASH, 0],
        ["<", _ISO_BSLASH, 0], [">", _ISO_BSLASH, 1], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m

LAYOUT_TABLES: dict[str, dict[str, list] | None] = {
    "us": None,
    "az": _build_azerty(),
    "de": _build_de(),
    "uk": _build_uk(),
    "es": _build_es(),
    "it": _build_it(),
    "pt": _build_pt(),
    "se": _build_se(),
    "no": _build_no(),
    "br": _build_br(),
}

LAYOUT_NAMES = {
    "us": "US QWERTY",
    "az": "Belgian AZERTY",
    "de": "German QWERTZ",
    "uk": "UK QWERTY",
    "es": "Spanish QWERTY",
    "it": "Italian QWERTY",
    "pt": "Portuguese QWERTY",
    "se": "Swedish QWERTY",
    "no": "Norwegian QWERTY",
    "br": "Brazilian ABNT2",
}

MODS = {
    "CTRL": 0x01, "CONTROL": 0x01, "SHIFT": 0x02, "ALT": 0x04,
    "GUI": 0x08, "WINDOWS": 0x08, "COMMAND": 0x08,
    "RCTRL": 0x10, "RIGHTCTRL": 0x10, "RSHIFT": 0x20, "RIGHTSHIFT": 0x20,
    "RALT": 0x40, "RIGHTALT": 0x40,
}
KEYS = {
    "ENTER": "KEY_RETURN", "RETURN": "KEY_RETURN", "ESC": "KEY_ESC", "ESCAPE": "KEY_ESC",
    "BACKSPACE": "KEY_BACKSPACE", "TAB": "KEY_TAB", "SPACE": "' '",
    "CAPSLOCK": "KEY_CAPS_LOCK",
    # ch55xduino has no KEY_* defines for these; raw HID usage + 136 (>136
    # selects the raw-key path in Keyboard_press()).
    "PRINTSCREEN": "0xCE",  # HID 0x46
    "SCROLLLOCK": "0xCF",   # HID 0x47
    "PAUSE": "0xD0",        # HID 0x48
    "MENU": "0xED",         # HID 0x65 (Application)
    "INSERT": "KEY_INSERT",
    "HOME": "KEY_HOME", "PAGEUP": "KEY_PAGE_UP", "DELETE": "KEY_DELETE", "DEL": "KEY_DELETE",
    "END": "KEY_END", "PAGEDOWN": "KEY_PAGE_DOWN",
    "RIGHT": "KEY_RIGHT_ARROW", "RIGHTARROW": "KEY_RIGHT_ARROW",
    "LEFT": "KEY_LEFT_ARROW", "LEFTARROW": "KEY_LEFT_ARROW",
    "DOWN": "KEY_DOWN_ARROW", "DOWNARROW": "KEY_DOWN_ARROW",
    "UP": "KEY_UP_ARROW", "UPARROW": "KEY_UP_ARROW",
}

KNOWN_CMDS = {
    "REM", "DEFAULT_DELAY", "DEFAULTDELAY", "DELAY", "STRING", "STRINGLN",
    "REPEAT", "ENTER", "ESCAPE", "ESC", "TAB", "SPACE", "BACKSPACE",
    "CAPSLOCK", "PRINTSCREEN", "SCROLLLOCK", "PAUSE", "INSERT", "HOME",
    "PAGEUP", "DELETE", "DEL", "END", "PAGEDOWN", "RIGHT", "RIGHTARROW",
    "LEFT", "LEFTARROW", "DOWN", "DOWNARROW", "UP", "UPARROW", "MENU",
    "CTRL", "CONTROL", "SHIFT", "ALT", "GUI", "WINDOWS", "COMMAND",
    "RCTRL", "RIGHTCTRL", "RSHIFT", "RIGHTSHIFT", "RALT", "RIGHTALT",
} | {f"F{i}" for i in range(1, 13)}


def hex_byte(n: int) -> str:
    return f"0x{n:02X}"


def validate_script(src: str) -> tuple[list[str], list[str]]:
    """Return (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    lines = [ln for ln in src.splitlines() if ln.strip() and not ln.lstrip().upper().startswith("REM")]
    if not lines:
        errors.append("Script is empty (no commands).")
        return errors, warnings

    had_action = False
    for i, raw in enumerate(src.splitlines()):
        line = raw.lstrip()
        if not line.strip():
            continue
        n = i + 1
        m = re.match(r"^(\S+)(?: (.*))?$", line)
        if not m:
            continue
        cmd, arg = m.group(1).upper(), m.group(2) or ""
        if cmd == "REM":
            continue
        if cmd in ("DEFAULT_DELAY", "DEFAULTDELAY"):
            try:
                int(arg)
            except ValueError:
                warnings.append(f"Line {n}: DEFAULT_DELAY needs a number")
            continue
        if cmd == "DELAY":
            try:
                d = int(arg)
                if d > 10000:
                    warnings.append(f"Line {n}: very large DELAY ({d} ms)")
            except ValueError:
                warnings.append(f"Line {n}: DELAY needs a number")
            had_action = True
            continue
        if cmd == "REPEAT":
            if not had_action:
                errors.append(f"Line {n}: REPEAT has no prior action")
            elif not arg.strip().isdigit():
                warnings.append(f"Line {n}: REPEAT needs a count")
            continue
        if cmd in ("STRING", "STRINGLN"):
            if not arg and cmd == "STRING":
                warnings.append(f"Line {n}: empty STRING")
            had_action = True
            continue
        # Key combo line
        parts = line.strip().split()
        if len(parts) > 1 and parts[-1].isdigit():
            parts = parts[:-1]
        unknown = []
        for tok in parts:
            u = tok.upper()
            if u in MODS or u in KEYS or re.match(r"^F([1-9]|1[0-2])$", u):
                continue
            if len(tok) == 1 and 0x21 <= ord(tok) <= 0x7E:
                continue
            if u not in KNOWN_CMDS:
                unknown.append(tok)
        if unknown:
            warnings.append(f'Line {n}: unknown token(s): {", ".join(unknown)}')
        elif parts:
            had_action = True

    if not had_action and not errors:
        errors.append("No actionable commands (only REM/DEFAULT_DELAY?).")
    return errors, warnings


def collect_issues(src: str, layout: str, key_delay: int, boot_delay: int) -> tuple[list[str], list[str]]:
    """validate_script() + layout conversion warnings, de-duplicated."""
    errors, warnings = validate_script(src)
    if not errors:
        _, conv_warn = convert(src, layout, key_delay, boot_delay)
        for w in conv_warn:
            if w not in warnings:
                warnings.append(w)
    return errors, warnings



def estimate_runtime_ms(src: str, key_delay: int = 2, boot_delay: int = 500) -> tuple[int, str]:
    """Rough payload runtime on target after USB enum (ms)."""
    total = int(boot_delay)
    default_delay = 0
    last_action_ms = 0
    keystrokes = 0
    for raw in src.splitlines():
        line = raw.lstrip()
        if not line.strip():
            continue
        m = re.match(r"^(\S+)(?: (.*))?$", line)
        if not m:
            continue
        cmd, arg = m.group(1).upper(), m.group(2) or ""
        if cmd == "REM":
            continue
        if cmd in ("DEFAULT_DELAY", "DEFAULTDELAY"):
            try:
                default_delay = int(arg)
            except ValueError:
                default_delay = 0
            continue
        if cmd == "DELAY":
            try:
                d = int(arg)
            except ValueError:
                d = 0
            total += d
            last_action_ms = d
            continue
        if cmd == "REPEAT":
            try:
                count = int(arg) or 1
            except ValueError:
                count = 1
            total += last_action_ms * count
            continue
        if cmd in ("STRING", "STRINGLN"):
            n = len(re.sub(r"[\x00-\x1f\x7f]", "", arg))
            if cmd == "STRINGLN":
                n += 1
            # each key: key_delay press + key_delay release (+ optional default_delay)
            step = n * (2 * key_delay) + (default_delay if default_delay else 0)
            total += step
            last_action_ms = step
            keystrokes += n
            continue
        # key combo
        parts = line.strip().split()
        reps = 1
        if parts and parts[-1].isdigit():
            try:
                reps = int(parts[-1]) or 1
            except ValueError:
                pass
        step = reps * (2 * key_delay + (default_delay if default_delay else 0))
        total += step
        last_action_ms = step
        keystrokes += reps
    # human-readable
    sec = total / 1000.0
    if sec < 60:
        human = f"~{sec:.1f}s"
    else:
        human = f"~{int(sec // 60)}m {int(sec % 60)}s"
    detail = f"{human} ({total} ms, ~{keystrokes} keys)"
    return total, detail


def _c_key_literal(k) -> str:
    """C expression for a key: printable char literal, or raw numeric keycode."""
    if isinstance(k, int):
        return f"0x{k:02X}"
    if k == "'":
        return "'\\''"
    if k == "\\":
        return "'\\\\'"
    return f"'{k}'"


def convert(src: str, layout: str = "us", key_delay: int = 2, boot_delay: int = 500):
    mods: list[int] = []
    keys: list[str] = []
    warn: list[str] = []
    default_delay = 0
    last_action: tuple[list[int], list[str]] | None = None
    table = LAYOUT_TABLES.get(layout)
    try:
        key_delay = max(0, min(500, int(key_delay)))
    except (TypeError, ValueError):
        key_delay = 2
    try:
        boot_delay = max(0, min(10000, int(boot_delay)))
    except (TypeError, ValueError):
        boot_delay = 500

    for i, raw in enumerate(src.splitlines()):
        line = raw.lstrip()
        if not line.strip():
            continue
        m = re.match(r"^(\S+)(?: (.*))?$", line)
        if not m:
            continue
        cmd, arg, n = m.group(1).upper(), m.group(2) or "", i + 1
        if cmd == "REM":
            continue
        if cmd in ("DEFAULT_DELAY", "DEFAULTDELAY"):
            try:
                default_delay = max(0, min(255, int(arg)))
            except ValueError:
                default_delay = 0
            continue

        item_mods: list[int] = []
        item_keys: list[str] = []
        if cmd == "DELAY":
            try:
                d = max(0, int(arg))
            except ValueError:
                d = 0
            while d > 0:
                chunk = min(d, 255)
                item_mods.append(0xFE)
                item_keys.append(hex_byte(chunk))
                d -= chunk
        elif cmd == "REPEAT":
            try:
                count = max(1, int(arg)) if arg.strip() else 1
            except ValueError:
                count = 1
            if last_action is None:
                warn.append(f"Line {n}: REPEAT has no prior action to repeat")
            else:
                lm, lk = last_action
                for _ in range(count):
                    mods.extend(lm)
                    keys.extend(lk)
            continue
        elif cmd in ("STRING", "STRINGLN"):
            for ch in arg:
                o = ord(ch)
                if o < 0x20 or o == 0x7F:
                    continue
                if table is None:
                    if o > 0x7E:
                        warn.append(f'Line {n}: US layout cannot type "{ch}" (non-ASCII)')
                        continue
                    item_mods.append(0)
                    item_keys.append(_c_key_literal(ch))
                else:
                    a = table.get(ch)
                    if not a:
                        warn.append(f'Line {n}: layout {layout} cannot type "{ch}"')
                        continue
                    mod = 0x02 if a[1] == 1 else (0x40 if a[1] == 2 else 0)
                    item_mods.append(mod)
                    item_keys.append(_c_key_literal(a[0]))
            if cmd == "STRINGLN":
                item_mods.append(0)
                item_keys.append("KEY_RETURN")
        else:
            parts = line.strip().split()
            repeat_count = 1
            if len(parts) > 1 and parts[-1].isdigit():
                try:
                    repeat_count = max(1, int(parts[-1]))
                except ValueError:
                    pass
                parts = parts[:-1]
            combo_mod, combo_key = 0, 0
            for tok in parts:
                u = tok.upper()
                if u in MODS:
                    combo_mod |= MODS[u]
                elif u in KEYS:
                    combo_key = KEYS[u]
                elif re.match(r"^F([1-9]|1[0-2])$", u):
                    combo_key = f"KEY_{u}"
                elif len(tok) == 1 and 0x21 <= ord(tok) <= 0x7E:
                    if tok.isalpha():
                        if table is not None and tok in table:
                            a = table[tok]
                            combo_key = _c_key_literal(a[0])
                            if a[1] == 1:
                                combo_mod |= 0x02
                            if a[1] == 2:
                                combo_mod |= 0x40
                        else:
                            combo_key = _c_key_literal(tok.lower())
                            if "A" <= tok <= "Z":
                                combo_mod |= 0x02
                    else:
                        # Digits/symbols in shortcuts use their physical US key
                        # position without the layout's Shift/AltGr level.
                        combo_key = _c_key_literal(tok)
                else:
                    warn.append(f'Line {n}: unknown key "{tok}"')
            if combo_key or combo_mod:
                for _ in range(repeat_count):
                    item_mods.append(combo_mod)
                    item_keys.append(combo_key if combo_key else "0")
            else:
                continue

        if item_mods:
            if default_delay > 0:
                item_mods.append(0xFE)
                item_keys.append(hex_byte(default_delay))
            mods.extend(item_mods)
            keys.extend(item_keys)
            last_action = (list(item_mods), list(item_keys))

    empty = not mods
    mods_str = "0x00" if empty else ", ".join(
        hex_byte(m) if isinstance(m, int) else str(m) for m in mods
    )
    keys_str = "0x00" if empty else ", ".join(str(k) for k in keys)
    len_expr = "0" if empty else "sizeof(PAYLOAD_MODS)"
    layout_name = LAYOUT_NAMES.get(layout, layout)

    ino = f"""// SDCC Safe Bytecode Payload for CH552 (ch55xduino)
// Target layout: {layout_name}
// Tools -> USB Settings -> USER CODE w/ 148B USB ram
#ifndef USER_USB_RAM
#error "Select Tools -> USB Settings -> USER CODE w/ 148B USB ram"
#endif
#include "src/userUsbHidKeyboard/USBHIDKeyboard.h"

__code const uint8_t PAYLOAD_MODS[] = {{ {mods_str} }};
__code const uint16_t PAYLOAD_KEYS[] = {{ {keys_str} }};

void runPayload() {{
  uint16_t len = {len_expr};
  for (uint16_t i = 0; i < len; i++) {{
    uint8_t mod = PAYLOAD_MODS[i];
    uint16_t key = PAYLOAD_KEYS[i];
    if (mod == 0xFE) {{
      Keyboard_releaseAll();
      delay((uint8_t)key);
    }} else {{
      if (mod & 0x01) Keyboard_press(KEY_LEFT_CTRL);
      if (mod & 0x02) Keyboard_press(KEY_LEFT_SHIFT);
      if (mod & 0x04) Keyboard_press(KEY_LEFT_ALT);
      if (mod & 0x08) Keyboard_press(KEY_LEFT_GUI);
      if (mod & 0x10) Keyboard_press(KEY_RIGHT_CTRL);
      if (mod & 0x20) Keyboard_press(KEY_RIGHT_SHIFT);
      if (mod & 0x40) Keyboard_press(KEY_RIGHT_ALT);
      if (key) {{
        if (mod == 0x00 && key < 0x80) {{
          Keyboard_write((char)key);
        }} else {{
          Keyboard_press((uint8_t)key);
        }}
      }}
      delay({key_delay});
      Keyboard_releaseAll();
      delay({key_delay});
    }}
  }}
  Keyboard_releaseAll();
}}

void setup() {{
  USBInit();
  delay({boot_delay});
  Keyboard_releaseAll();
  runPayload();
}}

void loop() {{}}
"""
    return ino, warn


DEFAULT_SCRIPT = """REM Example payload
DEFAULT_DELAY 20
DELAY 1000
GUI r
DELAY 500
STRING https://www.youtube.com/watch?v=dQw4w9WgXcQ
ENTER"""


# ---------------------------------------------------------------------------
# Themes
# ---------------------------------------------------------------------------

THEMES = {
    # Flat, low-saturation palettes. The script text is the thing to look at,
    # so nothing here is brighter than it needs to be.
    "dark": {
        "bg": "#232323",
        "fg": "#e6e6e6",
        "panel": "#313131",
        "muted": "#9a9a9a",
        "accent": "#3f6d9e",
        "on_accent": "#ffffff",
        "line": "#3d3d3d",
        "ok": "#7ba05b",
        "text_bg": "#1b1b1b",
        "text_fg": "#e6e6e6",
        "log_bg": "#1b1b1b",
        "log_fg": "#a6a6a6",
        "kw": "#8aa9c9",
        "str": "#b9a06a",
        "cmt": "#7d7d7d",
        "num": "#ab8fae",
        "err": "#c4715f",
    },
    "light": {
        "bg": "#ececec",
        "fg": "#1a1a1a",
        "panel": "#fafafa",
        "muted": "#5c5c5c",
        "accent": "#2f5f9e",
        "on_accent": "#ffffff",
        "line": "#b7b7b7",
        "ok": "#3d7a3d",
        "text_bg": "#ffffff",
        "text_fg": "#1a1a1a",
        "log_bg": "#f5f5f5",
        "log_fg": "#4a4a4a",
        "kw": "#2f5f9e",
        "str": "#8a5a00",
        "cmt": "#767676",
        "num": "#74407f",
        "err": "#a83b2e",
    },
    # Dark background, red accent.
    "cyber": {
        "bg": "#0a0a0a", "fg": "#ff3b30", "panel": "#141414", "muted": "#a33a3a",
        "accent": "#ff3b30", "on_accent": "#ffffff", "line": "#2a1212",
        "ok": "#30d158", "text_bg": "#050505", "text_fg": "#ff6b63",
        "log_bg": "#0a0a0a", "log_fg": "#a33a3a",
        "kw": "#ff6b63", "str": "#ff9f0a", "cmt": "#5c2a2a", "num": "#ff8a80", "err": "#ff3b30",
    },
}

# DuckyScript keywords / autocomplete
DS_KEYWORDS = [
    "REM", "DEFAULT_DELAY", "DEFAULTDELAY", "DELAY", "STRING", "STRINGLN", "REPEAT",
    "ENTER", "ESCAPE", "ESC", "TAB", "SPACE", "BACKSPACE", "DELETE", "DEL",
    "HOME", "END", "PAGEUP", "PAGEDOWN", "UP", "DOWN", "LEFT", "RIGHT",
    "UPARROW", "DOWNARROW", "LEFTARROW", "RIGHTARROW",
    "CTRL", "CONTROL", "SHIFT", "ALT", "GUI", "WINDOWS", "COMMAND",
    "RCTRL", "RSHIFT", "RALT", "CAPSLOCK", "PRINTSCREEN", "SCROLLLOCK", "PAUSE", "INSERT", "MENU",
    "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
]

SNIPPETS = {
    "gui-r": "GUI r\nDELAY 500\n",
    "notepad": "GUI r\nDELAY 500\nSTRING notepad\nENTER\nDELAY 800\n",
    "cmd": "GUI r\nDELAY 500\nSTRING cmd\nENTER\nDELAY 800\n",
    "powershell": "GUI r\nDELAY 500\nSTRING powershell\nENTER\nDELAY 1000\n",
    "rickroll": "GUI r\nDELAY 500\nSTRING https://www.youtube.com/watch?v=dQw4w9WgXcQ\nENTER\n",
    "save-desktop": "CTRL s\nDELAY 400\n",
    "select-all": "CTRL a\n",
    "copy": "CTRL c\n",
    "paste": "CTRL v\n",
}

DOC_TEMPLATE = """REM Title: 
REM Author: 
REM Description: 
REM Target: Windows / macOS / Linux
REM Layout: us
REM
"""

# Full payload templates (NEW menu)
TEMPLATES = {
    "Documentation header": DOC_TEMPLATE,
    "Open PowerShell": """REM Title: Open PowerShell
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING powershell
ENTER
DELAY 1000
""",
    "Open CMD": """REM Title: Open CMD
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING cmd
ENTER
DELAY 800
""",
    "Open Notepad": """REM Title: Open Notepad
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING notepad
ENTER
DELAY 800
""",
    "Run dialog + type": """REM Title: Run dialog
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING 
""",
    "Hello World (Notepad)": """REM Title: Hello World
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING notepad
ENTER
DELAY 900
STRING Hello from DuckyCH552!
ENTER
""",
    "Rickroll": """REM Title: Rickroll
REM Target: Windows
REM Layout: us
REM
GUI r
DELAY 500
STRING https://www.youtube.com/watch?v=dQw4w9WgXcQ
ENTER
""",
    "WiFi profile dump (skeleton)": """REM Title: WiFi profile dump (skeleton)
REM Author: 
REM Description: Lists saved WiFi profiles to a file on Desktop. Edit as needed.
REM Target: Windows
REM Layout: us
REM WARNING: For authorized testing only.
REM
GUI r
DELAY 500
STRING powershell
ENTER
DELAY 1200
STRING netsh wlan show profiles
ENTER
DELAY 800
STRING netsh wlan export profile key=clear folder=$env:USERPROFILE\\Desktop
ENTER
""",
    "Empty": "",
}

TIPS = [
    (r"^STRING\s+$", "Empty STRING does nothing, add text after STRING."),
    (r"^DELAY\s+0\s*$", "DELAY 0 is a no-op."),
    (r"^DELAY\s+(\d{5,})", "Very large DELAY, the target may look frozen."),
    (r"^REPEAT\b", "REPEAT needs a prior key/STRING/DELAY action."),
    (r"^STRING\s+.*[\"']", "Quotes in STRING are typed as characters."),
    (r"GUI\s+r", "GUI r opens Run dialog on Windows."),
    (r"^DEFAULT_DELAY\s+0", "DEFAULT_DELAY 0 disables inter-command delays."),
]


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

def _mono_font(root: tk.Misc, size: int) -> tuple[str, int]:
    """Plain monospace face from what is actually installed, not a brand name."""
    try:
        families = set(tkfont.families(root))
    except Exception:
        families = set()
    for name in ("Consolas", "DejaVu Sans Mono", "Liberation Mono", "Menlo", "Courier New", "Courier"):
        if name in families:
            return (name, size)
    return ("Courier", size)


class _ButtonFlow(ttk.Frame):
    """Left-aligned button bar that wraps instead of clipping.

    A plain frame packs its buttons side by side; once the window is narrower
    than the row, Tk clips the trailing buttons and they vanish. This frame
    measures its children and reflows them onto extra lines as space shrinks,
    so every action stays reachable at any window size.
    """

    def __init__(self, master: tk.Misc, line_gap: int = 6, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self._items: list[tuple[tk.Widget, int, int]] = []  # widget, left pad, right pad
        self._line_gap = line_gap
        self._width = -1
        self._reflow_job: str | None = None
        self.pack_propagate(False)
        self.bind("<Configure>", self._on_configure)

    def add(self, widget: tk.Widget, padx: int | tuple[int, int] = 6) -> tk.Widget:
        if isinstance(padx, tuple):
            left, right = padx
        else:
            left = right = padx
        self._items.append((widget, int(left), int(right)))
        self._schedule()
        return widget

    def _on_configure(self, event: "tk.Event[tk.Misc]") -> None:
        # Height-only changes (our own resize) must not trigger another reflow.
        if abs(event.width - self._width) < 2:
            return
        self._width = event.width
        self._schedule()

    def _schedule(self) -> None:
        if self._reflow_job is not None:
            try:
                self.after_cancel(self._reflow_job)
            except Exception:
                pass
        self._reflow_job = self.after_idle(self._reflow)

    def _reflow(self) -> None:
        self._reflow_job = None
        if not self._items:
            return
        width = self._width
        if width <= 1:
            # Not mapped yet — assume a comfortable width, <Configure> corrects it.
            width = max(self.master.winfo_width() - 56, 0) or 1200

        rows: list[list[tuple[tk.Widget, int]]] = []
        row: list[tuple[tk.Widget, int]] = []
        x = 0
        for widget, left, right in self._items:
            w = max(widget.winfo_reqwidth(), 1)
            if row and x + left + w > width:
                rows.append(row)
                row, x = [], 0
            row.append((widget, x + left))
            x += left + w + right
        if row:
            rows.append(row)

        y = 0
        for line in rows:
            h = max(widget.winfo_reqheight() for widget, _ in line)
            for widget, wx in line:
                widget.place(x=wx, y=y)
            y += h + self._line_gap
        height = max(y - self._line_gap, 0) if rows else 0
        try:
            current = int(self.cget("height"))
        except (ValueError, TypeError, tk.TclError):
            current = -1  # unset option reported as '' — treat as changed
        if current != height:
            self.configure(height=height)

    def refresh(self) -> None:
        """Re-measure (e.g. after a label text change)."""
        self._schedule()


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"DuckyCH552 v{APP_VERSION}")
        self.geometry("920x740")
        self.minsize(720, 560)
        self.cfg = load_config()
        self.layout_var = tk.StringVar(value=self.cfg.get("layout", "us"))
        self.key_delay = tk.IntVar(value=int(self.cfg.get("key_delay", 2)))
        self.boot_delay = tk.IntVar(value=int(self.cfg.get("boot_delay", 500)))
        saved_theme = self.cfg.get("theme", "dark")
        if saved_theme not in THEMES:
            saved_theme = "dark"
        self.theme_var = tk.StringVar(value=saved_theme)
        self.status_var = tk.StringVar(value="Ready")
        self.device_var = tk.StringVar(value="No device")
        self.progress_var = tk.DoubleVar(value=0)
        self.runtime_var = tk.StringVar(value="Runtime: -")
        self.tip_var = tk.StringVar(value="")
        self.live_issues_var = tk.StringVar(value="")
        self._ac_win = None
        self._highlight_job = None
        self._live_job = None
        self.auto_upload_var = tk.BooleanVar(value=bool(self.cfg.get("auto_upload", True)))
        self.portable_var = tk.BooleanVar(value=bool(self.cfg.get("portable", True)))
        self._busy = False
        self._was_boot = False
        self._fw_path: Path | None = None  # last successful compile
        self._fw_script_hash: str | None = None
        self._poll_ms = 1000  # faster while waiting for BOOT after compile
        self._poll_inflight = False
        self._closing = False
        self._ui_queue: queue.Queue = queue.Queue()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build()
        self._apply_theme(self.theme_var.get())
        self.after(20, self._drain_ui_queue)
        self.after(200, self._first_launch_check)
        self.after(400, self._poll_device)

    # ------------------------------------------------------------------
    # Thread-safe UI marshalling (Tk must only be touched on the main thread)
    # ------------------------------------------------------------------

    def _post(self, fn) -> None:
        if not self._closing:
            self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        if self._closing:
            return
        try:
            for _ in range(100):
                fn = self._ui_queue.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        except Exception:
            pass
        if not self._closing:
            self.after(20, self._drain_ui_queue)

    def _on_close(self) -> None:
        self._closing = True
        try:
            self.quit()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _build(self) -> None:
        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except tk.TclError:
            pass

        # Tight outer padding: the script area should get the space.
        top = ttk.Frame(self, padding=(12, 10))
        top.pack(fill=tk.BOTH, expand=True)
        self._main = top

        # Header: name, version, device state, settings
        hdr = ttk.Frame(top)
        hdr.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(hdr, text="DuckyCH552", style="Title.TLabel").pack(side=tk.LEFT)
        ttk.Label(hdr, text=f"v{APP_VERSION}", style="Muted.TLabel").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Label(hdr, textvariable=self.device_var, style="Ok.TLabel").pack(side=tk.RIGHT, padx=(0, 14))
        ttk.Button(hdr, text="Settings", command=self.open_settings).pack(side=tk.RIGHT)

        self.script = scrolledtext.ScrolledText(
            top, height=16, wrap=tk.WORD,
            font=_mono_font(self, 11),
            undo=True, maxundo=-1, autoseparators=True
        )
        self.script.pack(fill=tk.BOTH, expand=True)
        self.script.insert("1.0", DEFAULT_SCRIPT)
        try:
            self.script.edit_reset()
        except tk.TclError:
            pass
        self.script.bind("<KeyRelease>", self._on_script_key)
        self.script.bind("<Tab>", self._on_tab_complete)
        self.script.bind("<Control-space>", self._on_tab_complete)
        self.script.bind("<<Modified>>", self._on_modified)
        self.script.bind("<Control-z>", self._undo)
        self.script.bind("<Control-Z>", self._undo)
        self.script.bind("<Control-y>", self._redo)
        self.script.bind("<Control-Y>", self._redo)
        self.script.bind("<Control-Shift-z>", self._redo)
        self.script.bind("<Control-Shift-Z>", self._redo)
        self.script.bind("<Control-f>", self._find_dialog)
        self.script.bind("<Control-F>", self._find_dialog)
        self.script.bind("<Control-h>", self._replace_dialog)
        self.script.bind("<Control-H>", self._replace_dialog)
        self.script.bind("<Control-g>", self._goto_line_dialog)
        self.script.bind("<Control-G>", self._goto_line_dialog)
        # Drag & drop .txt / .ds files
        try:
            self.script.drop_target_register("DND_Files")
            self.script.dnd_bind("<<Drop>>", self._on_drop_files)
        except Exception:
            # tkinterdnd2 not required; fallback via bind_all for Windows shell drop is limited
            self.script.bind("<Button-1>", lambda e: self.script.focus_set())

        self.bind_all("<Control-f>", self._find_dialog)
        self.bind_all("<Control-F>", self._find_dialog)
        self.bind_all("<Control-h>", self._replace_dialog)
        self.bind_all("<Control-H>", self._replace_dialog)
        self.bind_all("<Control-g>", self._goto_line_dialog)
        self.bind_all("<Control-G>", self._goto_line_dialog)
        self.after(100, self._update_runtime)
        try:
            self.key_delay.trace_add("write", lambda *_: self._update_runtime())
            self.boot_delay.trace_add("write", lambda *_: self._update_runtime())
        except Exception:
            pass

        opts = ttk.Frame(top)
        opts.pack(fill=tk.X, pady=(6, 2))
        ttk.Label(opts, text="Layout").pack(side=tk.LEFT)
        ttk.Combobox(
            opts,
            textvariable=self.layout_var,
            values=list(LAYOUT_NAMES.keys()),
            width=6,
            state="readonly",
        ).pack(side=tk.LEFT, padx=(6, 14))
        ttk.Label(opts, text="Key delay").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=50, textvariable=self.key_delay, width=5).pack(
            side=tk.LEFT, padx=(6, 14)
        )
        ttk.Label(opts, text="Boot delay").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=5000, textvariable=self.boot_delay, width=6).pack(
            side=tk.LEFT, padx=(6, 14)
        )
        ttk.Label(opts, textvariable=self.runtime_var, style="Muted.TLabel").pack(side=tk.RIGHT)

        meta = ttk.Frame(top)
        meta.pack(fill=tk.X, pady=(2, 2))
        ttk.Checkbutton(
            meta,
            text="Auto-upload on BOOT",
            variable=self.auto_upload_var,
            command=self._save_auto_upload,
        ).pack(side=tk.LEFT)
        ttk.Label(meta, textvariable=self.tip_var, style="Muted.TLabel").pack(side=tk.RIGHT)

        self._live_label = ttk.Label(top, textvariable=self.live_issues_var, style="Muted.TLabel", wraplength=840)
        self._live_label.pack(anchor=tk.W)
        # Keep the hint text inside the window when it is resized narrow.
        top.bind("<Configure>", self._on_top_resize, add="+")
        # Hidden when no issues (no "Live: OK" clutter)

        # Actions in one bar: Upload first, the rest in plain button order.
        # Wraps onto extra lines when the window is narrow (see _ButtonFlow).
        row = _ButtonFlow(top)
        row.pack(fill=tk.X, pady=(8, 6))
        self.upload_btn = ttk.Button(row, text="Upload", style="Accent.TButton", command=self.upload)
        row.add(self.upload_btn, padx=(0, 10))
        self.compile_btn = ttk.Button(row, text="Compile", command=self.compile_only)
        row.add(self.compile_btn, padx=(0, 6))
        row.add(ttk.Button(row, text="Check", command=self.check_script), padx=(0, 6))
        row.add(ttk.Button(row, text="Save .ino", command=self.save_ino), padx=(0, 6))
        row.add(ttk.Button(row, text="Open", command=self.open_script), padx=(0, 6))
        row.add(ttk.Button(row, text="New", command=self.show_templates_menu), padx=(0, 6))
        row.add(ttk.Button(row, text="Snippets", command=self.show_snippets_menu), padx=(0, 6))
        row.add(ttk.Button(row, text="Find", command=self._find_dialog), padx=(0, 6))
        row.add(ttk.Button(row, text="Library", command=self.show_payload_library), padx=(0, 6))
        row.add(ttk.Button(row, text="Export", command=self.show_export_menu), padx=(0, 6))
        row.add(ttk.Button(row, text="Shortcuts", command=self.show_shortcuts), padx=0)
        self._action_flow = row

        prog = ttk.Frame(top)
        prog.pack(fill=tk.X, pady=(2, 0))
        self.progress = ttk.Progressbar(prog, variable=self.progress_var, maximum=100)
        self.progress.pack(fill=tk.X, expand=True)

        self.log = scrolledtext.ScrolledText(top, height=5, state="disabled", font=_mono_font(self, 9))
        self.log.pack(fill=tk.BOTH, expand=False, pady=(6, 0))
        # Short status line; the log carries the detail.
        ttk.Label(top, textvariable=self.status_var, style="TLabel").pack(anchor=tk.W, pady=(4, 0))

    def _on_top_resize(self, event: "tk.Event[tk.Misc]") -> None:
        """Wrap the issue hint to the current width instead of a fixed 840 px."""
        wrap = max(int(event.width) - 60, 200)
        try:
            if int(self._live_label.cget("wraplength")) != wrap:
                self._live_label.configure(wraplength=wrap)
        except Exception:
            pass

    def _apply_theme(self, name: str) -> None:
        t = THEMES.get(name, THEMES["dark"])
        self._theme = t
        self.configure(bg=t["bg"])
        style = self._style
        on = t.get("on_accent", "#ffffff")
        panel = t["panel"]
        line = t.get("line", panel)
        ok = t.get("ok", "#30d158")
        # The desktop's own UI font for controls; monospace only for code and log.
        try:
            base = tkfont.nametofont("TkDefaultFont").actual()
            ui = (base["family"], int(base["size"]))
        except Exception:
            ui = ("Helvetica", 10)
        ui_b = (ui[0], ui[1], "bold")
        title_f = (ui[0], ui[1] + 3, "bold")
        mono = _mono_font(self, max(ui[1], 10))

        # One flat element per button so the palette drives it on every platform.
        style.layout(
            "TButton",
            [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})],
        )
        style.layout(
            "Horizontal.TProgressbar",
            [
                (
                    "Horizontal.Progressbar.trough",
                    {
                        "sticky": "nswe",
                        "children": [("Horizontal.Progressbar.pbar", {"side": "left", "sticky": "ns"})],
                    },
                )
            ],
        )

        style.configure(".", background=t["bg"], foreground=t["fg"], font=ui)
        style.configure("TFrame", background=t["bg"])
        style.configure("TLabel", background=t["bg"], foreground=t["fg"], font=ui)
        style.configure("Muted.TLabel", background=t["bg"], foreground=t["muted"], font=ui)
        style.configure("Ok.TLabel", background=t["bg"], foreground=ok, font=ui)
        style.configure("Title.TLabel", background=t["bg"], foreground=t["fg"], font=title_f)
        style.configure("Section.TLabel", background=t["bg"], foreground=t["fg"], font=ui_b)
        style.configure("TSeparator", background=line)

        def flat_button(stylename: str, bg: str, fg: str, accent: bool = False) -> None:
            hover = t["accent"] if accent else line
            style.configure(
                stylename,
                background=bg,
                foreground=fg,
                borderwidth=0,
                relief="flat",
                focusthickness=0,
                focuscolor=bg,
                bordercolor=bg,
                lightcolor=bg,
                darkcolor=bg,
                padding=(8, 4),
                font=ui_b if accent else ui,
            )
            style.map(
                stylename,
                background=[("active", hover), ("pressed", t["accent"])],
                foreground=[("active", on if accent else t["fg"]), ("pressed", on)],
                bordercolor=[("active", hover), ("pressed", t["accent"])],
                lightcolor=[("active", hover), ("pressed", t["accent"])],
                darkcolor=[("active", hover), ("pressed", t["accent"])],
            )

        flat_button("TButton", panel, t["fg"])
        flat_button("Accent.TButton", t["accent"], on, accent=True)

        style.configure(
            "TCheckbutton",
            background=t["bg"],
            foreground=t["fg"],
            font=ui,
            borderwidth=0,
            focuscolor=t["bg"],
        )
        style.map(
            "TCheckbutton",
            background=[("active", t["bg"]), ("selected", t["bg"])],
            indicatorcolor=[("selected", t["accent"]), ("!selected", panel)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=panel,
            background=panel,
            foreground=t["fg"],
            arrowcolor=t["accent"],
            borderwidth=1,
            relief="flat",
            bordercolor=line,
            lightcolor=panel,
            darkcolor=panel,
            padding=6,
            insertcolor=t["fg"],
            font=ui,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", panel), ("disabled", t["bg"])],
            foreground=[("readonly", t["fg"])],
            bordercolor=[("focus", t["accent"])],
            lightcolor=[("focus", panel)],
            darkcolor=[("focus", panel)],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=panel,
            background=panel,
            foreground=t["fg"],
            arrowcolor=t["accent"],
            borderwidth=1,
            relief="flat",
            bordercolor=line,
            lightcolor=panel,
            darkcolor=panel,
            padding=4,
            font=ui,
        )
        style.map(
            "TSpinbox",
            bordercolor=[("focus", t["accent"])],
            lightcolor=[("focus", panel)],
            darkcolor=[("focus", panel)],
        )
        style.configure(
            "Horizontal.TProgressbar",
            background=t["accent"],
            troughcolor=panel,
            borderwidth=0,
            thickness=6,
            lightcolor=t["accent"],
            darkcolor=t["accent"],
            bordercolor=panel,
        )
        self.option_add("*TCombobox*Listbox.background", panel)
        self.option_add("*TCombobox*Listbox.foreground", t["fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", t["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", on)
        self.option_add("*TCombobox*Listbox.font", f"{mono[0]} {mono[1]}")
        try:
            self.script.configure(
                bg=t["text_bg"],
                fg=t["text_fg"],
                insertbackground=t["accent"],
                selectbackground=t["accent"],
                selectforeground=on,
                relief="solid",
                borderwidth=1,
                highlightthickness=1,
                highlightbackground=line,
                highlightcolor=t["accent"],
                padx=8,
                pady=6,
                font=mono,
            )
            self.log.configure(
                bg=t["log_bg"],
                fg=t["log_fg"],
                insertbackground=t["log_fg"],
                selectbackground=line,
                selectforeground=t["fg"],
                relief="solid",
                borderwidth=1,
                highlightthickness=1,
                highlightbackground=line,
                highlightcolor=t["accent"],
                padx=6,
                pady=4,
                font=(mono[0], max(mono[1] - 1, 8)),
            )
            self.script.tag_configure("kw", foreground=t.get("kw", t["accent"]))
            self.script.tag_configure("str", foreground=t.get("str", t["muted"]))
            self.script.tag_configure("cmt", foreground=t.get("cmt", t["muted"]))
            self.script.tag_configure("num", foreground=t.get("num", t["fg"]))
            self.script.tag_configure("err", foreground=t.get("err", "#f00"), underline=True)
            self.script.tag_configure("match", background=t["accent"], foreground=on)
            self._highlight_all()
        except Exception:
            pass
        self.theme_var.set(name)
        self.cfg["theme"] = name
        save_config(self.cfg)

    def _log(self, msg: str) -> None:
        def ap() -> None:
            self.log.configure(state="normal")
            self.log.insert(tk.END, str(msg).rstrip() + "\n")
            self.log.see(tk.END)
            self.log.configure(state="disabled")

        self._post(ap)

    def _set_status(self, s: str) -> None:
        self._post(lambda: self.status_var.set(s))

    def _set_progress(self, v: float) -> None:
        self._post(lambda: self.progress_var.set(v))

    def _show_error(self, title: str, msg: str) -> None:
        self._post(lambda: messagebox.showerror(title, msg))

    def _show_info(self, title: str, msg: str) -> None:
        self._post(lambda: messagebox.showinfo(title, msg))

    def _show_warning(self, title: str, msg: str) -> None:
        self._post(lambda: messagebox.showwarning(title, msg))


    def _save_auto_upload(self) -> None:
        self.cfg["auto_upload"] = bool(self.auto_upload_var.get())
        save_config(self.cfg)

    def _update_runtime(self) -> None:
        try:
            kd = int(self.key_delay.get())
            bd = int(self.boot_delay.get())
        except Exception:
            kd, bd = 2, 500
        src = self.script.get("1.0", tk.END)
        _, detail = estimate_runtime_ms(src, kd, bd)
        self.runtime_var.set(f"RUNTIME {detail}")

    def _poll_device(self) -> None:
        if self._closing or self._poll_inflight:
            return
        self._poll_inflight = True

        def work() -> None:
            try:
                ok, msg = bootloader_present()
            except Exception as e:
                ok, msg = False, f"detect error: {e}"
            self._post(lambda: self._on_poll_result(ok, msg))

        threading.Thread(target=work, daemon=True).start()

    def _on_poll_result(self, ok: bool, msg: str) -> None:
        self._poll_inflight = False
        if self._closing:
            return
        label = f"● BOOT {msg}" if ok else f"○ {msg}"
        self.device_var.set(label)
        if ok and not self._was_boot:
            self._was_boot = True
            self._log(f"BOOT detected: {msg}")
            if self.auto_upload_var.get() and not self._busy:
                self.after(100, self._auto_upload_trigger)
        elif not ok:
            if self._was_boot:
                self._log("BOOT device gone")
            self._was_boot = False
        # Faster poll while we have firmware ready and wait for BOOT
        interval = 500 if (self._firmware_ready() and self.auto_upload_var.get()) else self._poll_ms
        self.after(interval, self._poll_device)

    def _auto_upload_trigger(self) -> None:
        """Called on rising edge of BOOT detection when AUTO-UPLOAD is on."""
        if self._busy:
            self._log("BOOT seen while busy, skipping auto-upload")
            return
        if not self.auto_upload_var.get():
            return
        if self._firmware_ready():
            self._log("BOOT → flash")
            self._set_status("● BOOT → flashing")
            self.flash_only()
        else:
            src = self.script.get("1.0", tk.END).strip()
            if not src or src.startswith("REM Example"):
                self._set_status("BOOT detected, press Compile")
                return
            self._log("BOOT → full upload")
            self._set_status("● BOOT → upload")
            self.upload()

    def _script_key(self) -> str:
        src = self.script.get("1.0", tk.END)
        try:
            kd, bd = int(self.key_delay.get()), int(self.boot_delay.get())
        except Exception:
            kd, bd = 2, 500
        return f"{src}|{self.layout_var.get()}|{kd}|{bd}"

    def _hash_key(self, key: str) -> str:
        return hashlib.sha256(key.encode("utf-8", errors="replace")).hexdigest()

    def _script_hash(self) -> str:
        return self._hash_key(self._script_key())

    def _firmware_ready(self) -> bool:
        if not self._fw_path or not Path(self._fw_path).is_file():
            return False
        return self._fw_script_hash == self._script_hash()



    def _first_launch_check(self) -> None:
        if self.cfg.get("setup_done") and toolchain_ready():
            return
        if not toolchain_ready():
            if messagebox.askyesno(
                "First launch setup",
                "Compiler tools are not installed yet.\n\n"
                "Install arduino-cli + CH55xDuino (SDCC) now?\n"
                "(Needs internet, one-time, ~50–100 MB)\n\n"
                "Afterwards use Settings → Install drivers for the USB driver.",
            ):
                self.install_toolchain(then_mark=True)
            else:
                self._log("Setup skipped. Use Settings → Install toolchain when ready.")
        else:
            self.cfg["setup_done"] = True
            save_config(self.cfg)

    def open_settings(self) -> None:
        win = tk.Toplevel(self)
        win.title("Settings")
        win.geometry("480x480")
        win.transient(self)
        t = getattr(self, "_theme", THEMES["dark"])
        win.configure(bg=t["bg"])
        f = ttk.Frame(win, padding=18)
        f.pack(fill=tk.BOTH, expand=True)

        ttk.Label(f, text="Install", style="Section.TLabel").pack(anchor=tk.W, pady=(0, 6))
        ttk.Button(
            f, text="Install compiler (arduino-cli + ch55xduino)", command=self.install_toolchain
        ).pack(fill=tk.X, pady=3)
        ttk.Button(f, text="Install drivers", command=self.install_drivers).pack(fill=tk.X, pady=3)
        ttk.Button(f, text="Detect CH552 in BOOT", command=self.detect).pack(fill=tk.X, pady=3)

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(f, text="Portable", style="Section.TLabel").pack(anchor=tk.W)
        ttk.Checkbutton(
            f,
            text="Keep data next to app",
            variable=self.portable_var,
            command=self._save_portable,
        ).pack(anchor=tk.W, pady=4)
        ttk.Label(
            f,
            text=f"DATA:\n{ROOT}",
            justify=tk.LEFT,
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(0, 6))

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(f, text="Theme", style="Section.TLabel").pack(anchor=tk.W)
        theme_row = ttk.Frame(f)
        theme_row.pack(fill=tk.X, pady=4)
        ttk.Combobox(
            theme_row,
            textvariable=self.theme_var,
            values=list(THEMES.keys()),
            state="readonly",
            width=12,
        ).pack(side=tk.LEFT)
        ttk.Button(theme_row, text="Apply", command=lambda: self._apply_theme(self.theme_var.get())).pack(
            side=tk.LEFT, padx=8
        )

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(
            f,
            text="Install drivers once. For BOOT mode hold a magnet on the USB while plugging in, then press Upload.",
            justify=tk.LEFT,
            style="Muted.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(f, text=f"v{APP_VERSION}   {GITHUB_REPO}", style="Muted.TLabel").pack(anchor=tk.W, pady=(12, 0))

    def _save_portable(self) -> None:
        self.cfg["portable"] = bool(self.portable_var.get())
        save_config(self.cfg)
        # Marker file for portable installs
        marker = ROOT / "portable.txt"
        try:
            if self.portable_var.get():
                marker.write_text("DuckyCH552 portable mode\n", encoding="utf-8")
            elif marker.is_file():
                marker.unlink()
        except OSError:
            pass
        self._log(f"Portable mode {'ON' if self.portable_var.get() else 'OFF'} → {ROOT}")



    def install_drivers(self) -> None:
        """Install USB drivers for CH552 bootloader (Windows: Zadig, Linux: udev, macOS: libusb)."""
        def work() -> None:
            try:
                if sys.platform == "win32":
                    self._install_drivers_windows()
                elif sys.platform.startswith("linux"):
                    self._install_drivers_linux()
                else:
                    self._install_drivers_macos()
            except Exception as e:
                self._log(f"Driver install error: {e}")
                self._show_error("Drivers", f"Driver install failed:\n{e}")

        threading.Thread(target=work, daemon=True).start()

    def _install_drivers_macos(self) -> None:
        """macOS needs no vendor driver; only libusb + pyusb for USB access."""
        lib = _find_libusb()
        if lib:
            msg = (
                "libusb is already available:\n"
                f"  {lib}\n\n"
                "No CH552 driver is needed on macOS.\n"
                "Put the CH552 in BOOT mode and press Upload."
            )
            self._set_status("Drivers ready (libusb found)")
            self._show_info("Drivers", msg)
            return
        brew = shutil.which("brew")
        if not brew:
            msg = (
                "macOS needs libusb to talk to the CH552 bootloader.\n\n"
                "Install Homebrew (https://brew.sh), then run:\n"
                "  brew install libusb\n\n"
                "Also install pyusb:\n"
                "  pip3 install pyusb"
            )
            self._set_status("libusb missing")
            self._show_info("Drivers", msg)
            return
        self._set_status("Installing libusb via Homebrew…")
        self._log("Running: brew install libusb")
        p = subprocess.run(
            [brew, "install", "libusb"],
            capture_output=True,
            text=True,
            timeout=600,
        )
        out = ((p.stdout or "") + (p.stderr or "")).strip()
        if out:
            self._log(out)
        if p.returncode == 0:
            self._set_status("libusb installed")
            self._show_info(
                "Drivers",
                "libusb installed with Homebrew.\nRestart the app, then Upload.",
            )
        else:
            self._set_status("libusb install failed")
            self._show_error(
                "Drivers",
                "Homebrew could not install libusb. See log.\n\n"
                "Run manually:  brew install libusb",
            )

    def _install_drivers_windows(self) -> None:
        """Download Zadig if needed and launch it elevated."""
        drivers_dir = TOOLS / "drivers"
        drivers_dir.mkdir(parents=True, exist_ok=True)
        zadig = drivers_dir / "zadig.exe"

        if not zadig.is_file():
            self._set_status("Downloading Zadig…")
            self._log("Downloading Zadig…")
            try:
                # Official Zadig release (stable)
                url = "https://github.com/pbatard/libwdi/releases/download/v1.5.1/zadig-2.9.exe"
                req = Request(url, headers={"User-Agent": f"DuckyCH552/{APP_VERSION}"})
                with urlopen(req, timeout=60) as r:
                    data = r.read()
                zadig.write_bytes(data)
                self._log(f"Saved {zadig} ({len(data)} bytes)")
            except Exception as e:
                self._log(f"Download failed: {e}")
                self._show_error(
                    "Drivers",
                    "Could not download Zadig.\n\n"
                    "Download it manually from:\nhttps://zadig.akeo.ie/\n\n"
                    "Then: Options → List All Devices → select the BOOT device\n"
                    "(VID 4348 or 1A86, PID 55E0) → install WinUSB or libusb-win32.",
                )
                self._set_status("Driver download failed")
                return

        self._set_status("Launching Zadig…")
        self._log("Launching Zadig (run as Administrator if prompted)")

        # Launch elevated when possible
        try:
            import ctypes
            # ShellExecute "runas" = elevate
            rc = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", str(zadig), None, str(drivers_dir), 1
            )
            if rc <= 32:
                # Fallback: normal start
                subprocess.Popen([str(zadig)], cwd=str(drivers_dir))
        except Exception:
            subprocess.Popen([str(zadig)], cwd=str(drivers_dir))

        self._show_info(
            "Install drivers",
            "Zadig is opening.\n\n"
            "1. Put the CH552 in BOOT mode (hold BOOT while plugging USB).\n"
            "2. In Zadig: Options → List All Devices.\n"
            "3. Select the device with VID 4348 or 1A86 and PID 55E0.\n"
            "4. Choose WinUSB (or libusb-win32) and click Install / Replace Driver.\n\n"
            "When done, close Zadig and press Upload.",
        )
        self._set_status("Install driver in Zadig, then Upload")

    def _install_drivers_linux(self) -> None:
        """Install udev rules for CH552 bootloader access."""
        rules = (
            'SUBSYSTEM=="usb", ATTRS{idVendor}=="4348", ATTRS{idProduct}=="55e0", MODE="0666"\n'
            'SUBSYSTEM=="usb", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55e0", MODE="0666"\n'
        )
        rule_path = Path("/etc/udev/rules.d/99-ch55x.rules")
        script = TOOLS / "drivers" / "install_udev.sh"
        self._set_status("Installing udev rules…")
        self._log("Installing udev rules for CH552…")

        pkexec = shutil.which("pkexec")
        manual = (
            "Could not install udev rules (cancelled, no permission, or pkexec missing).\n\n"
            "Run manually:\n"
            "  sudo bash tools/drivers/install_udev.sh"
        )
        if not pkexec:
            self._set_status("udev install needs pkexec")
            self._show_warning("Drivers", manual)
            return
        try:
            if script.is_file():
                rc = subprocess.call([pkexec, "bash", str(script)], timeout=60)
            else:
                tmp = Path(tempfile.gettempdir()) / "99-ch55x.rules"
                tmp.write_text(rules, encoding="utf-8")
                rc = subprocess.call(
                    [
                        pkexec,
                        "bash",
                        "-c",
                        f"cp '{tmp}' '{rule_path}' && udevadm control --reload-rules && udevadm trigger",
                    ],
                    timeout=60,
                )
            if rc == 0:
                self._set_status("Drivers (udev) installed")
                self._show_info(
                    "Drivers",
                    "udev rules installed.\nUnplug and replug the CH552 in BOOT mode.",
                )
            else:
                self._set_status("udev install cancelled/failed")
                self._show_warning("Drivers", manual)
        except Exception as e:
            self._log(str(e))
            self._show_error("Drivers", str(e))


    def install_toolchain(self, then_mark: bool = False) -> None:
        def work() -> None:
            self._set_status("Installing toolchain…")
            self._set_progress(10)
            self._log("Installing arduino-cli + CH55xDuino (network)…")
            rc, out = run_python_script(SETUP_COMPILER, timeout=900)
            if out.strip():
                self._log(out.strip())
            self._log(f"setup exit {rc}")
            self._set_progress(100 if rc == 0 else 0)
            self._post(lambda: self._on_toolchain_done(rc))

        threading.Thread(target=work, daemon=True).start()

    def _on_toolchain_done(self, rc: int) -> None:
        if rc == 0:
            self.cfg["setup_done"] = True
            save_config(self.cfg)
            self._set_status("Toolchain ready")
            messagebox.showinfo("Setup", "Toolchain installed.")
        else:
            self._set_status("Setup failed")
            messagebox.showerror("Setup", "Toolchain install failed. See log.")

    def detect(self) -> None:
        lines = []
        ok_py, msg_py = _bootloader_pyusb()
        lines.append(f"pyusb: {msg_py}")
        if sys.platform == "win32":
            ok_pn, msg_pn = _bootloader_windows_pnp()
            lines.append(f"Windows PnP: {msg_pn}")
        if sys.platform.startswith("linux"):
            ok_lx, msg_lx = _bootloader_linux_sysfs()
            lines.append(f"sysfs: {msg_lx}")
        if sys.platform == "darwin":
            ok_mc, msg_mc = _bootloader_macos_ioreg()
            lines.append(f"IORegistry: {msg_mc}")
        ok, msg = bootloader_present()
        label = f"● BOOT {msg}" if ok else f"○ {msg}"
        self.device_var.set(label)
        self._log("Detect → " + " | ".join(lines))
        if ok:
            self._set_status("● BOOT detected")
        else:
            self._set_status("○ No BOOT device")
            # Real popup only when user explicitly asks DETECT and nothing found
            messagebox.showwarning(
                "Detect",
                "Bootloader not found.\n\n"
                "1. Hold BOOT\n"
                "2. Plug USB / reset\n"
                "3. Install USB access:\n"
                "   Windows: Zadig → PID 55E0 → libusb-win32\n"
                "   Linux:   sudo bash tools/drivers/install_udev.sh\n"
                "   macOS:   brew install libusb\n\n"
                + "\n".join(lines),
            )



    def _on_modified(self, event=None) -> None:
        try:
            self.script.edit_modified(False)
        except Exception:
            pass
        self._schedule_highlight()
        self._schedule_live_check()

    def _undo(self, event=None):
        try:
            self.script.edit_undo()
        except tk.TclError:
            pass
        self._schedule_highlight()
        self._schedule_live_check()
        self._update_runtime()
        return "break"

    def _redo(self, event=None):
        try:
            self.script.edit_redo()
        except tk.TclError:
            pass
        self._schedule_highlight()
        self._schedule_live_check()
        self._update_runtime()
        return "break"

    def _on_script_key(self, event=None) -> None:
        self._update_runtime()
        self._schedule_highlight()
        self._schedule_live_check()
        self._update_tip()

    def _schedule_highlight(self) -> None:
        if self._highlight_job:
            try:
                self.after_cancel(self._highlight_job)
            except Exception:
                pass
        self._highlight_job = self.after(120, self._highlight_all)

    def _schedule_live_check(self) -> None:
        if self._live_job:
            try:
                self.after_cancel(self._live_job)
            except Exception:
                pass
        self._live_job = self.after(400, self._live_check)

    def _highlight_all(self) -> None:
        text = self.script
        for tag in ("kw", "str", "cmt", "num", "err"):
            text.tag_remove(tag, "1.0", tk.END)
        content = text.get("1.0", tk.END)
        for i, line in enumerate(content.splitlines(), start=1):
            stripped = line.lstrip()
            if stripped.upper().startswith("REM"):
                text.tag_add("cmt", f"{i}.0", f"{i}.end")
                continue
            m = re.match(r"^(\s*)(\S+)", line)
            if m:
                start_col = len(m.group(1))
                word = m.group(2)
                if word.upper() in {k.upper() for k in DS_KEYWORDS}:
                    text.tag_add("kw", f"{i}.{start_col}", f"{i}.{start_col + len(word)}")
                if word.upper() in ("STRING", "STRINGLN"):
                    rest = start_col + len(word)
                    text.tag_add("str", f"{i}.{rest}", f"{i}.end")
            for m in re.finditer(r"\b(\d+)\b", line):
                text.tag_add("num", f"{i}.{m.start(1)}", f"{i}.{m.end(1)}")
        # Bracket match at cursor
        self._match_brackets()

    def _match_brackets(self) -> None:
        text = self.script
        text.tag_remove("match", "1.0", tk.END)
        try:
            idx = text.index(tk.INSERT)
        except Exception:
            return
        # check char before cursor
        try:
            prev = text.get(f"{idx}-1c")
        except Exception:
            return
        pairs = {"(": ")", "[": "]", "{": "}"}
        inv = {v: k for k, v in pairs.items()}
        if prev in pairs:
            self._find_match(idx, prev, pairs[prev], +1)
        elif prev in inv:
            self._find_match(idx, prev, inv[prev], -1)

    def _find_match(self, idx: str, opener: str, closer: str, direction: int) -> None:
        text = self.script
        content = text.get("1.0", tk.END)
        # Convert index to offset
        try:
            row, col = map(int, str(text.index(f"{idx}-1c")).split("."))
        except Exception:
            return
        lines = content.splitlines()
        # flatten search
        pos = sum(len(lines[i]) + 1 for i in range(row - 1)) + col
        target_open = opener if direction > 0 else closer
        target_close = closer if direction > 0 else opener
        depth = 0
        if direction > 0:
            for i in range(pos, len(content)):
                c = content[i]
                if c == target_open:
                    depth += 1
                elif c == target_close:
                    depth -= 1
                    if depth == 0:
                        # map i to index
                        self._tag_offset(i)
                        self._tag_offset(pos)
                        return
        else:
            for i in range(pos, -1, -1):
                c = content[i]
                if c == target_open:
                    depth += 1
                elif c == target_close:
                    depth -= 1
                    if depth == 0:
                        self._tag_offset(i)
                        self._tag_offset(pos)
                        return

    def _tag_offset(self, offset: int) -> None:
        text = self.script
        content = text.get("1.0", tk.END)
        row, col, n = 1, 0, 0
        for ch in content:
            if n == offset:
                text.tag_add("match", f"{row}.{col}", f"{row}.{col+1}")
                return
            if ch == "\n":
                row += 1
                col = 0
            else:
                col += 1
            n += 1

    def _after_script_changed(self) -> None:
        self._update_runtime()
        self._highlight_all()
        self._live_check()
        self._update_tip()

    def _live_check(self) -> None:
        src = self.script.get("1.0", tk.END)
        kd, bd = self._delay_values()
        errors, warnings = collect_issues(src, self.layout_var.get(), kd, bd)
        parts = []
        if errors:
            parts.append(f"{len(errors)} error(s)")
        if warnings:
            parts.append(f"{len(warnings)} warning(s)")
        if parts:
            self.live_issues_var.set(", ".join(parts))
            try:
                self._live_label.pack(anchor=tk.W)
            except Exception:
                pass
        else:
            self.live_issues_var.set("")
            try:
                self._live_label.pack_forget()
            except Exception:
                pass
        # underline first error line roughly
        self.script.tag_remove("err", "1.0", tk.END)
        for e in errors[:5]:
            m = re.search(r"Line (\d+)", e)
            if m:
                ln = int(m.group(1))
                self.script.tag_add("err", f"{ln}.0", f"{ln}.end")

    def _update_tip(self) -> None:
        try:
            line = self.script.get("insert linestart", "insert lineend")
        except Exception:
            self.tip_var.set("")
            return
        tip = ""
        for pat, msg in TIPS:
            if re.search(pat, line.strip(), re.I):
                tip = "Tip: " + msg
                break
        self.tip_var.set(tip)

    def _on_tab_complete(self, event=None):
        text = self.script
        try:
            line_start = text.index("insert linestart")
            pos = text.index(tk.INSERT)
            prefix_line = text.get(line_start, pos)
        except Exception:
            return "break"
        word = re.split(r"\s+", prefix_line.strip())[-1] if prefix_line.strip() else ""
        word_u = word.upper()
        matches = [k for k in DS_KEYWORDS if k.upper().startswith(word_u)] if word else list(DS_KEYWORDS[:12])
        # snippet names
        sn = [f"@{k}" for k in SNIPPETS if k.startswith(word.lower()) or not word]
        matches = matches + sn
        if not matches:
            return "break"
        if len(matches) == 1 or (word and matches[0].upper() == word_u):
            self._insert_completion(word, matches[0])
            return "break"
        self._show_ac_list(matches, word)
        return "break"

    def _insert_completion(self, word: str, choice: str) -> None:
        text = self.script
        if choice.startswith("@"):
            key = choice[1:]
            snippet = SNIPPETS.get(key, "")
            if word:
                text.delete(f"insert-{len(word)}c", tk.INSERT)
            text.insert(tk.INSERT, snippet)
            self._after_script_changed()
            return
        if word:
            text.delete(f"insert-{len(word)}c", tk.INSERT)
        text.insert(tk.INSERT, choice if choice.isupper() or choice in DS_KEYWORDS else choice)
        self._after_script_changed()

    def _show_ac_list(self, matches: list, word: str) -> None:
        if self._ac_win and self._ac_win.winfo_exists():
            self._ac_win.destroy()
        t = getattr(self, "_theme", THEMES["dark"])
        win = tk.Toplevel(self)
        win.wm_overrideredirect(True)
        win.configure(bg=t["line"])
        self._ac_win = win
        lb = tk.Listbox(
            win,
            height=min(10, len(matches)),
            font=_mono_font(self, 11),
            bg=t["panel"],
            fg=t["fg"],
            selectbackground=t["accent"],
            selectforeground=t.get("on_accent", "#04140e"),
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=t["line"],
            activestyle="none",
        )
        lb.pack()
        for m in matches[:40]:
            lb.insert(tk.END, m)
        try:
            x, y, _, h = self.script.bbox(tk.INSERT)
            bx = self.script.winfo_rootx() + x
            by = self.script.winfo_rooty() + y + h
            win.geometry(f"+{bx}+{by}")
        except Exception:
            pass

        def choose(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            choice = lb.get(sel[0])
            win.destroy()
            self._insert_completion(word, choice)

        lb.bind("<Double-Button-1>", choose)
        lb.bind("<Return>", choose)
        lb.bind("<Escape>", lambda e: win.destroy())
        lb.focus_set()

    def show_snippets_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)
        for name in SNIPPETS:
            menu.add_command(label=name, command=lambda n=name: self._insert_snippet(n))
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def _insert_snippet(self, name: str) -> None:
        body = SNIPPETS.get(name, "")
        self.script.edit_separator()
        self.script.insert(tk.INSERT, body)
        self.script.edit_separator()
        self._after_script_changed()

    def show_templates_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)
        t = getattr(self, "_theme", THEMES["dark"])
        try:
            menu.configure(bg=t["panel"], fg=t["fg"], activebackground=t["accent"], activeforeground=t.get("on_accent", "#000"))
        except tk.TclError:
            pass
        for name in TEMPLATES:
            menu.add_command(label=name, command=lambda n=name: self.apply_template(n))
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def apply_template(self, name: str) -> None:
        body = TEMPLATES.get(name, DOC_TEMPLATE)
        if self.script.get("1.0", tk.END).strip():
            if not messagebox.askyesno("New template", f"Replace current script with:\n{name}?"):
                return
        self.script.edit_separator()
        self.script.delete("1.0", tk.END)
        self.script.insert("1.0", body)
        self.script.edit_separator()
        self._after_script_changed()
        self._log(f"Template: {name}")

    def new_with_template(self) -> None:
        self.apply_template("Documentation header")

    # ------------------------------------------------------------------
    # Find / Replace / Go to line
    # ------------------------------------------------------------------

    def _find_dialog(self, event=None):
        self._open_find_replace(replace=False)
        return "break"

    def _replace_dialog(self, event=None):
        self._open_find_replace(replace=True)
        return "break"

    def _goto_line_dialog(self, event=None):
        win = tk.Toplevel(self)
        win.title("GO TO LINE")
        win.geometry("280x120")
        win.transient(self)
        win.resizable(False, False)
        t = getattr(self, "_theme", THEMES["dark"])
        win.configure(bg=t["bg"])
        f = ttk.Frame(win, padding=16)
        f.pack(fill=tk.BOTH, expand=True)
        ttk.Label(f, text="LINE NUMBER").pack(anchor=tk.W)
        var = tk.StringVar()
        ent = ttk.Entry(f, textvariable=var, width=12)
        ent.pack(anchor=tk.W, pady=6)
        ent.focus_set()

        def go(_event=None):
            s = var.get().strip()
            if not s.isdigit():
                return
            line = max(1, int(s))
            idx = f"{line}.0"
            self.script.mark_set(tk.INSERT, idx)
            self.script.see(idx)
            self.script.tag_remove("find_hit", "1.0", tk.END)
            self.script.tag_add("find_hit", idx, f"{line}.end")
            self.script.tag_config("find_hit", background=t.get("accent", "#ff1a1a"), foreground=t.get("on_accent", "#000"))
            win.destroy()

        ent.bind("<Return>", go)
        ttk.Button(f, text="GO", style="Accent.TButton", command=go).pack(anchor=tk.E, pady=(8, 0))
        return "break"

    def _open_find_replace(self, replace: bool = False) -> None:
        if getattr(self, "_find_win", None) is not None:
            try:
                if self._find_win.winfo_exists():
                    self._find_win.lift()
                    self._find_win.focus_force()
                    return
            except tk.TclError:
                pass

        win = tk.Toplevel(self)
        self._find_win = win
        win.title("REPLACE" if replace else "FIND")
        win.geometry("420x200" if replace else "420x150")
        win.transient(self)
        win.resizable(False, False)
        t = getattr(self, "_theme", THEMES["dark"])
        win.configure(bg=t["bg"])
        f = ttk.Frame(win, padding=16)
        f.pack(fill=tk.BOTH, expand=True)

        ttk.Label(f, text="Find").grid(row=0, column=0, sticky=tk.W, pady=3)
        find_var = tk.StringVar()
        find_ent = ttk.Entry(f, textvariable=find_var, width=36)
        find_ent.grid(row=0, column=1, columnspan=3, sticky=tk.EW, pady=3, padx=(8, 0))
        find_ent.focus_set()

        repl_var = tk.StringVar()
        if replace:
            ttk.Label(f, text="REPLACE").grid(row=1, column=0, sticky=tk.W, pady=3)
            ttk.Entry(f, textvariable=repl_var, width=36).grid(
                row=1, column=1, columnspan=3, sticky=tk.EW, pady=3, padx=(8, 0)
            )

        case_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="MATCH CASE", variable=case_var).grid(
            row=2 if replace else 1, column=1, sticky=tk.W, pady=(6, 0)
        )

        def _clear_hits():
            self.script.tag_remove("find_hit", "1.0", tk.END)

        def _do_find(from_insert: bool = True, backwards: bool = False) -> bool:
            needle = find_var.get()
            if not needle:
                return False
            _clear_hits()
            start = self.script.index(tk.INSERT) if from_insert else "1.0"
            if not from_insert:
                start = "1.0"
            kwargs = {}
            if not case_var.get():
                # tk search is case-sensitive by default; use nocase
                kwargs["nocase"] = 1
            if backwards:
                pos = self.script.search(needle, start, stopindex="1.0", backwards=True, **kwargs)
            else:
                pos = self.script.search(needle, start, stopindex=tk.END, **kwargs)
            if not pos:
                # wrap
                if backwards:
                    pos = self.script.search(needle, tk.END, stopindex="1.0", backwards=True, **kwargs)
                else:
                    pos = self.script.search(needle, "1.0", stopindex=tk.END, **kwargs)
            if not pos:
                self._set_status("Not found")
                return False
            end = f"{pos}+{len(needle)}c"
            self.script.tag_add("find_hit", pos, end)
            self.script.tag_config(
                "find_hit",
                background=t.get("accent", "#ff1a1a"),
                foreground=t.get("on_accent", "#0a0a0a"),
            )
            self.script.mark_set(tk.INSERT, end if not backwards else pos)
            self.script.see(pos)
            self._set_status(f"Found @ {pos}")
            return True

        def find_next(_e=None):
            # INSERT is already at the end of the current hit (or at the cursor).
            _do_find(from_insert=True)
            return "break"

        def find_prev(_e=None):
            _do_find(from_insert=True, backwards=True)
            return "break"

        def replace_one(_e=None):
            needle = find_var.get()
            if not needle:
                return
            try:
                ranges = self.script.tag_ranges("find_hit")
                if ranges:
                    self.script.edit_separator()
                    self.script.delete(ranges[0], ranges[1])
                    self.script.insert(ranges[0], repl_var.get())
                    self.script.edit_separator()
                    self.script.mark_set(tk.INSERT, ranges[0])
                    self._after_script_changed()
            except Exception:
                pass
            find_next()

        def replace_all(_e=None):
            needle = find_var.get()
            if not needle:
                return
            content = self.script.get("1.0", tk.END)
            replacement = repl_var.get()
            if not case_var.get():
                pattern = re.compile(re.escape(needle), re.IGNORECASE)
                new_content, n = pattern.subn(lambda _m: replacement, content)
            else:
                n = content.count(needle)
                new_content = content.replace(needle, replacement)
            if n:
                self.script.edit_separator()
                self.script.delete("1.0", tk.END)
                self.script.insert("1.0", new_content)
                self.script.edit_separator()
                _clear_hits()
                self._after_script_changed()
                self._set_status(f"Replaced {n} occurrence(s)")
            else:
                self._set_status("Nothing to replace")

        btn_row = 3 if replace else 2
        bf = ttk.Frame(f)
        bf.grid(row=btn_row, column=0, columnspan=4, sticky=tk.E, pady=(12, 0))
        ttk.Button(bf, text="FIND NEXT", command=find_next).pack(side=tk.LEFT, padx=3)
        ttk.Button(bf, text="FIND PREV", command=find_prev).pack(side=tk.LEFT, padx=3)
        if replace:
            ttk.Button(bf, text="REPLACE", command=replace_one).pack(side=tk.LEFT, padx=3)
            ttk.Button(bf, text="REPLACE ALL", style="Accent.TButton", command=replace_all).pack(side=tk.LEFT, padx=3)
        else:
            ttk.Button(bf, text="CLOSE", command=win.destroy).pack(side=tk.LEFT, padx=3)

        find_ent.bind("<Return>", find_next)
        win.bind("<Escape>", lambda e: win.destroy())
        f.columnconfigure(1, weight=1)

    # ------------------------------------------------------------------
    # Export menu
    # ------------------------------------------------------------------

    def show_export_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)
        t = getattr(self, "_theme", THEMES["dark"])
        try:
            menu.configure(bg=t["panel"], fg=t["fg"], activebackground=t["accent"], activeforeground=t.get("on_accent", "#000"))
        except tk.TclError:
            pass
        menu.add_command(label="Full package (.zip: script + .ino + firmware)", command=self.export_zip)
        menu.add_command(label="Firmware only (.hex / .bin)", command=self.export_firmware_only)
        menu.add_command(label="Source zip (script + .ino)", command=self.export_source_zip)
        menu.add_command(label="Save DuckyScript (.txt)", command=self.save_script_txt)
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def save_script_txt(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("DuckyScript", "*.txt"), ("All", "*.*")],
            initialfile="payload.txt",
        )
        if not path:
            return
        try:
            Path(path).write_text(self.script.get("1.0", tk.END), encoding="utf-8")
        except OSError as e:
            self._show_error("Save", f"Could not save script:\n{e}")
            return
        self._log(f"Saved {path}")
        self._set_status("Script saved")

    def export_source_zip(self) -> None:
        dest = filedialog.asksaveasfilename(
            defaultextension=".zip",
            filetypes=[("Zip", "*.zip")],
            initialfile="payload_source.zip",
        )
        if not dest:
            return
        ino, script_src, layout = self._snapshot_ino()
        try:
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("payload.txt", script_src)
                z.writestr("payload/payload.ino", ino)
                z.writestr(
                    "README.txt",
                    f"DuckyCH552 source export\nVersion {APP_VERSION}\nLayout: {layout}\n",
                )
        except OSError as e:
            self._show_error("Export", f"Could not write zip:\n{e}")
            return
        self._log(f"Source zip: {dest}")
        self._set_status(f"● Exported {Path(dest).name}")

    def export_firmware_only(self) -> None:
        if not toolchain_ready():
            messagebox.showwarning("Export", "Install the compiler first (Settings).")
            return
        dest_dir = filedialog.askdirectory(title="Save firmware files to folder")
        if not dest_dir:
            return
        dest_dir = Path(dest_dir)
        ino, _src, _layout = self._snapshot_ino()

        def work() -> None:
            work_dir = None
            ok = False
            try:
                self._set_status("Export compile…")
                self._set_progress(10)
                work_dir = Path(tempfile.mkdtemp(prefix="ch552_exp_"))
                sketch = work_dir / "payload"
                sketch.mkdir()
                (sketch / "payload.ino").write_text(ino, encoding="utf-8")
                if not attach_hid_keyboard_library(sketch):
                    self._log("WARNING: HidKeyboard src not found under arduino-data")
                out = work_dir / "out"
                rc, out_txt = run_python_script(
                    COMPILE_SCRIPT, [str(sketch), "--out", str(out)], timeout=300
                )
                if out_txt.strip():
                    self._log(out_txt.strip())
                if rc != 0:
                    self._set_status("Export compile failed")
                    self._show_error("Export", "Compile failed. See log.")
                    return
                saved = []
                for p in sorted(out.rglob("*")):
                    if p.is_file() and p.suffix.lower() in (".hex", ".bin", ".elf"):
                        target = dest_dir / p.name
                        shutil.copy2(p, target)
                        saved.append(str(target))
                if not saved:
                    self._set_status("Export failed: no firmware produced")
                    self._show_error("Export", "Compile produced no firmware files.")
                    return
                ok = True
                self._set_status("● Firmware exported")
                self._log("Exported: " + ", ".join(saved))
            except Exception as e:
                self._set_status("Export failed")
                self._log(f"Export error: {e}")
                self._show_error("Export", str(e))
            finally:
                if work_dir is not None:
                    shutil.rmtree(work_dir, ignore_errors=True)
                if not ok:
                    self._set_progress(0)

        threading.Thread(target=work, daemon=True).start()

    def export_zip(self) -> None:
        if not toolchain_ready():
            messagebox.showwarning("Export", "Install the compiler first (Settings).")
            return
        dest = filedialog.asksaveasfilename(
            defaultextension=".zip",
            filetypes=[("Zip", "*.zip")],
            initialfile="payload_export.zip",
        )
        if not dest:
            return
        ino, script_src, layout = self._snapshot_ino()

        def work() -> None:
            work_dir = None
            ok = False
            try:
                self._set_status("Export compile…")
                self._set_progress(10)
                work_dir = Path(tempfile.mkdtemp(prefix="ch552_exp_"))
                sketch = work_dir / "payload"
                sketch.mkdir()
                (sketch / "payload.ino").write_text(ino, encoding="utf-8")
                if not attach_hid_keyboard_library(sketch):
                    self._log("WARNING: HidKeyboard src not found under arduino-data")
                out = work_dir / "out"
                rc, out_txt = run_python_script(
                    COMPILE_SCRIPT, [str(sketch), "--out", str(out)], timeout=300
                )
                if out_txt.strip():
                    self._log(out_txt.strip())
                if rc != 0:
                    self._set_status("Export compile failed")
                    self._show_error("Export", "Compile failed. See log.")
                    return
                with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                    z.writestr("payload.txt", script_src)
                    z.writestr("payload/payload.ino", ino)
                    z.writestr(
                        "README.txt",
                        f"DuckyCH552 full export\nVersion {APP_VERSION}\nLayout: {layout}\n"
                        "Flash the .hex/.bin from firmware/ with the device in BOOT mode.\n",
                    )
                    for p in sorted(out.rglob("*")):
                        if p.is_file():
                            z.write(p, arcname=f"firmware/{p.name}")
                ok = True
                self._set_status(f"● Exported {Path(dest).name}")
                self._log(f"Exported {dest}")
            except Exception as e:
                self._set_status("Export failed")
                self._log(f"Export error: {e}")
                self._show_error("Export", str(e))
            finally:
                if work_dir is not None:
                    shutil.rmtree(work_dir, ignore_errors=True)
                if not ok:
                    self._set_progress(0)

        threading.Thread(target=work, daemon=True).start()

    def check_script(self) -> None:
        self._update_runtime()
        src = self.script.get("1.0", tk.END)
        kd, bd = self._delay_values()
        errors, warnings = collect_issues(src, self.layout_var.get(), kd, bd)
        lines = []
        if errors:
            lines.append("Errors:")
            lines.extend(f"  • {e}" for e in errors)
        if warnings:
            lines.append("Warnings:")
            lines.extend(f"  • {w}" for w in warnings)
        if not errors and not warnings:
            self._set_status("● Script OK")
            self._log("Script check: OK")
        else:
            messagebox.showwarning("Script check", "\n".join(lines))

    def open_script(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            self._show_error("Open", f"Could not open file:\n{e}")
            return
        self.script.edit_separator()
        self.script.delete("1.0", tk.END)
        self.script.insert("1.0", content)
        self.script.edit_separator()
        self._after_script_changed()
        self._set_status(f"Opened {Path(path).name}")
        self._log(f"Opened {path}")

    def save_ino(self) -> None:
        ino, _src, _layout = self._snapshot_ino()
        path = filedialog.asksaveasfilename(defaultextension=".ino", filetypes=[("Arduino", "*.ino")])
        if path:
            try:
                Path(path).write_text(ino, encoding="utf-8")
            except OSError as e:
                self._show_error("Save", f"Could not save .ino:\n{e}")
                return
            self._log(f"Saved {path}")
            self._set_status(f"Saved {Path(path).name}")

    def _delay_values(self) -> tuple[int, int]:
        try:
            kd = int(self.key_delay.get())
        except Exception:
            kd = 2
        try:
            bd = int(self.boot_delay.get())
        except Exception:
            bd = 500
        return max(0, min(1000, kd)), max(0, min(10000, bd))

    def _snapshot_ino(self) -> tuple[str, str, str]:
        """Main-thread snapshot of editor state: (ino, script, layout)."""
        src = self.script.get("1.0", tk.END)
        layout = self.layout_var.get()
        kd, bd = self._delay_values()
        ino, warn = convert(src, layout, kd, bd)
        for w in warn:
            self._log("warn: " + w)
        return ino, src, layout

    def _snapshot_build(self) -> tuple[str, str]:
        ino, src, layout = self._snapshot_ino()
        kd, bd = self._delay_values()
        return ino, self._hash_key(f"{src}|{layout}|{kd}|{bd}")

    def _validate_before_build(self) -> bool:
        src = self.script.get("1.0", tk.END)
        kd, bd = self._delay_values()
        errors, warnings = collect_issues(src, self.layout_var.get(), kd, bd)
        if errors:
            messagebox.showerror("Script check", "Fix errors first:\n\n" + "\n".join(errors))
            return False
        if warnings:
            if not messagebox.askyesno(
                "Script warnings",
                "Warnings:\n\n" + "\n".join(warnings) + "\n\nContinue anyway?",
            ):
                return False
        if not toolchain_ready():
            if messagebox.askyesno(
                "Toolchain",
                "Compiler tools are not installed yet.\n\n"
                "Install arduino-cli + CH55xDuino now? (needs internet)",
            ):
                self.install_toolchain()
            return False
        return True

    def _remember_firmware(self, dest: Path, script_hash: str) -> None:
        self._fw_path = dest
        self._fw_script_hash = script_hash

    def _run_compile(self, ino: str, script_hash: str) -> Path | None:
        """Compile the given .ino. Returns firmware path or None. Call from worker thread."""
        work_dir = None
        try:
            self._set_progress(15)
            work_dir = Path(tempfile.mkdtemp(prefix="ch552_up_"))
            sketch = work_dir / "payload"
            sketch.mkdir()
            (sketch / "payload.ino").write_text(ino, encoding="utf-8")
            if not attach_hid_keyboard_library(sketch):
                self._log("WARNING: HidKeyboard src not found under arduino-data – compile may fail")
            else:
                self._log("Attached HidKeyboard library into sketch")
            out = work_dir / "out"
            self._set_status("Compile…")
            self._set_progress(30)
            rc, out_txt = run_python_script(
                COMPILE_SCRIPT, [str(sketch), "--out", str(out)], timeout=300
            )
            if out_txt.strip():
                self._log(out_txt.strip())
            if rc != 0:
                self._set_status("Compile failed")
                self._set_progress(0)
                return None
            bins = sorted(out.rglob("*.bin"))
            hexs = sorted(out.rglob("*.hex"))
            fw = bins[0] if bins else (hexs[0] if hexs else None)
            if fw is None:
                self._log(f"No firmware; files: {[str(p) for p in out.rglob('*')]}")
                self._set_status("No binary")
                self._set_progress(0)
                return None
            # Keep a stable copy so temp cleanup / later flash still works
            keep = TOOLS / "last_build"
            keep.mkdir(parents=True, exist_ok=True)
            dest = keep / fw.name
            shutil.copy2(fw, dest)
            self._post(lambda d=dest, h=script_hash: self._remember_firmware(d, h))
            self._log(f"Firmware ready: {dest}")
            self._set_progress(70)
            return dest
        except Exception as e:
            self._log(f"Compile error: {e}")
            self._set_status("Compile failed")
            self._set_progress(0)
            return None
        finally:
            if work_dir is not None:
                shutil.rmtree(work_dir, ignore_errors=True)

    def _run_flash(self, fw_path: Path) -> bool:
        """Flash given firmware. Call from worker thread. Returns success."""
        self._set_progress(80)
        self._log(f"Flashing {fw_path}")
        ok, msg = bootloader_present()
        if not ok:
            self._log(f"BOOT check: {msg}")
            self._log("Not flashing: put the CH552 in BOOT mode (hold BOOT or magnet while plugging USB), then press Upload.")
            self._set_status("○ Not in BOOT mode")
            self._set_progress(0)
            return False
        self._set_status("Flashing… 80%")
        self._log(f"BOOT ready: {msg}")
        fw_s = str(fw_path)
        if FLASH_SCRIPT.is_file():
            rc2, out2 = run_python_script(FLASH_SCRIPT, [fw_s], timeout=90)
        else:
            rc2, out2 = 1, "flash_firmware.py missing"
        if out2.strip():
            self._log(out2.strip())
        self._set_progress(90)
        self._set_status("Flashing… 90%")
        self._log(f"flash exit {rc2}")
        if rc2 != 0 and FLASHER.is_file():
            self._log("arduino-cli upload failed, trying pyusb flasher")
            self._set_progress(92)
            rc2, out2 = run_python_script(FLASHER, [fw_s], timeout=90)
            if out2.strip():
                self._log(out2.strip())
            self._log(f"pyusb flash exit {rc2}")
        self._set_progress(100 if rc2 == 0 else 0)
        self._set_status("● FLASH OK" if rc2 == 0 else "Flash failed")
        return rc2 == 0


    def show_payload_library(self) -> None:
        """Save and load named payloads."""
        win = tk.Toplevel(self)
        win.title("Payload Library")
        win.geometry("520x420")
        win.transient(self)
        t = getattr(self, "_theme", THEMES["dark"])
        win.configure(bg=t["bg"])
        f = ttk.Frame(win, padding=16)
        f.pack(fill=tk.BOTH, expand=True)

        ttk.Label(f, text="Saved payloads", style="Section.TLabel").pack(anchor=tk.W)
        listbox = tk.Listbox(f, height=12, activestyle="dotbox")
        listbox.pack(fill=tk.BOTH, expand=True, pady=(6, 8))
        listbox.configure(
            bg=t.get("text_bg", "#000"),
            fg=t.get("text_fg", "#fff"),
            selectbackground=t["accent"],
            selectforeground=t.get("on_accent", "#fff"),
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=t.get("line", "#333"),
            font=(tkfont.nametofont("TkDefaultFont").actual("family"),
                  int(tkfont.nametofont("TkDefaultFont").actual("size"))),
        )

        items = load_payload_library()

        def refresh() -> None:
            listbox.delete(0, tk.END)
            for it in items:
                name = it.get("name", "Untitled")
                desc = (it.get("description") or "").strip()
                listbox.insert(tk.END, f"{name}  -  {desc}" if desc else name)

        refresh()

        def load_selected() -> None:
            sel = listbox.curselection()
            if not sel:
                return
            it = items[sel[0]]
            self.script.delete("1.0", tk.END)
            self.script.insert("1.0", it.get("script", ""))
            self._highlight_all()
            self._set_status(f"Loaded: {it.get('name', 'payload')}")
            win.destroy()

        def save_current() -> None:
            dlg = tk.Toplevel(win)
            dlg.title("Save payload")
            dlg.geometry("400x200")
            dlg.transient(win)
            dlg.configure(bg=t["bg"])
            ff = ttk.Frame(dlg, padding=14)
            ff.pack(fill=tk.BOTH, expand=True)
            ttk.Label(ff, text="Name").pack(anchor=tk.W)
            name_var = tk.StringVar(value="My payload")
            ttk.Entry(ff, textvariable=name_var).pack(fill=tk.X, pady=(2, 8))
            ttk.Label(ff, text="Description").pack(anchor=tk.W)
            desc_var = tk.StringVar()
            ttk.Entry(ff, textvariable=desc_var).pack(fill=tk.X, pady=(2, 12))

            def do_save() -> None:
                name = name_var.get().strip() or "Untitled"
                desc = desc_var.get().strip()
                script = self.script.get("1.0", "end-1c")
                items.append({"name": name, "description": desc, "script": script})
                save_payload_library(items)
                refresh()
                dlg.destroy()
                self._set_status(f"Saved: {name}")

            ttk.Button(ff, text="Save", style="Accent.TButton", command=do_save).pack(anchor=tk.E)

        def delete_selected() -> None:
            sel = listbox.curselection()
            if not sel:
                return
            name = items[sel[0]].get("name", "")
            if messagebox.askyesno("Delete", f"Delete “{name}” from library?"):
                items.pop(sel[0])
                save_payload_library(items)
                refresh()

        btnrow = ttk.Frame(f)
        btnrow.pack(fill=tk.X)
        ttk.Button(btnrow, text="Load", style="Accent.TButton", command=load_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btnrow, text="Save current", command=save_current).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btnrow, text="Delete", command=delete_selected).pack(side=tk.LEFT)

        listbox.bind("<Double-Button-1>", lambda e: load_selected())

    def show_shortcuts(self) -> None:
        """Keyboard shortcuts overview."""
        text = (
            "Editor\n"
            "  Ctrl+Z / Ctrl+Y     Undo / Redo\n"
            "  Ctrl+F              Find\n"
            "  Ctrl+H              Replace\n"
            "  Ctrl+G              Go to line\n"
            "  Tab / Ctrl+Space    Autocomplete\n"
            "\n"
            "Files\n"
            "  Drag & drop         Drop a .txt or .ds file into the editor\n"
            "  Open / Save .ino    Toolbar buttons\n"
            "\n"
            "Device\n"
            "  Upload              Compile + flash when in BOOT\n"
            "  Compile             Build firmware only\n"
            "\n"
            "BOOT mode\n"
            "  Hold a magnet against the USB while plugging it in\n"
            "  (or hold the BOOT button if your board has one).\n"
        )
        messagebox.showinfo("Shortcuts", text)

    def _on_drop_files(self, event) -> None:
        """Handle dropped files (tkinterdnd2 style)."""
        try:
            data = event.data
            # data may be {path} or path list
            paths = []
            if data.startswith("{"):
                import re as _re
                paths = _re.findall(r"\{([^}]+)\}", data)
            else:
                paths = data.split()
            for path in paths:
                path = path.strip().strip("{}")
                if path.lower().endswith((".txt", ".ds", ".duck", ".ino")):
                    content = Path(path).read_text(encoding="utf-8", errors="replace")
                    self.script.delete("1.0", tk.END)
                    self.script.insert("1.0", content)
                    self._highlight_all()
                    self._set_status(f"Opened {Path(path).name}")
                    break
        except Exception as e:
            self._log(f"Drop failed: {e}")

    def open_dropped_or_file(self, path: str) -> None:
        """Open a script file path into the editor."""
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
            self.script.delete("1.0", tk.END)
            self.script.insert("1.0", content)
            self._highlight_all()
            self._set_status(f"Opened {Path(path).name}")
        except Exception as e:
            messagebox.showerror("Open", str(e))


    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (getattr(self, "upload_btn", None), getattr(self, "compile_btn", None)):
            if btn is None:
                continue
            try:
                btn.configure(state=state)
            except Exception:
                pass

    def _save_build_settings(self) -> None:
        kd, bd = self._delay_values()
        self.cfg["layout"] = self.layout_var.get()
        self.cfg["key_delay"] = kd
        self.cfg["boot_delay"] = bd
        save_config(self.cfg)

    def compile_only(self) -> None:
        """Compile payload and keep firmware ready for BOOT auto-flash or UPLOAD."""
        if self._busy:
            return
        if not self._validate_before_build():
            return
        ino, script_hash = self._snapshot_build()
        auto_upload = bool(self.auto_upload_var.get())
        self._save_build_settings()
        self._set_busy(True)

        def work() -> None:
            try:
                self._set_status("Compiling…")
                self._set_progress(10)
                fw = self._run_compile(ino, script_hash)
                if fw is None:
                    self._set_status("Compile failed")
                    self._show_error("Compile", "Compile failed. See log.")
                    return
                self._set_progress(100)
                if auto_upload:
                    ok, msg = bootloader_present()
                    self._log(f"BOOT check: {msg}")
                    if ok:
                        self._log("BOOT present, flashing")
                        if self._run_flash(fw):
                            self._set_progress(100)
                            self._set_status("● FLASH OK")
                        else:
                            self._set_progress(0)
                            self._set_status("Flash failed")
                            self._show_error(
                                "Upload",
                                "Flash failed. Is the chip in BOOT mode (magnet on USB while plugging in)? Check drivers. See log.",
                            )
                    else:
                        self._set_progress(100)
                        self._set_status("Compiled, waiting for BOOT")
                        self._log("Compiled, waiting for BOOT (auto-upload armed)")
                else:
                    self._set_status("Compiled, press Upload")
                    self._log("Compiled, press Upload to flash")
            except Exception as e:
                self._log(f"Compile error: {e}")
                self._show_error("Compile", str(e))
            finally:
                self._post(lambda: self._set_busy(False))

        threading.Thread(target=work, daemon=True).start()

    def flash_only(self) -> None:
        """Flash last compiled firmware (no recompile)."""
        if self._busy:
            return
        if not self._firmware_ready():
            self._set_status("No firmware, press Compile first")
            return
        fw = Path(self._fw_path)  # type: ignore[arg-type]
        self._set_busy(True)

        def work() -> None:
            try:
                if self._run_flash(fw):
                    self._set_progress(100)
                    self._set_status("● FLASH OK")
                else:
                    self._set_progress(0)
                    self._set_status("Flash failed")
                    self._show_error(
                        "Upload",
                        "Flash failed. Is the chip in BOOT mode (magnet on USB while plugging in)? Check drivers. See log.",
                    )
            except Exception as e:
                self._log(f"Flash error: {e}")
                self._show_error("Upload", str(e))
            finally:
                self._post(lambda: self._set_busy(False))

        threading.Thread(target=work, daemon=True).start()

    def upload(self) -> None:
        """Compile if needed, then flash. Uses cached firmware when script unchanged."""
        if self._busy:
            return
        if self._firmware_ready():
            self._log("Using precompiled firmware")
            self.flash_only()
            return
        if not self._validate_before_build():
            return
        ino, script_hash = self._snapshot_build()
        self._save_build_settings()
        self._set_busy(True)

        def work() -> None:
            try:
                self._log("Convert → compile → flash")
                self._set_status("Compiling…")
                self._set_progress(10)
                fw = self._run_compile(ino, script_hash)
                if fw is None:
                    self._set_status("Compile failed")
                    self._show_error("Upload", "Compile failed. See log.")
                    return
                ok, msg = bootloader_present()
                self._log(f"BOOT check: {msg}")
                if not ok:
                    self._set_progress(100)
                    self._set_status("Compiled, waiting for BOOT")
                    self._log("Compiled. Put the CH552 in BOOT mode, then press Upload again (or keep auto-upload on).")
                    return
                if self._run_flash(fw):
                    self._set_progress(100)
                    self._set_status("● FLASH OK")
                else:
                    self._set_progress(0)
                    self._set_status("Flash failed")
                    self._show_error(
                        "Upload",
                        "Flash failed. Is the chip in BOOT mode (magnet on USB while plugging in)? Check drivers. See log.",
                    )
            except Exception as e:
                self._log(f"Upload error: {e}")
                self._show_error("Upload", str(e))
            finally:
                self._post(lambda: self._set_busy(False))

        threading.Thread(target=work, daemon=True).start()


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
