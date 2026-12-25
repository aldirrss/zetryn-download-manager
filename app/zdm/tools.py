"""Locations of programs and data. Nothing here relies on the shell profile."""

import os
import re
import subprocess
from pathlib import Path

from .engine import Tools
from .models import ErrorCode, ZdmError

APP_ID = os.environ.get("ZDM_APP_ID", "id.zetryn.DownloadManager")
OBJECT_PATH = "/id/zetryn/DownloadManager"
DATA_DIR = Path(os.environ.get("ZDM_DATA_DIR") or Path.home() / ".local/share/zdm")
ENGINE_PYTHON = DATA_DIR / "engine/bin/python"


def find_program(candidates) -> str | None:
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return str(path)
    return None


def newest_node(versions: Path) -> str | None:
    found = [p for p in versions.glob("v*/bin/node") if os.access(p, os.X_OK)]
    newest = max(found, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.parent.name)], default=None)
    return str(newest) if newest else None


def find_tools() -> Tools:
    """Search on every use, because nvm paths change whenever Node is upgraded."""
    home = Path.home()
    ffmpeg = find_program(p for p in ("/usr/bin/ffmpeg", home / ".local/bin/ffmpeg")
                          if find_program([Path(p).with_name("ffprobe")]))
    if not ffmpeg:
        raise ZdmError(ErrorCode.APP_MISSING, "ffmpeg is not installed")
    if not ENGINE_PYTHON.exists():
        raise ZdmError(ErrorCode.APP_MISSING, "The download engine is not installed; run install.sh")
    node = find_program(["/usr/bin/node", "/usr/local/bin/node", home / ".local/bin/node",
                         newest_node(home / ".nvm/versions/node")])
    return Tools([str(ENGINE_PYTHON), "-m", "yt_dlp"], ffmpeg, node)


def engine_version() -> str:
    try:
        result = subprocess.run([str(ENGINE_PYTHON), "-m", "yt_dlp", "--ignore-config", "--version"],
                                capture_output=True, text=True, timeout=20)
        return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
