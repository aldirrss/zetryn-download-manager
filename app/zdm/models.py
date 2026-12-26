"""Data shared by the engine, the queue, and the user interface."""

import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum


class State(StrEnum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    PAUSED = "paused"
    DONE = "done"
    FAILED = "failed"


class ErrorCode(StrEnum):
    LOGIN_REQUIRED = "login_required"
    DRM = "drm"
    REGION_BLOCKED = "region_blocked"
    UNAVAILABLE = "unavailable"
    LINK_EXPIRED = "link_expired"
    NETWORK = "network"
    DISK_FULL = "disk_full"
    STORAGE_MISSING = "storage_missing"
    APP_MISSING = "app_missing"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class ZdmError(Exception):
    """A failure the owner can be told about."""

    def __init__(self, code: ErrorCode, detail: str = ""):
        super().__init__(detail or code.value)
        self.code = code
        self.detail = detail


@dataclass
class Job:
    source_url: str
    page_url: str = ""
    site: str = ""
    media_id: str = ""
    title: str = ""
    thumbnail_url: str = ""
    format_choice: str = "best"
    request_headers: dict[str, str] = field(default_factory=dict)
    kind: str = "video"
    uses_login: bool = False
    state: State = State.QUEUED
    progress: float | None = None
    speed: float | None = None
    size: int = 0
    output_path: str = ""
    # Empty in jobs from before the folder and the name could be chosen.
    folder: str = ""
    file_name: str = ""
    output_root: str = ""
    # The drive that must be present, since the folder setting may change later.
    mount_point: str = ""
    silent: bool = False
    # Earlier files of the same video, kept until this download has succeeded.
    replaced_files: list[str] = field(default_factory=list)
    error_code: str = ""
    error_detail: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
