"""Where downloads go, and whether they may go there."""

import contextlib
import hashlib
import os
import re
import shutil
from pathlib import Path

from .models import ErrorCode, Job, ZdmError

MIN_FREE_BYTES = 2 * 1024**3
# Filesystems allow 255 bytes; the rest is room for suffixes added while downloading.
MAX_STEM_BYTES = 200
MAX_ID_CHARS = 64
CATEGORY_FOLDERS = {"video": "videos", "audio": "audio"}
OLD_FOLDER = "Video"  # For jobs from before each one kept its own folder.
BACKUP_FOLDER = ".zdm-old"
PARTIAL = re.compile(r"\.part(-|$)|\.ytdl$|^\.zdm-tmp\."
                     r"|^\.f[\w-]+\.(mp4|m4a|webm|mkv|mka|ts|flv|mp3|ogg|opus|aac)$")
_MEDIA = r"(?:mp4|mkv|webm|m4a|m4v|mov|avi|3gp|flv|ts|mka|mp3|opus|ogg|aac|flac|wav)"
# What ZDM adds to a name. A name typed by the owner has no ID, so files of others may start with it too.
OWN = re.compile(rf"^\.(?:(?:f(?=[\w-]*\d)[\w-]+|temp|zdm-tmp)\.)?{_MEDIA}(?:\.part(?:-.*)?|\.ytdl)?$"
                 r"|^\.info\.json$|^\.[\w-]+\.(?:vtt|srt|ass|ssa|ttml|srv\d|json3|lrc)(?:\.part)?$")


def _clean(text: str) -> str:
    # yt-dlp expands $NAME in output paths, so a title must not contain a real dollar sign.
    text = re.sub(r"[\x00-\x1f\x7f/\\]+", " ", text).replace("$", "＄")
    return re.sub(r"\s+", " ", text).strip(" .")


def _truncate(text: str, max_bytes: int) -> str:
    return text.encode("utf-8", "ignore")[:max_bytes].decode("utf-8", "ignore").rstrip(" .")


def _safe_id(media_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", media_id).strip("-")
    if cleaned == media_id and len(cleaned) <= MAX_ID_CHARS:
        return cleaned
    # The ID was altered, so a digest keeps different videos apart.
    digest = hashlib.sha256(media_id.encode("utf-8", "replace")).hexdigest()[:12]
    return f"{cleaned[:MAX_ID_CHARS - 13]}-{digest}".lstrip("-")


def category(job: Job) -> str:
    return "audio" if job.format_choice == "audio" else job.kind


def _site_folder(job: Job) -> str:
    return re.sub(r"[^a-z0-9.-]+", "-", job.site.lower()).strip(".-")[:60] or "other"


def default_folder(job: Job, root: Path | str) -> Path:
    return Path(root) / CATEGORY_FOLDERS[category(job)] / _site_folder(job)


def default_name(job: Job) -> str:
    suffix = f" [{_safe_id(job.media_id or job.source_url)}]"
    if job.format_choice == "audio":
        suffix = " (audio)" + suffix
    title = _truncate(_clean(job.title), MAX_STEM_BYTES - len(suffix)) or "video"
    return title + suffix


def clean_name(text: str) -> str:
    """Make a name typed by the owner safe to use. Empty when nothing usable is left."""
    return _truncate(_clean(text), MAX_STEM_BYTES)


def safe_output_path(job: Job, root: Path | str) -> Path:
    """Return the output path without its extension."""
    folder = Path(job.folder) if job.folder else Path(root) / OLD_FOLDER / _site_folder(job)
    return folder / (clean_name(job.file_name) or default_name(job))


def mount_point_of(path: Path | str) -> str:
    current = os.path.realpath(path)
    while not os.path.ismount(current):
        current = os.path.dirname(current)
    return current


def free_bytes(path: Path | str) -> int:
    current = Path(path)
    while not current.exists():
        current = current.parent
    return shutil.disk_usage(current).free


def check_storage(root: Path | str, size: int | None, mount_point: str) -> None:
    """Raise if the drive is absent or the download would nearly fill it."""
    if not os.path.ismount(mount_point):
        raise ZdmError(ErrorCode.STORAGE_MISSING, f"{mount_point} is not mounted")
    if free_bytes(root) - (size or 0) < MIN_FREE_BYTES:
        raise ZdmError(ErrorCode.DISK_FULL, f"Less than 2 GB would remain on {mount_point}")


def job_files(job: Job) -> list[Path]:
    """Files under this job's name, finished or not, whoever wrote them."""
    stem = safe_output_path(job, job.output_root)
    root = Path(job.output_root).resolve()
    folder = stem.parent.resolve()
    if not folder.is_relative_to(root) or not folder.is_dir():
        return []
    return [file for file in folder.iterdir()
            if file.name.startswith(stem.name + ".") and (file.is_file() or file.is_symlink())
            and (not job.file_name or OWN.search(file.name[len(stem.name):]))]


def finished_files(job: Job) -> list[Path]:
    """Files under this job's name that are complete, whoever wrote them."""
    skip = len(safe_output_path(job, job.output_root).name)
    return [file for file in job_files(job) if not PARTIAL.search(file.name[skip:])]


def delete_job_files(job: Job) -> None:
    """Delete everything this job wrote, partial data included, but not the files it was to replace."""
    for file in job_files(job):
        if str(file) not in job.replaced_files:
            file.unlink()


def _backup_of(job: Job, path: str) -> Path:
    return Path(path).parent / BACKUP_FOLDER / job.id / Path(path).name


def set_aside_replaced(job: Job) -> None:
    """Move earlier files out of the way, since yt-dlp skips a download whose file exists."""
    for path in job.replaced_files:
        backup = _backup_of(job, path)
        if os.path.exists(path) and not backup.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, backup)


def _remove_backup_folder(job: Job) -> None:
    for folder in {_backup_of(job, path).parent for path in job.replaced_files}:
        for empty in (folder, folder.parent):
            with contextlib.suppress(OSError):  # Another job may still keep files next to it.
                empty.rmdir()


def restore_replaced(job: Job) -> None:
    for path in job.replaced_files:
        backup = _backup_of(job, path)
        if backup.exists():
            os.replace(backup, path)
    _remove_backup_folder(job)


def discard_replaced(job: Job) -> None:
    for path in job.replaced_files:
        _backup_of(job, path).unlink(missing_ok=True)
    _remove_backup_folder(job)
