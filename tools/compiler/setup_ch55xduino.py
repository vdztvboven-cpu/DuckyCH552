#!/usr/bin/env python3
"""
Download arduino-cli into tools/compiler/ and install the CH55xDuino core.
All data stays under this repo (portable).

Usage:
  python setup_ch55xduino.py
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

HERE = Path(__file__).resolve().parent
CLI_DIR = HERE / "arduino-cli"
DATA_DIR = HERE / "arduino-data"  # --config-dir equivalent via env
INDEX_URL = (
    "https://raw.githubusercontent.com/DeqingSun/ch55xduino/ch55xduino/"
    "package_ch55xduino_mcs51_index.json"
)

# Official arduino-cli release naming
# https://github.com/arduino/arduino-cli/releases
CLI_VERSION = "1.2.0"


def cli_asset_name() -> str:
    sysname = platform.system().lower()
    machine = platform.machine().lower()
    if sysname == "windows":
        os_part, ext = "Windows", "zip"
    elif sysname == "darwin":
        os_part, ext = "macOS", "tar.gz"
    else:
        os_part, ext = "Linux", "tar.gz"
    if machine in ("x86_64", "amd64"):
        arch = "64bit"
    elif machine in ("aarch64", "arm64"):
        arch = "ARM64"
    elif machine.startswith("arm"):
        arch = "ARMv7"
    else:
        arch = "64bit"
    return f"arduino-cli_{CLI_VERSION}_{os_part}_{arch}.{ext}"


def ensure_cli() -> Path:
    exe = CLI_DIR / ("arduino-cli.exe" if platform.system() == "Windows" else "arduino-cli")
    if exe.is_file():
        print(f"arduino-cli already present: {exe}")
        return exe

    CLI_DIR.mkdir(parents=True, exist_ok=True)
    name = cli_asset_name()
    url = f"https://github.com/arduino/arduino-cli/releases/download/v{CLI_VERSION}/{name}"
    archive = CLI_DIR / name
    print(f"Downloading {url} ...")
    urlretrieve(url, archive)

    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(CLI_DIR)
    else:
        with tarfile.open(archive, "r:gz") as tf:
            tf.extractall(CLI_DIR)
    archive.unlink(missing_ok=True)

    if not exe.is_file():
        # sometimes nested
        found = list(CLI_DIR.rglob("arduino-cli*"))
        for f in found:
            if f.is_file() and "arduino-cli" in f.name:
                shutil.move(str(f), str(exe))
                break
    if not exe.is_file():
        raise SystemExit(f"arduino-cli binary not found after extract in {CLI_DIR}")
    exe.chmod(exe.stat().st_mode | 0o111)
    print(f"Installed {exe}")
    return exe


def run_cli(exe: Path, *args: str) -> None:
    env = os.environ.copy()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    env["ARDUINO_DIRECTORIES_DATA"] = str(DATA_DIR)
    env["ARDUINO_DIRECTORIES_DOWNLOADS"] = str(DATA_DIR / "staging")
    env["ARDUINO_DIRECTORIES_USER"] = str(DATA_DIR / "user")
    cmd = [str(exe), *args]
    print(">", " ".join(cmd), flush=True)
    kwargs = {}
    if platform.system() == "Windows":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600, **kwargs)
    if r.stdout:
        print(r.stdout, end="" if r.stdout.endswith("\n") else "\n", flush=True)
    if r.stderr:
        print(r.stderr, end="" if r.stderr.endswith("\n") else "\n", flush=True)
    if r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, cmd, r.stdout, r.stderr)


def patch_sdcc_sh() -> None:
    """
    Upstream sdcc.sh uses bash arrays (FILTERED_ARGS=()) which busybox ash
    on Windows cannot parse → "syntax error: unexpected (".
    Overwrite with our ash-compatible patch after every install.
    """
    patch = HERE / "patches" / "sdcc.sh"
    if not patch.is_file():
        print(f"WARNING: missing patch {patch}")
        return
    tools_root = DATA_DIR / "packages" / "CH55xDuino" / "tools" / "MCS51Tools"
    if not tools_root.is_dir():
        print(f"WARNING: MCS51Tools not found at {tools_root}")
        return
    count = 0
    for target in tools_root.glob("*/wrapper/sdcc.sh"):
        shutil.copyfile(patch, target)
        # Never inherit the source file mode: sdcc.sh must stay executable.
        target.chmod(target.stat().st_mode | 0o755)
        print(f"Patched (ash-compatible): {target}")
        count += 1
    if count == 0:
        print("WARNING: no sdcc.sh found to patch under MCS51Tools")


def main() -> None:
    exe = ensure_cli()
    run_cli(exe, "config", "init", "--overwrite")
    run_cli(exe, "config", "add", "board_manager.additional_urls", INDEX_URL)
    run_cli(exe, "core", "update-index")
    print("Installing CH55xDuino:mcs51 (includes SDCC + MCS51Tools) …")
    run_cli(exe, "core", "install", "CH55xDuino:mcs51")
    run_cli(exe, "core", "list")
    patch_sdcc_sh()
    print("\nDone. Compiler tools are under:")
    print(f"  {CLI_DIR}")
    print(f"  {DATA_DIR}")


if __name__ == "__main__":
    main()
