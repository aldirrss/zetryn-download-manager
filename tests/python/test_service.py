import threading

import pytest

from zdm.engine import ProbeResult
from zdm.models import State, ZdmError
from zdm.queue import Queue
from zdm.service import Service
from zdm.store import Store

HEADERS = {"Referer": "https://a.example/", "Cookie": "secret=1"}
ENQUEUE = {"url": "https://a.example/v", "page_url": "https://a.example/", "headers": HEADERS, "site": "s",
           "media_id": "1", "title": "T", "thumbnail_url": "", "format": "720", "replace": False}


class Quiet:
    def start(self):
        pass

    def stop(self):
        pass


@pytest.fixture
def bench(tmp_path):
    class Bench:
        queue = Queue(Store(tmp_path / "db"), lambda job, **k: Quiet(), max_parallel=2,
                      output_root=str(tmp_path), dispatch=lambda f, *a: f(*a), run_async=lambda w: w())
        opened, shown = [], []
        result = ProbeResult("https://a.example/v", "s", "1", "T", "", [{"height": 720, "size": 5}])

        saved = {}
        asked = None  # A list when the owner wants to be asked first.

        def ask_first(self, job, heights, add):
            if self.asked is None:
                return False
            self.asked.append((job, heights, add))
            return True

        def probe(self, url, headers, page_url, page_only, cookies):
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

        def ask(self, type_, payload=None, **extra):
            replies, done = [], threading.Event()
            self.service.handle({"v": 1, "id": "7", "type": type_, "payload": payload or {}, **extra},
                                lambda reply: (replies.append(reply), done.set()))
            assert done.wait(5)
            assert replies[0]["id"] == "7" or "v" in extra
            return replies[0]

    bench = Bench()
    bench.service = Service(bench.queue, bench.probe, dispatch=lambda f, *a: f(*a),
                            open_path=lambda path, folder: bench.opened.append((path, folder)),
                            show=lambda: bench.shown.append(1),
                            save_cookies=bench.saved.__setitem__, engine_version=lambda: "2026.1",
                            ask_first=bench.ask_first)
    return bench


def test_ping(bench):
    assert bench.ask("ping")["payload"]["engine_version"] == "2026.1"


def test_probe_reports_formats_and_existing_video(bench):
    probe = {"url": "https://a.example/v", "page_url": "", "headers": {}}
    reply = bench.ask("probe", probe)
    assert reply["ok"] and reply["payload"]["heights"] == [{"height": 720, "size": 5}]
    assert reply["payload"]["existing"] is None
    job_id = bench.ask("enqueue", ENQUEUE)["payload"]["job_id"]
    assert bench.ask("probe", probe)["payload"]["existing"] == {"job_id": job_id, "state": "downloading"}


def test_probe_failure_carries_its_code(bench):
    bench.result = ZdmError("login_required", "sign in")
    reply = bench.ask("probe", {"url": "https://a.example/v", "page_url": "", "headers": {}})
    assert (reply["ok"], reply["error_code"]) == (False, "login_required")


def test_unexpected_failure_still_gets_a_reply(bench):
    bench.result = RuntimeError("bug")
    reply = bench.ask("probe", {"url": "https://a.example/v", "page_url": "", "headers": {}})
    assert (reply["ok"], reply["error_code"]) == (False, "unknown")


def test_enqueue_starts_a_job_and_never_stores_cookies(bench):
    job = bench.queue.get(bench.ask("enqueue", ENQUEUE)["payload"]["job_id"])
    assert (job.state, job.format_choice, job.title) == (State.DOWNLOADING, "720", "T")
    assert job.request_headers == {"Referer": "https://a.example/"}


def test_enqueue_twice_returns_the_same_job(bench):
    first = bench.ask("enqueue", ENQUEUE)["payload"]
    second = bench.ask("enqueue", ENQUEUE)["payload"]
    assert second == {"job_id": first["job_id"], "existing": True}
    assert len(bench.queue.jobs()) == 1


def test_unsafe_link_is_refused_at_enqueue(bench):
    reply = bench.ask("enqueue", {**ENQUEUE, "url": "file:///etc/passwd"})
    assert reply["error_code"] == "unsupported" and bench.queue.jobs() == []


def test_open_needs_a_finished_file(bench, tmp_path):
    job_id = bench.ask("enqueue", ENQUEUE)["payload"]["job_id"]
    assert bench.ask("open", {"job_id": job_id, "target": "file"})["error_code"] == "unavailable"
    file = tmp_path / "x.mp4"
    file.write_text("x")
    bench.queue.get(job_id).output_path = str(file)
    assert bench.ask("open", {"job_id": job_id, "target": "folder"})["ok"]
    assert bench.opened == [(str(file), True)]


def test_show(bench):
    assert bench.ask("show")["ok"] and bench.shown == [1]


@pytest.mark.parametrize("change", [{"v": 2}, {"type": "nope"}])
def test_bad_messages_get_an_error_reply(bench, change):
    message = {"v": 1, "id": "7", "type": "ping", "payload": {}, **change}
    replies = []
    bench.service.handle(message, replies.append)
    assert replies[0]["ok"] is False and replies[0]["id"] == "7"


def test_slow_probe_does_not_block_other_requests(bench, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(bench.service, "_run_probe", lambda *a: release.wait(5) and bench.result)
    replies = []
    bench.service.handle({"v": 1, "id": "slow", "type": "probe",
                          "payload": {"url": "https://a.example/v", "page_url": "", "headers": {}}}, replies.append)
    assert bench.ask("ping")["ok"] and replies == []
    release.set()


def test_cookies_are_kept_apart_from_the_job(bench, tmp_path):
    job_id = bench.ask("enqueue", {**ENQUEUE, "cookies": "TOP-SECRET"})["payload"]["job_id"]
    assert bench.saved == {job_id: "TOP-SECRET"} and bench.queue.get(job_id).uses_login
    assert b"TOP-SECRET" not in b"".join(p.read_bytes() for p in tmp_path.glob("db*"))


def test_jobs_without_login_save_no_cookies(bench):
    job_id = bench.ask("enqueue", ENQUEUE)["payload"]["job_id"]
    assert bench.saved == {} and not bench.queue.get(job_id).uses_login


def test_nothing_is_added_or_saved_until_the_owner_agrees(bench):
    bench.asked = []
    bench.ask("probe", {"url": "https://a.example/v", "page_url": "", "headers": {}})
    reply = bench.ask("enqueue", {**ENQUEUE, "cookies": "C"})
    assert reply["payload"] == {"job_id": "", "existing": False, "asking": True}
    assert bench.queue.jobs() == [] and bench.saved == {}
    (job, heights, add), = bench.asked
    assert job.title == "T" and heights == [{"height": 720, "size": 5}]
    add(False)
    assert bench.queue.jobs() == [job] and job.state == State.PAUSED and bench.saved == {job.id: "C"}


def test_a_video_already_in_the_list_needs_no_question(bench):
    job_id = bench.ask("enqueue", ENQUEUE)["payload"]["job_id"]
    bench.asked = []
    assert bench.ask("enqueue", ENQUEUE)["payload"] == {"job_id": job_id, "existing": True}
    bench.queue.pause(job_id)
    assert bench.ask("enqueue", ENQUEUE)["payload"] == {"job_id": job_id, "existing": False}
    assert bench.asked == []


def test_clicking_again_continues_a_failed_job_with_fresh_login(bench):
    first = bench.ask("enqueue", ENQUEUE)["payload"]["job_id"]
    job = bench.queue.get(first)
    bench.queue.pause(first)
    again = bench.ask("enqueue", {**ENQUEUE, "url": "https://a.example/v?new", "cookies": "C"})["payload"]
    assert again == {"job_id": first, "existing": False}
    assert bench.saved == {first: "C"} and job.source_url.endswith("?new") and job.state == State.DOWNLOADING
