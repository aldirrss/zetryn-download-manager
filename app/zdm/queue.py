"""Decides which jobs run. Every method must be called from one thread."""

import contextlib
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .files import (
    default_folder,
    delete_job_files,
    discard_replaced,
    finished_files,
    job_files,
    restore_replaced,
    safe_output_path,
    set_aside_replaced,
)
from .models import Job, State, ZdmError
from .store import Store

UNFINISHED = {State.QUEUED, State.DOWNLOADING, State.PROCESSING}


def _in_thread(work: Callable) -> None:
    threading.Thread(target=work, daemon=True).start()


class Queue:
    def __init__(self, store: Store, make_download: Callable, *, max_parallel: int, output_root: str, mount_point: str = "",
                 dispatch: Callable, run_async: Callable = _in_thread, place: Callable = lambda job: None):
        """dispatch(function, *args) must run the function on the queue's own thread.

        place(job) may choose the folder of a new job. Without one it goes to its usual place in output_root.
        """
        self._store, self._make_download, self._place = store, make_download, place
        self._max_parallel, self.output_root, self.mount_point = max_parallel, output_root, mount_point
        self._dispatch, self._run_async = dispatch, run_async
        self._listeners: list[Callable] = []
        # A job stays here until its process has really stopped, so it can never run twice.
        self._active: dict[str, object] = {}
        # Removed jobs whose process is still stopping and whose files are not yet deleted.
        self._leaving: dict[str, Job] = {}
        self._jobs = {job.id: job for job in store.all()}
        for job in self._jobs.values():
            if job.state in UNFINISHED:
                job.state, job.speed = State.PAUSED, None
                store.save(job)
            elif job.state == State.DONE and not job.size:  # Written before sizes were kept.
                with contextlib.suppress(OSError):
                    job.size = os.path.getsize(job.output_path)

    def connect(self, listener: Callable) -> None:
        """listener(event, job), where event is "added", "updated", or "removed".

        "gone" follows "removed" once the process of a running job has ended.
        """
        self._listeners.append(listener)

    def disconnect(self, listener: Callable) -> None:
        self._listeners.remove(listener)

    def jobs(self) -> list[Job]:
        return list(self._jobs.values())

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    @property
    def busy(self) -> bool:
        return bool(self._active)

    def find_existing(self, wanted: Job) -> Job | None:
        """Return a job for the same video that is running, waiting, or still on disk."""
        for job in self._same_video(wanted):
            if job.state in UNFINISHED or (job.state == State.DONE and Path(job.output_path).exists()):
                return job
        return None

    @staticmethod
    def _video_key(job: Job) -> tuple:
        return job.site, job.media_id, job.format_choice == "audio"

    def _same_video(self, wanted: Job) -> list[Job]:
        return [job for job in self._jobs.values() if self._video_key(job) == self._video_key(wanted)]

    def find_resumable(self, wanted: Job) -> Job | None:
        """Return an unfinished job for the same video in the same quality."""
        return next((job for job in self._same_video(wanted) if job.format_choice == wanted.format_choice
                     and job.state in (State.PAUSED, State.FAILED)), None)

    def renew(self, job: Job, fresh: Job) -> None:
        """Continue an unfinished job with a new link and login, keeping its partial data."""
        # The title stays, because the partial files are named after it.
        job.source_url, job.page_url = fresh.source_url, fresh.page_url
        job.request_headers, job.uses_login = fresh.request_headers, fresh.uses_login
        self.resume(job.id)

    def place(self, job: Job) -> None:
        """Decide where a new job is saved, unless its folder was chosen already."""
        if not job.folder:
            self._place(job)
        if not job.folder:
            job.output_root, job.mount_point = self.output_root, self.mount_point
            job.folder = str(default_folder(job, self.output_root))

    def name_taken(self, job: Job) -> bool:
        """Tell whether saving this placed job would touch the files of something else."""
        path, own = safe_output_path(job, job.output_root), set()
        for old in [*self._jobs.values(), *self._leaving.values()]:
            if self._video_key(old) == self._video_key(job):
                own.update(job_files(old))
            elif safe_output_path(old, old.output_root) == path:
                return True
        # The ID in a usual name shows that files under it are of this same video.
        return bool(job.file_name) and not own.issuperset(job_files(job))

    def add(self, job: Job, start: bool = True) -> Job:
        """Queue a job. Earlier unfinished attempts go now; a finished video goes once this one succeeds."""
        self.place(job)
        if not start:
            job.state = State.PAUSED
        for old in self._same_video(job):
            if old.state != State.DONE:
                self.remove(old.id)
        keep = [file for old in [*self._same_video(job), job] for file in finished_files(old)]
        job.replaced_files = sorted({str(file) for file in keep})
        if not self._is_leaving(job):
            delete_job_files(job)  # Partial data without a job may be of another quality.
        self._jobs[job.id] = job
        self._changed(job, "added")
        self._pump()
        return job

    def _is_leaving(self, job: Job) -> bool:
        return any(self._video_key(old) == self._video_key(job) for old in self._leaving.values())

    def pause(self, job_id: str) -> None:
        job = self._jobs.get(job_id)
        if not job or job.state not in (State.QUEUED, State.DOWNLOADING):
            return
        was_running = job.state == State.DOWNLOADING
        job.state, job.speed = State.PAUSED, None
        self._changed(job)
        if was_running:
            self._stop(job_id)

    def pause_all(self) -> None:
        # Waiting jobs first, or each freed slot would start another one.
        for job in sorted(self.jobs(), key=lambda j: j.state != State.QUEUED):
            self.pause(job.id)

    def resume(self, job_id: str) -> None:
        """Continue a paused job or retry a failed one."""
        job = self._jobs.get(job_id)
        if not job or job.state not in (State.PAUSED, State.FAILED):
            return
        job.state, job.error_code, job.error_detail = State.QUEUED, "", ""
        self._changed(job)
        self._pump()

    retry = resume

    def remove(self, job_id: str, delete_files: bool = False) -> None:
        job = self._jobs.pop(job_id, None)
        if not job:
            return
        self._store.delete(job_id)
        self._notify("removed", job)
        clean = self._cleaner(job, delete_files)
        if job_id in self._active:
            self._leaving[job_id] = job
            self._stop(job_id, clean)
        else:
            clean()

    @staticmethod
    def _cleaner(job: Job, delete_files: bool) -> Callable:
        def clean():
            # Partial data is useless without its job, and would confuse a later download.
            if delete_files or job.state != State.DONE:
                delete_job_files(job)
            restore_replaced(job)
        return clean

    def clear_finished(self) -> None:
        """Forget finished jobs. Their files stay."""
        for job in self.jobs():
            if job.state == State.DONE:
                self.remove(job.id)

    def set_max_parallel(self, count: int) -> None:
        self._max_parallel = count
        self._pump()

    def _stop(self, job_id: str, then: Callable = lambda: None) -> None:
        download = self._active[job_id]

        def work():
            try:
                download.stop()
                then()
            finally:
                self._dispatch(self._stopped, job_id, download)

        self._run_async(work)

    def _stopped(self, job_id: str, download) -> None:
        if self._active.get(job_id) is download:
            del self._active[job_id]
        gone = self._leaving.pop(job_id, None)
        self._pump()
        if gone:
            self._notify("gone", gone)
        elif job_id in self._jobs:
            self._notify("updated", self._jobs[job_id])

    def _pump(self) -> None:
        for job in self.jobs():
            if len(self._active) >= self._max_parallel:
                return
            if job.state == State.QUEUED and job.id not in self._active and not self._is_leaving(job):
                self._start(job)

    def _start(self, job: Job) -> None:
        def guarded(handler, valid_states):
            def callback(*args):
                self._dispatch(run, *args)

            def run(*args):
                if self._active.get(job.id) is download and job.state in valid_states:
                    handler(job, *args)
            return callback

        running = {State.DOWNLOADING, State.PROCESSING}
        job.state = State.DOWNLOADING
        download = self._make_download(
            job, on_progress=guarded(self._on_progress, running),
            on_processing=guarded(self._on_processing, running),
            on_finished=guarded(self._on_finished, running),
            on_failed=guarded(self._on_failed, running))
        self._active[job.id] = download
        set_aside_replaced(job)
        self._changed(job)
        download.start()

    def _on_progress(self, job: Job, fraction: float | None, speed: float | None, size: int | None) -> None:
        job.progress, job.speed = fraction, speed
        if size and size != job.size:
            job.size = size
            self._store.save(job)
        self._notify("updated", job)

    def _on_processing(self, job: Job) -> None:
        job.state, job.speed = State.PROCESSING, None
        self._changed(job)

    def _on_finished(self, job: Job, path: str, silent: bool) -> None:
        job.silent = silent
        job.state, job.output_path, job.progress, job.speed = State.DONE, path, 1.0, None
        discard_replaced(job)
        job.replaced_files = []
        for old in self._same_video(job):
            if old is not job and old.state == State.DONE:
                self.remove(old.id)
        self._ended(job)

    def _on_failed(self, job: Job, error: ZdmError) -> None:
        job.state, job.speed = State.FAILED, None
        job.error_code, job.error_detail = str(error.code), error.detail
        restore_replaced(job)
        self._ended(job)

    def _ended(self, job: Job) -> None:
        job.finished_at = time.time()
        del self._active[job.id]
        self._changed(job)
        self._pump()

    def _changed(self, job: Job, event: str = "updated") -> None:
        self._store.save(job)
        self._notify(event, job)

    def _notify(self, event: str, job: Job) -> None:
        for listener in list(self._listeners):
            listener(event, job)
