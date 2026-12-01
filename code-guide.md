# Deep-Dive Code Guide: `ducky_ch552.py`

This guide documents how `ducky_ch552.py` is structured internally, how data flows from DuckyScript text to CH552 firmware source code, and which edge cases each module handles.

---

## 1. Environment, Paths & Frozen Execution

### Path Resolution (`ROOT`, `BUNDLE`, `TOOLS`)
The script distinguishes between running directly from source and running inside a frozen bundle (such as PyInstaller):
- **Frozen (`sys.frozen` is truthy):**
  - `ROOT` is the directory containing `sys.executable` (used for persistent user state like `tools/` and `ducky_ch552_config.json`).
  - `BUNDLE` uses `sys._MEIPASS` (falling back to `ROOT`) to locate files packed inside the executable.
- **Unfrozen (standard Python run):**
  - Both `ROOT` and `BUNDLE` resolve to the directory containing `ducky_ch552.py`.
- `TOOLS` (`ROOT / "tools"`) is created on startup (`mkdir(parents=True, exist_ok=True)`).

### Bootstrapping Bundled Helpers (`_ensure_tool_tree()`)
When `BUNDLE_TOOLS` differs from `TOOLS`, `_ensure_tool_tree()` copies expected helper files into `TOOLS`:
- `flasher/ch55x_flash.py`
- `compiler/setup_ch55xduino.py`
- `compiler/compile_sketch.py`
- `compiler/flash_firmware.py`
- `compiler/patches/sdcc.sh`
- `drivers/README.txt`
- `drivers/install_udev.sh`

Existing files are overwritten with `shutil.copy2`, while `OSError` exceptions are caught and ignored so a single unreadable or locked file does not abort startup.

### Toolchain Readiness & Library Injection
- **`toolchain_ready()`:** Verifies two prerequisites before compiling:
  1. The `CH55xDuino` package directory exists under `tools/compiler/arduino-data/packages/CH55xDuino`.
  2. The `arduino-cli` binary exists (`arduino-cli.exe` on `win32`, `arduino-cli` elsewhere).
- **`attach_hid_keyboard_library(sketch)`:** Searches `arduino-data/packages/CH55xDuino/hardware/mcs51` for `HidKeyboard/src` (preferring `*/libraries/Generic_Examples/examples/05.USB/HidKeyboard/src`, then falling back to `**/HidKeyboard/src`). If found, it replaces `<sketch>/src` with a fresh copy of those library source files.

### Running Sub-Scripts (`run_python_script()`)
Helper scripts are executed differently depending on how the app runs:
- **Frozen mode:** Compiles and executes the target `.py` file in-process using `compile()` and `exec()` while temporarily swapping `sys.argv`, prepending the script's parent directory to `sys.path`, capturing `stdout` and `stderr` into an `io.StringIO` buffer, and catching `SystemExit` so exit codes are preserved without terminating the GUI.
- **Normal Python mode:** Invokes `[sys.executable, str(script), *args]` via `subprocess.run(..., capture_output=True, text=True, timeout=timeout)` and concatenates `stdout` and `stderr`.

---

## 2. USB Bootloader Detection & Release Checks

### Bootloader Detection (`bootloader_present()`)
- Attempts to import `usb.core` (`pyusb`). If missing, it returns `(False, "pyusb not available")`.
- Queries `usb.core.find(idVendor=vid, idProduct=0x55E0)` for vendor IDs `0x4348` and `0x1A86` (standard WCH bootloader VIDs paired with PID `0x55E0`).
- Returns `(True, "BOOT ready (VID <XXXX>:55E0)")` on match, `(False, "Not in bootloader")` otherwise, or `(False, "USB: <error>")` if `pyusb` raises an exception.

### Update Checking (`check_for_update()`)
- Sends an HTTP request to `GITHUB_API` (`https://api.github.com/repos/vdztvboven-cpu/DuckyCH552/releases/latest`) with a `DuckyCH552/<APP_VERSION>` `User-Agent` header and an 8-second timeout.
- Strips a leading `v` from `tag_name`.
- Ignores tags starting with `build-` so automated build tags are not treated as semantic releases.
- Parses numeric segments via `_version_tuple()` (padded/truncated to 3 integers) and compares against `_version_tuple(APP_VERSION)`.

---

## 3. DuckyScript Pipeline: Validation, Timing & Code Generation

All three functions process DuckyScript line by line (`src.splitlines()`), stripping leading whitespace, skipping blank lines, and treating lines starting with `REM` (case-insensitive) as comments.

### Static Validation (`validate_script()`)
Returns `(errors, warnings)`:
- **Errors (block valid payloads):**
  - Script has no non-empty, non-`REM` lines.
  - `REPEAT` appears before any actionable command (`had_action` is still `False`).
  - No actionable commands exist at all (e.g., only `REM` and `DEFAULT_DELAY`).
- **Warnings (non-blocking issues):**
  - Non-integer argument on `DEFAULT_DELAY` / `DEFAULTDELAY` or `DELAY`.
  - `DELAY` greater than `10000` ms.
  - Empty `STRING` argument.
  - Unrecognized tokens on a key/combo line (ignoring a trailing all-digit repeat count, known modifiers in `MODS`, known keys in `KEYS`, `F1`–`F12`, and single ASCII alphanumeric characters).

### Timing Estimation (`estimate_runtime_ms()`)
Calculates an approximate execution duration on the target machine after USB enumeration:
- Starts `total` at `boot_delay` (default `500` ms).
- Tracks `default_delay` (updated by `DEFAULT_DELAY` / `DEFAULTDELAY`), `last_action_ms`, and `keystrokes`.
- For `STRING` / `STRINGLN`: filters to printable ASCII (`0x20`–`0x7E`), adds `+1` keystroke for `STRINGLN` (the trailing return), and computes `n * (2 * key_delay) + default_delay` to account for both press and release delays per key (`key_delay` defaults to `2` ms).
- For `REPEAT`: multiplies `last_action_ms` by the repeat count (default `1`).
- For key combos: computes `reps * (2 * key_delay + default_delay)` where `reps` comes from a trailing integer if present.

### Bytecode & Sketch Generation (`convert()`)
`convert(src, layout="us", key_delay=2, boot_delay=500)` compiles commands into two parallel C arrays written into a `.ino` sketch:

1. **Delays (`DELAY` and `DEFAULT_DELAY`):**
   - Because each delay entry in the bytecode table uses an 8-bit chunk (`uint8_t` up to `255` ms), delays longer than `255` ms are split into multiple entries (`min(d, 255)`), each encoded with modifier byte `0xFE` and key byte `0xNN`.
   - When `default_delay > 0` and a `STRING`, `STRINGLN`, or key combo produces items, an extra `0xFE` delay entry (capped at `255` ms) is appended and included in `last_count` so `REPEAT` repeats it too.

2. **Modifiers & Key Combos:**
   - Modifier bitmasks (`MODS`):
     - `0x01`: `CTRL` / `CONTROL`
     - `0x02`: `SHIFT`
     - `0x04`: `ALT`
     - `0x08`: `GUI` / `WINDOWS` / `COMMAND`
     - `0x10`: `RCTRL` / `RIGHTCTRL`
     - `0x20`: `RSHIFT` / `RIGHTSHIFT`
     - `0x40`: `RALT` / `RIGHTALT`
   - A trailing number on a combo line (`GUI r 3` or `TAB 5`) repeats that combo `repeat_count` times.
   - Single uppercase letters (`A`–`Z`) on a non-mapped layout set `SHIFT` (`0x02`) and lowercase the key character.

3. **Keyboard Layouts (`LAYOUT_TABLES`):**
   - `"us"` maps directly to `None` (raw ASCII pass-through).
   - Regional layouts (`"az"`, `"de"`, `"uk"`, `"es"`, `"it"`, `"pt"`) map characters to `[us_key_char, shift_level]` where shift level `1` sets `0x02` (`SHIFT`) and shift level `2` sets `0x40` (`RALT` / AltGr). Characters not present in the selected layout table emit a warning and are skipped in `STRING` mode.

4. **Generated `.ino` Structure:**
   - Enforces `#ifdef USER_USB_RAM` so `ch55xduino` is configured with `USER CODE w/ 148B USB ram`.
   - Stores `PAYLOAD_MODS[]` (`uint8_t`) and `PAYLOAD_KEYS[]` (`uint16_t`) in `__code` (program/flash memory for SDCC).
   - `runPayload()` loops over both arrays: `mod == 0xFE` calls `delay((uint8_t)key)`; otherwise it presses active modifier keys, presses or writes `key`, waits `key_delay` ms, calls `Keyboard_releaseAll()`, and waits `key_delay` ms again.

---

## 4. Configuration, Themes & GUI (`App`)

### Config File (`ducky_ch552_config.json`)
`load_config()` and `save_config()` persist settings as formatted JSON (`indent=2`, UTF-8), falling back safely to `{}` or ignoring write errors if the disk is read-only. Keys read by `App` include:
- `layout` (default `"us"`)
- `key_delay` (default `2`)
- `boot_delay` (default `500`)
- `theme` (default `"cyber"`, validated against `THEMES`)
- `auto_upload` (default `False`)
- `portable` (default `True`)

### Built-in UI Data
- **`THEMES`:** Four color dictionaries (`cyber`, `black`, `crimson`, `light`) defining background/foreground accents, editor/log colors, and syntax/status tones.
- **`DS_KEYWORDS` & `SNIPPETS`:** Autocomplete keywords and short command blocks (`gui-r`, `notepad`, `cmd`, `powershell`, `rickroll`, `save-desktop`, `select-all`, `copy`, `paste`).
- **`TEMPLATES` & `TIPS`:** Ready-made payload starters (including `DOC_TEMPLATE` and a WiFi profile dump skeleton) and regex-based editor hints.

### `App` Initialization Flow
In `App.__init__`, after creating `tk.Tk` state variables and calling `_build()` and `_apply_theme()`, the window schedules four startup callbacks via `self.after(...)`:
- `200 ms`: `_first_launch_check`
- `400 ms`: `_poll_device`
- `600 ms`: `_maybe_tour`
- `1500 ms`: `_maybe_check_update`
