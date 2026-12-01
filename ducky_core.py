#!/usr/bin/env python3
"""
DuckyCH552 – paste DuckyScript → Upload to CH552
Layouts, script check, bootloader status, progress, theme, auto-update.
"""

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
from urllib.error import URLError
from urllib.request import Request, urlopen, urlretrieve  # noqa: F401

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

APP_VERSION = "1.1.0"
GITHUB_REPO = "vdztvboven-cpu/DuckyCH552"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ZADIG_URL = "https://zadig.akeo.ie/"

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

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
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


def bootloader_present() -> tuple[bool, str]:
    """Return (found, message). Uses pyusb if available."""
    try:
        import usb.core  # type: ignore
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


def check_for_update() -> tuple[bool, str, str]:
    """
    Returns (update_available, message, release_url).
    Doable via public GitHub API (no token).
    """
    try:
        req = Request(GITHUB_API, headers={"User-Agent": f"DuckyCH552/{APP_VERSION}"})
        with urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        tag = (data.get("tag_name") or "").lstrip("v")
        url = data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"
        if not tag:
            return False, "No release tag found", url
        # Ignore prerelease build-* tags for "latest version"
        if tag.startswith("build-"):
            return False, f"Latest is build tag {tag}", url
        if _version_tuple(tag) > _version_tuple(APP_VERSION):
            return True, f"Update available: v{tag} (you have v{APP_VERSION})", url
        return False, f"Up to date (v{APP_VERSION})", url
    except Exception as e:
        return False, f"Update check failed: {e}", f"https://github.com/{GITHUB_REPO}/releases"


def _version_tuple(s: str) -> tuple:
    parts = []
    for p in re.split(r"[^\d]+", s.strip()):
        if p.isdigit():
            parts.append(int(p))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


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


def _build_azerty() -> dict[str, list]:
    m = _map_letters({"a": "q", "q": "a", "z": "w", "w": "z", "m": ";"})
    for d in "0123456789":
        m[d] = [d, 1]
    for r in [
        ["&", "1", 0], ['"', "3", 0], ["'", "4", 0], ["(", "5", 0], ["!", "8", 0],
        [")", "-", 0], ["-", "=", 0], ["_", "=", 1], ["$", "]", 0], ["*", "]", 1],
        ["%", "'", 1], [",", "m", 0], ["?", "m", 1], [";", ",", 0], [".", ",", 1],
        [":", ".", 0], ["/", ".", 1], ["=", "/", 0], ["+", "/", 1], ["|", "1", 2],
        ["@", "2", 2], ["#", "3", 2], ["^", "6", 2], ["{", "9", 2], ["}", "0", 2],
        ["[", "[", 2], ["]", "]", 2], ["`", "\\", 2], ["~", "/", 2], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_de() -> dict[str, list]:
    # German QWERTZ → US key positions
    m = _map_letters({"y": "z", "z": "y"})
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["ß", "-", 0], ["?", "/", 1], ["ü", "[", 0], ["Ü", "[", 1],
        ["ö", ";", 0], ["Ö", ";", 1], ["ä", "'", 0], ["Ä", "'", 1],
        ["+", "]", 0], ["*", "]", 1], ["#", "\\", 0], ["'", "\\", 1],
        [",", ",", 0], [";", ",", 1], [".", ".", 0], [":", ".", 1],
        ["-", "/", 0], ["_", "/", 1], ["@", "q", 2], ["€", "e", 2],
        [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_uk() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["@", "'", 0], ['"', "'", 1], ["#", "\\", 0], ["~", "\\", 1],
        ["£", "3", 1], ["€", "4", 2], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_es() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["ñ", ";", 0], ["Ñ", ";", 1], ["ç", "'", 0], ["Ç", "'", 1],
        ["@", "2", 2], ["#", "3", 2], ["|", "1", 2], ["€", "e", 2],
        [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_it() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["ò", ";", 0], ["ç", ";", 1], ["à", "'", 0], ["°", "'", 1],
        ["è", "[", 0], ["é", "[", 1], ["ù", "\\", 0], ["§", "\\", 1],
        ["@", "ò", 2], ["#", "à", 2], ["€", "e", 2], [" ", " ", 0],
    ]:
        m[r[0]] = [r[1], r[2]]
    return m


def _build_pt() -> dict[str, list]:
    m = _map_letters()
    for d in "0123456789":
        m[d] = [d, 0]
    for r in [
        ["ç", ";", 0], ["Ç", ";", 1], ["º", "'", 0], ["ª", "'", 1],
        ["@", "2", 2], ["#", "3", 2], ["€", "e", 2], [" ", " ", 0],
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
}

LAYOUT_NAMES = {
    "us": "US QWERTY",
    "az": "Belgian AZERTY",
    "de": "German QWERTZ",
    "uk": "UK QWERTY",
    "es": "Spanish QWERTY",
    "it": "Italian QWERTY",
    "pt": "Portuguese QWERTY",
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
    "CAPSLOCK": "KEY_CAPS_LOCK", "PRINTSCREEN": "KEY_PRINT_SCREEN",
    "SCROLLLOCK": "KEY_SCROLL_LOCK", "PAUSE": "KEY_PAUSE", "INSERT": "KEY_INSERT",
    "HOME": "KEY_HOME", "PAGEUP": "KEY_PAGE_UP", "DELETE": "KEY_DELETE", "DEL": "KEY_DELETE",
    "END": "KEY_END", "PAGEDOWN": "KEY_PAGE_DOWN",
    "RIGHT": "KEY_RIGHT_ARROW", "RIGHTARROW": "KEY_RIGHT_ARROW",
    "LEFT": "KEY_LEFT_ARROW", "LEFTARROW": "KEY_LEFT_ARROW",
    "DOWN": "KEY_DOWN_ARROW", "DOWNARROW": "KEY_DOWN_ARROW",
    "UP": "KEY_UP_ARROW", "UPARROW": "KEY_UP_ARROW", "MENU": "KEY_MENU",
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
            continue
        if cmd in ("STRING", "STRINGLN"):
            if not arg and cmd == "STRING":
                warnings.append(f"Line {n}: empty STRING")
            had_action = True
            continue
        # Key combo line
        parts = line.strip().split()
        if parts and parts[-1].isdigit():
            parts = parts[:-1]
        unknown = []
        for tok in parts:
            u = tok.upper()
            if u in MODS or u in KEYS or re.match(r"^F([1-9]|1[0-2])$", u):
                continue
            if len(tok) == 1 and re.match(r"[a-zA-Z0-9]", tok):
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


def convert(src: str, layout: str = "us", key_delay: int = 2, boot_delay: int = 500):
    mods, keys, warn = [], [], []
    default_delay = 0
    last_count = 0
    table = LAYOUT_TABLES.get(layout)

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
                default_delay = int(arg)
            except ValueError:
                default_delay = 0
            continue

        item_mods, item_keys = [], []
        if cmd == "DELAY":
            try:
                d = int(arg)
            except ValueError:
                d = 0
            while d > 0:
                chunk = min(d, 255)
                item_mods.append(0xFE)
                item_keys.append(hex_byte(chunk))
                d -= chunk
        elif cmd == "REPEAT":
            try:
                count = int(arg) or 1
            except ValueError:
                count = 1
            if last_count == 0:
                warn.append(f"Line {n}: REPEAT has no prior action to repeat")
            else:
                start = len(mods) - last_count
                sm, sk = mods[start:], keys[start:]
                for _ in range(count):
                    mods.extend(sm)
                    keys.extend(sk)
                    if default_delay > 0:
                        mods.append(0xFE)
                        keys.append(hex_byte(min(default_delay, 255)))
            continue
        elif cmd in ("STRING", "STRINGLN"):
            clean = re.sub(r"[^\x20-\x7e]", "", arg)
            for ch in clean:
                if table is not None:
                    a = table.get(ch)
                    if not a:
                        warn.append(f'Line {n}: layout {layout} cannot type "{ch}"')
                        continue
                    mod = 0x02 if a[1] == 1 else (0x40 if a[1] == 2 else 0)
                    k = a[0]
                    k_val = "'\\''" if k == "'" else ("'\\\\'" if k == "\\" else f"'{k}'")
                    item_mods.append(mod)
                    item_keys.append(k_val)
                else:
                    k_val = "'\\''" if ch == "'" else ("'\\\\'" if ch == "\\" else f"'{ch}'")
                    item_mods.append(0)
                    item_keys.append(k_val)
            if cmd == "STRINGLN":
                item_mods.append(0)
                item_keys.append("KEY_RETURN")
        else:
            parts = line.strip().split()
            repeat_count = 1
            if len(parts) > 1 and parts[-1].isdigit():
                try:
                    repeat_count = int(parts[-1]) or 1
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
                elif len(tok) == 1 and re.match(r"[a-zA-Z0-9]", tok):
                    if table is not None and tok in table:
                        combo_key = f"'{table[tok][0]}'"
                        if table[tok][1] == 1:
                            combo_mod |= 0x02
                        if table[tok][1] == 2:
                            combo_mod |= 0x40
                    else:
                        combo_key = f"'{tok.lower()}'"
                        if "A" <= tok <= "Z":
                            combo_mod |= 0x02
                else:
                    warn.append(f'Line {n}: unknown key "{tok}"')
            if combo_key or combo_mod:
                for _ in range(repeat_count):
                    item_mods.append(combo_mod)
                    item_keys.append(combo_key if combo_key else "0")
            else:
                continue

        if item_mods:
            mods.extend(item_mods)
            keys.extend(item_keys)
            last_count = len(item_mods)
            if default_delay > 0:
                mods.append(0xFE)
                keys.append(hex_byte(min(default_delay, 255)))
                last_count += 1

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
}}

void setup() {{
  USBInit();
  delay({boot_delay});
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
    "light": {
        "bg": "#f3f1ec",
        "fg": "#1d2320",
        "panel": "#ffffff",
        "muted": "#5d665f",
        "accent": "#0b6b4f",
        "text_bg": "#ffffff",
        "text_fg": "#1d2320",
        "log_bg": "#0f1a14",
        "log_fg": "#cdeed9",
    },
    "dark": {
        "bg": "#141916",
        "fg": "#e6ece7",
        "panel": "#1c231f",
        "muted": "#9aa69d",
        "accent": "#4cc38f",
        "text_bg": "#0c110e",
        "text_fg": "#e6ece7",
        "log_bg": "#0c110e",
        "log_fg": "#cdeed9",
    },
}


