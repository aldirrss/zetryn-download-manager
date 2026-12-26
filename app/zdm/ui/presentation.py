"""What the window shows for each job, kept apart from GTK so it can be tested."""

import os
from datetime import datetime, timedelta

from ..models import Job, State

ERRORS = {
    "login_required": "Needs a login or a subscription",
    "drm": "Protected by DRM, cannot be downloaded",
    "region_blocked": "Not available in your region",
    "unavailable": "Video is unavailable or was removed",
    "link_expired": "Link expired. Open its page and click the download button again",
    "network": "Connection problem",
    "disk_full": "Not enough disk space",
    "storage_missing": "Storage drive is not connected",
    "app_missing": "Download engine or ffmpeg is not installed",
    "unsupported": "This site or kind of video is not supported yet",
    "unknown": "Something went wrong. Try updating yt-dlp in Options",
}
# Key, label, icon, and whether it is a part of the category above it.
CATEGORIES = [
    ("all", "All downloads", "folder-symbolic", False),
    ("video", "Video", "video-x-generic-symbolic", True),
    ("audio", "Audio", "audio-x-generic-symbolic", True),
    ("unfinished", "Unfinished", "document-open-recent-symbolic", False),
    ("finished", "Finished", "object-select-symbolic", False),
    ("failed", "Failed", "dialog-warning-symbolic", False),
]
ACTIONS = {
    State.QUEUED: {"stop", "delete"}, State.DOWNLOADING: {"stop", "delete"}, State.PROCESSING: set(),
    State.PAUSED: {"resume", "delete"}, State.DONE: {"open", "folder", "delete"},
    State.FAILED: {"resume", "copy-error", "delete"},
}
SINGLE = {"open", "folder", "page", "copy-error"}


def is_audio(job: Job) -> bool:
    return job.format_choice == "audio"


def in_category(key: str, job: Job) -> bool:
    return {
        "all": True, "video": not is_audio(job), "audio": is_audio(job),
        "unfinished": job.state not in (State.DONE, State.FAILED),
        "finished": job.state == State.DONE, "failed": job.state == State.FAILED,
    }[key]


def actions(jobs: list[Job]) -> set[str]:
    """Return what can be done with the selected jobs. Jobs an action does not fit are skipped by it."""
    possible = set().union(*(ACTIONS[job.state] | ({"page"} if job.page_url else set()) for job in jobs))
    return possible if len(jobs) == 1 else possible - SINGLE


def error_text(code: str) -> str:
    return ERRORS.get(str(code), ERRORS["unknown"])


def name(job: Job) -> str:
    return (job.file_name or job.title or job.source_url) + os.path.splitext(job.output_path)[1]


def quality(job: Job, heights: list[dict]) -> tuple[str, int | None]:
    """Return the chosen quality in words, and its estimated size if the site told it."""
    if is_audio(job):
        return "Audio only", None
    if job.format_choice == "best":
        best = heights[0] if heights else {}
        return (f"Best ({best['height']}p)" if best else "Best"), best.get("size")
    size = next((h["size"] for h in heights if str(h["height"]) == job.format_choice), None)
    return f"{job.format_choice}p", size


def size_text(size: float | None) -> str:
    if not size:
        return ""
    megabytes = size / 1024**2
    if megabytes >= 1024:
        return f"{megabytes / 1024:.1f} GB"
    if megabytes < 1:
        return f"{size / 1024:.0f} KB"
    return f"{megabytes:.1f} MB" if megabytes < 10 else f"{megabytes:.0f} MB"


def speed_text(speed: float | None) -> str:
    return f"{size_text(speed)}/s" if speed else ""


def time_left(job: Job) -> float | None:
    if job.state != State.DOWNLOADING or not (job.speed and job.size and job.progress is not None):
        return None
    return job.size * (1 - job.progress) / job.speed


def time_text(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(1, round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes} min {seconds} s" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def added_text(timestamp: float, now: datetime | None = None) -> str:
    added, now = datetime.fromtimestamp(timestamp), now or datetime.now()
    for label, day in (("Today", now), ("Yesterday", now - timedelta(days=1))):
        if added.date() == day.date():
            return f"{label} {added:%H:%M}"
    return f"{added.day} {added:%b %Y}"


def status(job: Job) -> str:
    percent = f"{job.progress * 100:.0f}%" if job.progress is not None else ""
    return {
        State.QUEUED: "Queued", State.DOWNLOADING: percent or "Starting…", State.PROCESSING: "Finishing…",
        State.PAUSED: f"Paused {percent}".strip(), State.DONE: "Complete, no sound" if job.silent else "Complete",
        State.FAILED: error_text(job.error_code),
    }[job.state]
