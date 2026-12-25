"""Login cookies. They exist only as private files in memory-backed storage, never in the database or logs."""

import contextlib
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

from .models import ErrorCode, Job, State, ZdmError


class CookieJar:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "zdm"

    def _file(self, name: str) -> Path:
        return self.folder / f"{name}.cookies"

    def save(self, name: str, text: str) -> Path:
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder.chmod(0o700)
        path = self._file(name)
        path.unlink(missing_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
        return path

    def path_for(self, job: Job) -> str | None:
        path = self._file(job.id)
        return str(path) if path.exists() else None

    def require(self, job: Job) -> str | None:
        """Return the job's cookie file. Cookies do not survive a logout, so a new click may be needed."""
        path = self.path_for(job)
        if job.uses_login and not path:
            raise ZdmError(ErrorCode.LINK_EXPIRED, "The login data for this download is gone")
        return path

    @contextlib.contextmanager
    def temporary(self, text: str | None) -> Iterator[str | None]:
        if not text:
            yield None
            return
        path = self.save(uuid.uuid4().hex, text)
        try:
            yield str(path)
        finally:
            path.unlink(missing_ok=True)

    def on_job(self, event: str, job: Job) -> None:
        # yt-dlp writes the file again while stopping, hence the second event.
        if event in ("removed", "gone") or job.state in (State.DONE, State.FAILED):
            self._file(job.id).unlink(missing_ok=True)

    def sweep(self, jobs: list[Job]) -> None:
        """Delete files left behind by a crash."""
        needed = {self._file(job.id) for job in jobs if job.state not in (State.DONE, State.FAILED)}
        for path in self.folder.glob("*.cookies"):
            if path not in needed:
                path.unlink(missing_ok=True)
