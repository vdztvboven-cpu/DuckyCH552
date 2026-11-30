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


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"DuckyCH552 v{APP_VERSION}")
        self.geometry("860x700")
        self.minsize(680, 520)
        self.cfg = load_config()
        self.layout_var = tk.StringVar(value=self.cfg.get("layout", "us"))
        self.key_delay = tk.IntVar(value=int(self.cfg.get("key_delay", 2)))
        self.boot_delay = tk.IntVar(value=int(self.cfg.get("boot_delay", 500)))
        self.theme_var = tk.StringVar(value=self.cfg.get("theme", "light"))
        self.status_var = tk.StringVar(value="Ready")
        self.device_var = tk.StringVar(value="Device: …")
        self.progress_var = tk.DoubleVar(value=0)
        self._busy = False
        self._build()
        self._apply_theme(self.theme_var.get())
        self.after(200, self._first_launch_check)
        self.after(400, self._poll_device)
        self.after(1500, self._maybe_check_update)

    def _build(self) -> None:
        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except tk.TclError:
            pass

        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.BOTH, expand=True)
        self._main = top

        hdr = ttk.Frame(top)
        hdr.pack(fill=tk.X)
        ttk.Label(hdr, text="DuckyCH552", font=("", 16, "bold")).pack(side=tk.LEFT)
        ttk.Label(hdr, text=f"v{APP_VERSION}", foreground="#888").pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(hdr, text="Settings…", command=self.open_settings).pack(side=tk.RIGHT)

        ttk.Label(
            top,
            text="Paste DuckyScript → put CH552 in BOOT → Upload.",
        ).pack(anchor=tk.W, pady=(8, 4))

        self.script = scrolledtext.ScrolledText(top, height=16, wrap=tk.WORD, font=("Consolas", 11))
        self.script.pack(fill=tk.BOTH, expand=True)
        self.script.insert("1.0", DEFAULT_SCRIPT)

        opts = ttk.Frame(top)
        opts.pack(fill=tk.X, pady=6)
        ttk.Label(opts, text="Layout").pack(side=tk.LEFT)
        ttk.Combobox(
            opts,
            textvariable=self.layout_var,
            values=list(LAYOUT_NAMES.keys()),
            width=6,
            state="readonly",
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(opts, text="Key delay ms").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=50, textvariable=self.key_delay, width=5).pack(
            side=tk.LEFT, padx=(4, 12)
        )
        ttk.Label(opts, text="Boot delay ms").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=5000, textvariable=self.boot_delay, width=6).pack(
            side=tk.LEFT, padx=(4, 12)
        )
        ttk.Label(opts, textvariable=self.device_var).pack(side=tk.RIGHT)

        row = ttk.Frame(top)
        row.pack(fill=tk.X, pady=6)
        self.upload_btn = ttk.Button(row, text="Upload to CH552", command=self.upload)
        self.upload_btn.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(row, text="Check script", command=self.check_script).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(row, text="Save .ino…", command=self.save_ino).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(row, text="Open script…", command=self.open_script).pack(side=tk.LEFT)

        prog = ttk.Frame(top)
        prog.pack(fill=tk.X, pady=(4, 0))
        self.progress = ttk.Progressbar(prog, variable=self.progress_var, maximum=100)
        self.progress.pack(fill=tk.X, expand=True)

        self.log = scrolledtext.ScrolledText(top, height=8, state="disabled", font=("Consolas", 9))
        self.log.pack(fill=tk.BOTH, expand=False, pady=(6, 0))
        ttk.Label(top, textvariable=self.status_var).pack(anchor=tk.W, pady=(4, 0))

    def _apply_theme(self, name: str) -> None:
        t = THEMES.get(name, THEMES["light"])
        self.configure(bg=t["bg"])
        style = self._style
        style.configure(".", background=t["bg"], foreground=t["fg"])
        style.configure("TFrame", background=t["bg"])
        style.configure("TLabel", background=t["bg"], foreground=t["fg"])
        style.configure("TButton", background=t["panel"], foreground=t["fg"])
        style.configure("TCombobox", fieldbackground=t["text_bg"], foreground=t["text_fg"])
        style.configure("TSpinbox", fieldbackground=t["text_bg"], foreground=t["text_fg"])
        style.configure("TLabelframe", background=t["bg"], foreground=t["fg"])
        style.configure("Horizontal.TProgressbar", background=t["accent"])
        try:
            self.script.configure(bg=t["text_bg"], fg=t["text_fg"], insertbackground=t["text_fg"])
            self.log.configure(bg=t["log_bg"], fg=t["log_fg"], insertbackground=t["log_fg"])
        except Exception:
            pass
        self.theme_var.set(name)
        self.cfg["theme"] = name
        save_config(self.cfg)

    def _log(self, msg: str) -> None:
        def ap() -> None:
            self.log.configure(state="normal")
            self.log.insert(tk.END, msg.rstrip() + "\n")
            self.log.see(tk.END)
            self.log.configure(state="disabled")

        self.after(0, ap)

    def _set_status(self, s: str) -> None:
        self.after(0, lambda: self.status_var.set(s))

    def _set_progress(self, v: float) -> None:
        self.after(0, lambda: self.progress_var.set(v))

    def _poll_device(self) -> None:
        def work() -> None:
            ok, msg = bootloader_present()
            label = f"Device: {msg}"
            color_note = "ready" if ok else "wait"
            self.after(0, lambda: self.device_var.set(label))
            self.after(1500, self._poll_device)

        threading.Thread(target=work, daemon=True).start()

    def _maybe_check_update(self) -> None:
        if self.cfg.get("skip_update_check"):
            return

        def work() -> None:
            available, msg, url = check_for_update()
            self._log(msg)
            if available:
                self.after(
                    0,
                    lambda: self._offer_update(msg, url),
                )

        threading.Thread(target=work, daemon=True).start()

    def _offer_update(self, msg: str, url: str) -> None:
        if messagebox.askyesno("Update available", f"{msg}\n\nOpen releases page?"):
            webbrowser.open(url)

    def _first_launch_check(self) -> None:
        if self.cfg.get("setup_done") and toolchain_ready():
            return
        if not toolchain_ready():
            if messagebox.askyesno(
                "First launch setup",
                "Compiler tools are not installed yet.\n\n"
                "Install arduino-cli + CH55xDuino (SDCC) now?\n"
                "(Needs internet, one-time, ~50–100 MB)",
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
        win.geometry("440x420")
        win.transient(self)
        f = ttk.Frame(win, padding=12)
        f.pack(fill=tk.BOTH, expand=True)

        ttk.Label(f, text="Install / tools", font=("", 11, "bold")).pack(anchor=tk.W)
        ttk.Button(
            f, text="Install compiler (arduino-cli + ch55xduino)", command=self.install_toolchain
        ).pack(fill=tk.X, pady=4)
        ttk.Button(f, text="Open Zadig (Windows USB drivers)", command=lambda: webbrowser.open(ZADIG_URL)).pack(
            fill=tk.X, pady=4
        )
        ttk.Button(f, text="Detect CH552 in BOOT mode", command=self.detect).pack(fill=tk.X, pady=4)
        ttk.Button(f, text="Check for updates", command=self.manual_update_check).pack(fill=tk.X, pady=4)

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(f, text="Theme", font=("", 11, "bold")).pack(anchor=tk.W)
        theme_row = ttk.Frame(f)
        theme_row.pack(fill=tk.X, pady=4)
        ttk.Radiobutton(
            theme_row, text="Light", value="light", variable=self.theme_var,
            command=lambda: self._apply_theme("light"),
        ).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(
            theme_row, text="Dark", value="dark", variable=self.theme_var,
            command=lambda: self._apply_theme("dark"),
        ).pack(side=tk.LEFT)

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(
            f,
            text="Windows: BOOT mode → Zadig → libusb for pyusb fallback.\n"
            "Upload uses arduino-cli / ch55xduino tool first.",
            justify=tk.LEFT,
        ).pack(anchor=tk.W)
        ttk.Label(f, text=f"Version {APP_VERSION} · {GITHUB_REPO}").pack(anchor=tk.W, pady=(12, 0))

    def manual_update_check(self) -> None:
        def work() -> None:
            available, msg, url = check_for_update()
            self._log(msg)
            if available:
                self.after(0, lambda: self._offer_update(msg, url))
            else:
                self.after(0, lambda: messagebox.showinfo("Updates", msg))

        threading.Thread(target=work, daemon=True).start()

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
            if rc == 0:
                self.cfg["setup_done"] = True
                save_config(self.cfg)
                self._set_status("Toolchain ready")
                self.after(0, lambda: messagebox.showinfo("Setup", "Toolchain installed."))
            else:
                self._set_status("Setup failed")
                self.after(0, lambda: messagebox.showerror("Setup", "Toolchain install failed — see log."))

        threading.Thread(target=work, daemon=True).start()

    def detect(self) -> None:
        ok, msg = bootloader_present()
        self.device_var.set(f"Device: {msg}")
        messagebox.showinfo("Detect", msg if ok else msg + "\n\nHold BOOT, plug USB / reset.")

    def check_script(self) -> None:
        src = self.script.get("1.0", tk.END)
        errors, warnings = validate_script(src)
        _, conv_warn = convert(
            src, self.layout_var.get(), int(self.key_delay.get()), int(self.boot_delay.get())
        )
        warnings = warnings + [w for w in conv_warn if w not in warnings]
        lines = []
        if errors:
            lines.append("Errors:")
            lines.extend(f"  • {e}" for e in errors)
        if warnings:
            lines.append("Warnings:")
            lines.extend(f"  • {w}" for w in warnings)
        if not errors and not warnings:
            messagebox.showinfo("Script check", "Looks good.")
        else:
            messagebox.showwarning("Script check", "\n".join(lines))

    def open_script(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        self.script.delete("1.0", tk.END)
        self.script.insert("1.0", Path(path).read_text(encoding="utf-8", errors="replace"))

    def save_ino(self) -> None:
        src = self.script.get("1.0", tk.END)
        ino, warn = convert(
            src, self.layout_var.get(), int(self.key_delay.get()), int(self.boot_delay.get())
        )
        for w in warn:
            self._log("warn: " + w)
        path = filedialog.asksaveasfilename(defaultextension=".ino", filetypes=[("Arduino", "*.ino")])
        if path:
            Path(path).write_text(ino, encoding="utf-8")
            self._log(f"Saved {path}")

    def _ino_text(self) -> str:
        src = self.script.get("1.0", tk.END)
        ino, warn = convert(
            src, self.layout_var.get(), int(self.key_delay.get()), int(self.boot_delay.get())
        )
        for w in warn:
            self._log("warn: " + w)
        return ino

    def upload(self) -> None:
        if self._busy:
            return
        src = self.script.get("1.0", tk.END)
        errors, warnings = validate_script(src)
        if errors:
            messagebox.showerror("Script check", "Fix errors before upload:\n\n" + "\n".join(errors))
            return
        if warnings:
            if not messagebox.askyesno(
                "Script warnings",
                "Warnings:\n\n" + "\n".join(warnings) + "\n\nContinue anyway?",
            ):
                return
        if not toolchain_ready():
            messagebox.showwarning("Toolchain", "Install the compiler first (Settings).")
            return

        self._busy = True
        self.upload_btn.configure(state="disabled")
        self.cfg["layout"] = self.layout_var.get()
        self.cfg["key_delay"] = int(self.key_delay.get())
        self.cfg["boot_delay"] = int(self.boot_delay.get())
        save_config(self.cfg)

        def work() -> None:
            try:
                self._set_progress(5)
                self._set_status("Convert…")
                ino = self._ino_text()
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
                self._log("Convert OK → compile → flash")
                self._log("Put CH552 in BOOT mode (hold boot, plug USB / reset).")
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
                    self.after(0, lambda: messagebox.showerror("Upload", "Compile failed — see log."))
                    return
                self._set_progress(70)
                bins = list(out.rglob("*.bin"))
                hexs = list(out.rglob("*.hex"))
                fw = bins[0] if bins else (hexs[0] if hexs else None)
                if fw is None:
                    self._log(f"No firmware; files: {list(out.rglob('*'))}")
                    self._set_status("No binary")
                    self.after(0, lambda: messagebox.showerror("Upload", "No .bin/.hex produced"))
                    return
                fw_path = str(fw)
                self._log(f"Firmware {fw_path}")
                self._set_status("Flash…")
                self._set_progress(80)
                if FLASH_SCRIPT.is_file():
                    rc2, out2 = run_python_script(FLASH_SCRIPT, [fw_path], timeout=120)
                else:
                    rc2, out2 = 1, "flash_firmware.py missing"
                if out2.strip():
                    self._log(out2.strip())
                self._log(f"flash exit {rc2}")
                if rc2 != 0 and FLASHER.is_file():
                    self._log("arduino-cli upload failed — trying pyusb flasher…")
                    rc2, out2 = run_python_script(FLASHER, [fw_path], timeout=120)
                    if out2.strip():
                        self._log(out2.strip())
                    self._log(f"pyusb flash exit {rc2}")
                if rc2 == 0:
                    self._set_progress(100)
                    self._set_status("Done")
                    self.after(0, lambda: messagebox.showinfo("Upload", "Flash completed."))
                else:
                    self._set_progress(0)
                    self._set_status("Flash failed")
                    self.after(
                        0,
                        lambda: messagebox.showerror(
                            "Upload",
                            "Flash failed — chip in BOOT? Drivers OK? See log.",
                        ),
                    )
            finally:
                self._busy = False
                self.after(0, lambda: self.upload_btn.configure(state="normal"))

        threading.Thread(target=work, daemon=True).start()


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
