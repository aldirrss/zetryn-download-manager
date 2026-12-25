"""Installs yt-dlp versions side by side, so a bad update never replaces a working one."""

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

PACKAGE = "yt-dlp[default,curl-cffi]"


def engine_python(data_dir: Path) -> Path:
    # Resolved, so a running job keeps loading its own version after an update.
    return (data_dir / "engine").resolve() / "bin/python"


def read_version(python: Path) -> str:
    result = subprocess.run([str(python), "-m", "yt_dlp", "--ignore-config", "--version"],
                            capture_output=True, text=True, timeout=60)
    version = result.stdout.strip()
    if result.returncode != 0 or not version:
        raise RuntimeError("The new engine does not start")
    return version


def build_engine(folder: Path) -> None:
    subprocess.run(["/usr/bin/python3", "-m", "venv", str(folder)], check=True, capture_output=True, timeout=120)
    subprocess.run([str(folder / "bin/python"), "-m", "pip", "install", "--quiet", "--upgrade", PACKAGE],
                   check=True, capture_output=True, timeout=600)


def update(data_dir: Path, build: Callable[[Path], None] = build_engine) -> str:
    """Build a new engine, check that it runs, then switch to it. Returns its version."""
    engines, link = data_dir / "engines", data_dir / "engine"
    engines.mkdir(parents=True, exist_ok=True)
    folder = engines / str(time.time_ns())
    try:
        build(folder)
        version = read_version(folder / "bin/python")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    if link.exists() and not link.is_symlink():
        link.rename(engines / "0")
    previous = link.resolve() if link.is_symlink() else engines / "0"
    temporary = data_dir / "engine.new"
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(folder)
    os.replace(temporary, link)
    for old in engines.iterdir():
        if old not in (folder, previous):
            shutil.rmtree(old, ignore_errors=True)
    return version


if __name__ == "__main__":
    print(update(Path(sys.argv[1])))
