#!/usr/bin/env python3
"""
DuckyCH552 – simple: paste DuckyScript → Upload
First launch / Settings installs toolchain + drivers helpers.
"""

from __future__ import annotations

import importlib.util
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
from urllib.request import urlretrieve  # noqa: F401 — needed for frozen EXE / helpers

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# Frozen EXE: scripts ship inside the bundle (_MEIPASS), but downloads and
# arduino-data must live next to the EXE (writable).

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
    BUNDLE = Path(getattr(sys, "_MEIPASS", ROOT))
else:
    ROOT = Path(__file__).resolve().parent
    BUNDLE = ROOT

# Read-only tools shipped with the app
BUNDLE_TOOLS = BUNDLE / "tools" if (BUNDLE / "tools").is_dir() else ROOT / "tools"
# Writable tools dir next to EXE / project (compiler installs here)
TOOLS = ROOT / "tools"
TOOLS.mkdir(parents=True, exist_ok=True)

# Ensure flasher / compiler scripts exist under writable TOOLS (copy from bundle once)
def _ensure_tool_tree() -> None:
    """Copy/refresh shipped helper scripts next to the EXE (writable)."""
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
ZADIG_URL = "https://zadig.akeo.ie/"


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
    """Copy ch55xduino HidKeyboard src/ into sketch so #include \"src/userUsbHidKeyboard/...\" works."""
    base = COMPILER_DIR / "arduino-data" / "packages" / "CH55xDuino" / "hardware" / "mcs51"
    candidates = sorted(base.glob("*/libraries/Generic_Examples/examples/05.USB/HidKeyboard/src"))
    if not candidates:
        # alternate path layout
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
    """Run a helper .py. Frozen EXE: exec in-process (never relaunch the GUI)."""
    args = args or []
    if not script.is_file():
        return 1, f"Missing script: {script}"

    # Always prefer in-process when frozen; also works from source if wanted.
    if getattr(sys, "frozen", False):
        buf = io.StringIO()
        old_argv = sys.argv
        rc: int = 0
        try:
            sys.argv = [str(script), *args]
            sys.path.insert(0, str(script.parent))
            code = compile(script.read_text(encoding="utf-8"), str(script), "exec")
            glb = {
                "__name__": "__main__",
                "__file__": str(script),
                "__builtins__": __builtins__,
            }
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


# ---------------------------------------------------------------------------
# Converter (DuckyScript → ch55xduino .ino)
# ---------------------------------------------------------------------------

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
AZ: dict[str, list] = {}


def _build_azerty() -> None:
    s = {"a": "q", "q": "a", "z": "w", "w": "z", "m": ";"}
    for c in "abcdefghijklmnopqrstuvwxyz":
        k = s.get(c, c)
        AZ[c] = [k, 0]
        AZ[c.upper()] = [k, 1]
    for d in "0123456789":
        AZ[d] = [d, 1]
    for r in [
        ["&", "1", 0], ['"', "3", 0], ["'", "4", 0], ["(", "5", 0], ["!", "8", 0],
        [")", "-", 0], ["-", "=", 0], ["_", "=", 1], ["$", "]", 0], ["*", "]", 1],
        ["%", "'", 1], [",", "m", 0], ["?", "m", 1], [";", ",", 0], [".", ",", 1],
        [":", ".", 0], ["/", ".", 1], ["=", "/", 0], ["+", "/", 1], ["|", "1", 2],
        ["@", "2", 2], ["#", "3", 2], ["^", "6", 2], ["{", "9", 2], ["}", "0", 2],
        ["[", "[", 2], ["]", "]", 2], ["`", "\\", 2], ["~", "/", 2], [" ", " ", 0],
    ]:
        AZ[r[0]] = [r[1], r[2]]


_build_azerty()


def hex_byte(n: int) -> str:
    return f"0x{n:02X}"


def convert(src: str, layout: str = "us", key_delay: int = 2, boot_delay: int = 500):
    mods, keys, warn = [], [], []
    default_delay = 0
    last_count = 0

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
                if layout == "az":
                    a = AZ.get(ch)
                    if not a:
                        warn.append(f'Line {n}: AZERTY cannot type "{ch}"')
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
                    if layout == "az" and tok in AZ:
                        combo_key = f"'{AZ[tok][0]}'"
                        if AZ[tok][1] == 1:
                            combo_mod |= 0x02
                        if AZ[tok][1] == 2:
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
    layout_name = "Belgian AZERTY" if layout == "az" else "US QWERTY"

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
# GUI – simple: script + Upload, Settings for install
# ---------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("DuckyCH552")
        self.geometry("820x640")
        self.minsize(640, 480)
        self.cfg = load_config()
        self.layout_var = tk.StringVar(value=self.cfg.get("layout", "us"))
        self.key_delay = tk.IntVar(value=int(self.cfg.get("key_delay", 2)))
        self.boot_delay = tk.IntVar(value=int(self.cfg.get("boot_delay", 500)))
        self.status_var = tk.StringVar(value="Ready")
        self._build()
        self.after(200, self._first_launch_check)

    def _build(self) -> None:
        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.BOTH, expand=True)

        hdr = ttk.Frame(top)
        hdr.pack(fill=tk.X)
        ttk.Label(hdr, text="DuckyCH552", font=("", 16, "bold")).pack(side=tk.LEFT)
        ttk.Button(hdr, text="Settings…", command=self.open_settings).pack(side=tk.RIGHT)

        ttk.Label(top, text="Paste DuckyScript, put CH552 in BOOT mode, press Upload.").pack(
            anchor=tk.W, pady=(8, 4)
        )

        self.script = scrolledtext.ScrolledText(top, height=18, wrap=tk.WORD, font=("Consolas", 11))
        self.script.pack(fill=tk.BOTH, expand=True)
        self.script.insert("1.0", DEFAULT_SCRIPT)

        opts = ttk.Frame(top)
        opts.pack(fill=tk.X, pady=6)
        ttk.Label(opts, text="Layout").pack(side=tk.LEFT)
        ttk.Combobox(
            opts, textvariable=self.layout_var, values=["us", "az"], width=6, state="readonly"
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(opts, text="Key delay ms").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=50, textvariable=self.key_delay, width=5).pack(
            side=tk.LEFT, padx=(4, 12)
        )
        ttk.Label(opts, text="Boot delay ms").pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=0, to=5000, textvariable=self.boot_delay, width=6).pack(
            side=tk.LEFT, padx=(4, 0)
        )

        row = ttk.Frame(top)
        row.pack(fill=tk.X, pady=8)
        self.upload_btn = ttk.Button(row, text="Upload to CH552", command=self.upload)
        self.upload_btn.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(row, text="Save .ino…", command=self.save_ino).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(row, text="Open script…", command=self.open_script).pack(side=tk.LEFT)

        self.log = scrolledtext.ScrolledText(top, height=8, state="disabled", font=("Consolas", 9))
        self.log.pack(fill=tk.BOTH, expand=False, pady=(4, 0))
        ttk.Label(top, textvariable=self.status_var).pack(anchor=tk.W, pady=(4, 0))

    def _log(self, msg: str) -> None:
        def ap() -> None:
            self.log.configure(state="normal")
            self.log.insert(tk.END, msg.rstrip() + "\n")
            self.log.see(tk.END)
            self.log.configure(state="disabled")

        self.after(0, ap)

    def _set_status(self, s: str) -> None:
        self.after(0, lambda: self.status_var.set(s))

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
        win.geometry("420x360")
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

        ttk.Separator(f).pack(fill=tk.X, pady=10)
        ttk.Label(
            f,
            text="Windows drivers: put chip in BOOT, open Zadig,\n"
            "select device VID 4348/1A86 PID 55E0 → libusb-win32.\n\n"
            "Upload = convert → compile → flash.",
            justify=tk.LEFT,
        ).pack(anchor=tk.W)

        ttk.Button(f, text="Close", command=win.destroy).pack(anchor=tk.E, pady=(16, 0))

    def install_toolchain(self, then_mark: bool = False) -> None:
        if not SETUP_COMPILER.is_file():
            messagebox.showerror("Missing", str(SETUP_COMPILER))
            return
        self._set_status("Installing toolchain…")
        self._log("Installing arduino-cli + CH55xDuino (network)…")

        def worker() -> None:
            rc, out = run_python_script(SETUP_COMPILER, [], timeout=900)
            if out.strip():
                self._log(out.strip())
            self._log(f"setup exit {rc}")
            if rc == 0:
                self.cfg["setup_done"] = True
                save_config(self.cfg)
                self._set_status("Toolchain ready")
                self.after(0, lambda: messagebox.showinfo("Setup", "Toolchain installed."))
            else:
                self._set_status("Setup failed")
                self.after(0, lambda: messagebox.showerror("Setup", "Install failed – see log"))

        threading.Thread(target=worker, daemon=True).start()

    def detect(self) -> None:
        self._log("Detecting…")

        def worker() -> None:
            rc, out = run_python_script(FLASHER, ["--detect"], timeout=30)
            if out.strip():
                self._log(out.strip())
            self._log(f"exit {rc}")

        threading.Thread(target=worker, daemon=True).start()

    def _ino_text(self) -> str:
        src = self.script.get("1.0", tk.END)
        ino, warn = convert(
            src,
            layout=self.layout_var.get(),
            key_delay=int(self.key_delay.get()),
            boot_delay=int(self.boot_delay.get()),
        )
        for w in warn:
            self._log("warn: " + w)
        self.cfg["layout"] = self.layout_var.get()
        self.cfg["key_delay"] = int(self.key_delay.get())
        self.cfg["boot_delay"] = int(self.boot_delay.get())
        save_config(self.cfg)
        return ino

    def save_ino(self) -> None:
        ino = self._ino_text()
        path = filedialog.asksaveasfilename(
            defaultextension=".ino", filetypes=[("Arduino", "*.ino"), ("All", "*.*")]
        )
        if path:
            Path(path).write_text(ino, encoding="utf-8")
            self._log(f"Saved {path}")

    def open_script(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if path:
            self.script.delete("1.0", tk.END)
            self.script.insert("1.0", Path(path).read_text(encoding="utf-8", errors="replace"))

    def upload(self) -> None:
        if not toolchain_ready():
            if messagebox.askyesno(
                "Toolchain missing",
                "Compiler not installed. Install now?",
            ):
                self.install_toolchain()
            return

        if not COMPILE_SCRIPT.is_file() or not FLASHER.is_file():
            messagebox.showerror("Missing tools", "tools/compiler or tools/flasher missing")
            return

        ino = self._ino_text()
        work = Path(tempfile.mkdtemp(prefix="ch552_up_"))
        sketch = work / "payload"
        sketch.mkdir()
        (sketch / "payload.ino").write_text(ino, encoding="utf-8")
        if not attach_hid_keyboard_library(sketch):
            self._log("WARNING: HidKeyboard src not found under arduino-data – compile may fail")
        else:
            self._log("Attached HidKeyboard library into sketch")
        out = work / "out"

        self.upload_btn.configure(state="disabled")
        self._set_status("Uploading…")
        self._log("Convert OK → compile → flash")
        self._log("Put CH552 in BOOT mode (hold boot, plug USB / reset).")

        def worker() -> None:
            try:
                rc, out_txt = run_python_script(
                    COMPILE_SCRIPT, [str(sketch), "--out", str(out)], timeout=300
                )
                if out_txt.strip():
                    self._log(out_txt.strip())
                if rc != 0:
                    self._set_status("Compile failed")
                    self.after(
                        0,
                        lambda: messagebox.showerror(
                            "Compile failed", "See log. Settings → Install toolchain?"
                        ),
                    )
                    return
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
                # Prefer arduino-cli upload (bundled ch55x tool) — no pyusb/libusb needed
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
                    self._set_status("Done")
                    self.after(0, lambda: messagebox.showinfo("Upload", "Flashed OK"))
                else:
                    self._set_status("Flash failed")
                    self.after(
                        0,
                        lambda: messagebox.showerror(
                            "Flash failed",
                            "Compile OK, flash failed.\nBOOT mode + Zadig drivers?",
                        ),
                    )
            finally:
                self.after(0, lambda: self.upload_btn.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
