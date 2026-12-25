"""Decides which jobs run. Every method must be called from one thread."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from .files import delete_job_files
from .models import Job, State, ZdmError
from .store import Store

UNFINISHED = {State.QUEUED, State.DOWNLOADING, State.PROCESSING}


def _in_thread(work: Callable) -> None:
    threading.Thread(target=work, daemon=True).start()


class Queue:
    def __init__(self, store: Store, make_download: Callable, *, max_parallel: int, output_root: str,
                 dispatch: Callable, run_async: Callable = _in_thread):
        """dispatch(function, *args) must run the function on the queue's own thread."""
        self._store, self._make_download = store, make_download
        self._max_parallel, self.output_root = max_parallel, output_root
        self._dispatch, self._run_async = dispatch, run_async
        self._listeners: list[Callable] = []
        # A job stays here until its process has really stopped, so it can never run twice.
        self._active: dict[str, object] = {}
        self._jobs = {job.id: job for job in store.all()}
        for job in self._jobs.values():
            if job.state in UNFINISHED:
                job.state, job.speed = State.PAUSED, None
                store.save(job)

    def connect(self, listener: Callable) -> None:
        """listener(event, job), where event is "added", "updated", or "removed"."""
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

    def _same_video(self, wanted: Job) -> list[Job]:
        audio = wanted.format_choice == "audio"
        return [job for job in self._jobs.values()
                if (job.site, job.media_id) == (wanted.site, wanted.media_id)
                and (job.format_choice == "audio") == audio]

    def add(self, job: Job) -> Job:
        """Queue a job, replacing any earlier attempt at the same video."""
        for old in self._same_video(job):
            if old.id in self._active:
                return old
            self.remove(old.id, delete_files=True)
        job.output_root = self.output_root
        self._jobs[job.id] = job
        self._changed(job, "added")
        self._pump()
        return job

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
        # Partial data is useless without its job, and would confuse a later download.
        clean = (lambda: delete_job_files(job)) if delete_files or job.state != State.DONE else (lambda: None)
        if job_id in self._active:
            self._stop(job_id, clean)
        else:
            clean()

    def set_max_parallel(self, count: int) -> None:
        self._max_parallel = count
        self._pump()

    def _stop(self, job_id: str, then: Callable = lambda: None) -> None:
        download = self._active[job_id]

        def work():
            download.stop()
            then()
            self._dispatch(self._stopped, job_id, download)

        self._run_async(work)

    def _stopped(self, job_id: str, download) -> None:
        if self._active.get(job_id) is download:
            del self._active[job_id]
        self._pump()

    def _pump(self) -> None:
        for job in self.jobs():
            if len(self._active) >= self._max_parallel:
                return
            if job.state == State.QUEUED and job.id not in self._active:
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
        self._changed(job)
        download.start()

    def _on_progress(self, job: Job, fraction: float | None, speed: float | None) -> None:
        job.progress, job.speed = fraction, speed
        self._notify("updated", job)

    def _on_processing(self, job: Job) -> None:
        job.state, job.speed = State.PROCESSING, None
        self._changed(job)

    def _on_finished(self, job: Job, path: str) -> None:
        job.state, job.output_path, job.progress, job.speed = State.DONE, path, 1.0, None
        self._ended(job)

    def _on_failed(self, job: Job, error: ZdmError) -> None:
        job.state, job.speed = State.FAILED, None
        job.error_code, job.error_detail = str(error.code), error.detail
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
