"""Small pictures for the window, cached because their links expire."""

import urllib.request
from pathlib import Path

from .engine import check_url
from .models import Job, ZdmError
from .tools import DATA_DIR

MAX_BYTES = 5 * 1024 * 1024
FOLDER = DATA_DIR / "thumbnails"


def fetch(job: Job, folder: Path = FOLDER) -> Path | None:
    """Return the cached picture, downloading it once. Blocks, so call it from a worker thread."""
    path = folder / job.id
    if path.exists():
        return path
    try:
        request = urllib.request.Request(check_url(job.thumbnail_url), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            data = response.read(MAX_BYTES + 1)
    except (OSError, ValueError, ZdmError):
        return None
    if len(data) > MAX_BYTES:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def forget(job: Job, folder: Path = FOLDER) -> None:
    (folder / job.id).unlink(missing_ok=True)
