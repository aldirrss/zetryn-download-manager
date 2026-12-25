"""What each job shows, kept apart from GTK so it can be tested."""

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
    "unknown": "Something went wrong. Try updating yt-dlp in Settings",
}
ACTIONS = {
    State.QUEUED: ["pause", "remove"], State.DOWNLOADING: ["pause", "remove"], State.PROCESSING: [],
    State.PAUSED: ["resume", "remove"], State.DONE: ["play", "folder", "remove"],
    State.FAILED: ["retry", "copy", "remove"],
}


def tab(job: Job) -> str:
    return {State.DONE: "done", State.FAILED: "failed"}.get(job.state, "active")


def actions(job: Job) -> list[str]:
    needs_page = job.state == State.FAILED and job.error_code == "link_expired" and job.page_url
    return (["page"] if needs_page else []) + ACTIONS[job.state]


def error_text(code: str) -> str:
    return ERRORS.get(str(code), ERRORS["unknown"])


def size_text(size: float | None) -> str:
    if not size:
        return ""
    megabytes = size / 1024**2
    if megabytes >= 1024:
        return f"{megabytes / 1024:.1f} GB"
    return f"{megabytes:.1f} MB" if megabytes < 10 else f"{megabytes:.0f} MB"


def status(job: Job) -> str:
    percent = f"{job.progress * 100:.0f}%" if job.progress is not None else ""
    parts = {
        State.QUEUED: ["Waiting"],
        State.DOWNLOADING: [percent or "Starting…", f"{size_text(job.speed)}/s" if job.speed else ""],
        State.PROCESSING: ["Finishing…"],
        State.PAUSED: ["Paused", percent],
        State.DONE: ["Done", "No sound" if job.silent else ""],
        State.FAILED: [error_text(job.error_code)],
    }[job.state]
    return " · ".join(part for part in [job.site, *parts] if part)
