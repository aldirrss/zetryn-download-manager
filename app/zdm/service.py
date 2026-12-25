"""Answers requests from the extension."""

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import asdict

from . import protocol
from .engine import check_url, safe_headers
from .models import ErrorCode, Job, State, ZdmError
from .queue import Queue

log = logging.getLogger(__name__)
APP_VERSION = "0.1.0"


class Service:
    def __init__(self, queue: Queue, probe: Callable, *, dispatch: Callable, open_path: Callable,
                 show: Callable, engine_version: Callable,
                 save_cookies: Callable):
        self._queue, self._run_probe, self._dispatch = queue, probe, dispatch
        self._open_path, self._show_window, self._engine_version = open_path, show, engine_version
        self._save_cookies = save_cookies

    def handle(self, message, reply: Callable) -> None:
        """Handle one message on the queue's thread; reply(dict) is called exactly once."""
        message_id = message.get("id") if isinstance(message, dict) else None
        message_id = message_id if isinstance(message_id, str) else ""
        try:
            protocol.validate(message)
        except protocol.BadMessage as error:
            reply(protocol.failure(message_id, ErrorCode.UNSUPPORTED, str(error)))
            return
        payload = message["payload"]
        if message["type"] in ("probe", "ping"):
            # These wait for other programs, so they must not hold up the window.
            handler = getattr(self, f"_{message['type']}")
            threading.Thread(target=self._answer, args=(handler, payload, message_id, reply), daemon=True).start()
        else:
            self._answer(getattr(self, f"_{message['type']}"), payload, message_id, reply)

    def _answer(self, handler: Callable, payload: dict, message_id: str, reply: Callable) -> None:
        try:
            finish = handler(payload)
            result = protocol.success(message_id, finish if isinstance(finish, dict) else None)
        except ZdmError as error:
            result = protocol.failure(message_id, error.code, error.detail)
        except Exception:
            log.exception("Request failed")
            result = protocol.failure(message_id, ErrorCode.UNKNOWN, "Internal error")
        else:
            if callable(finish):
                self._dispatch(self._answer, lambda _: finish(), payload, message_id, reply)
                return
        self._dispatch(reply, result)

    def _ping(self, payload: dict) -> dict:
        return {"app_version": APP_VERSION, "engine_version": self._engine_version()}

    def _probe(self, payload: dict) -> Callable:
        result = self._run_probe(payload["url"], payload["headers"], payload["page_url"],
                                 payload.get("page_only", False), payload.get("cookies"))
        # The queue belongs to the main thread, so the lookup happens there.
        return lambda: self._describe(result)

    def _describe(self, result) -> dict:
        existing = self._queue.find_existing(Job(result.url, site=result.site, media_id=result.media_id))
        return {**asdict(result),
                "existing": existing and {"job_id": existing.id, "state": str(existing.state)}}

    def _show(self, payload: dict) -> None:
        self._show_window()

    def _enqueue(self, payload: dict) -> dict:
        check_url(payload["url"])
        job = Job(source_url=payload["url"], page_url=payload["page_url"], site=payload["site"],
                  media_id=payload["media_id"], title=payload["title"],
                  thumbnail_url=payload["thumbnail_url"], format_choice=payload["format"],
                  request_headers=safe_headers(payload["headers"]), uses_login=bool(payload.get("cookies")))
        existing = self._queue.find_existing(job)
        if existing and not (payload["replace"] and existing.state == State.DONE):
            return {"job_id": existing.id, "existing": True}
        unfinished = self._queue.find_resumable(job)
        if unfinished:
            if job.uses_login:
                self._save_cookies(unfinished.id, payload["cookies"])
            self._queue.renew(unfinished, job)
            return {"job_id": unfinished.id, "existing": False}
        if job.uses_login:
            self._save_cookies(job.id, payload["cookies"])  # Before add(), which may start the job at once.
        return {"job_id": self._queue.add(job).id, "existing": False}

    def _open(self, payload: dict) -> None:
        job = self._queue.get(payload["job_id"])
        if not job or not job.output_path or not os.path.exists(job.output_path):
            raise ZdmError(ErrorCode.UNAVAILABLE, "The file is no longer there")
        self._open_path(job.output_path, payload["target"] == "folder")
