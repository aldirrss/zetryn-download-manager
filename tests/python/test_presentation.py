from datetime import datetime

import pytest

from zdm.models import ErrorCode, Job, State
from zdm.ui.presentation import (
    CATEGORIES,
    actions,
    added_text,
    error_text,
    in_category,
    name,
    quality,
    size_text,
    status,
    time_left,
    time_text,
)


def job(state, **extra):
    return Job(source_url="https://a.example/v", page_url="https://a.example/", site="tiktok", state=state, **extra)


def test_categories():
    jobs = {"running": job(State.DOWNLOADING), "paused": job(State.PAUSED, format_choice="audio"),
            "done": job(State.DONE), "failed": job(State.FAILED)}
    shown = {key: [n for n, j in jobs.items() if in_category(key, j)] for key, *_ in CATEGORIES}
    assert shown == {"all": ["running", "paused", "done", "failed"], "video": ["running", "done", "failed"],
                     "audio": ["paused"], "unfinished": ["running", "paused"], "finished": ["done"],
                     "failed": ["failed"]}


@pytest.mark.parametrize("state,expected", [
    (State.QUEUED, {"stop", "delete"}), (State.DOWNLOADING, {"stop", "delete"}),
    (State.PROCESSING, set()), (State.PAUSED, {"resume", "delete"}), (State.DONE, {"open", "folder", "delete"}),
    (State.FAILED, {"resume", "copy-error", "delete"}),
])
def test_actions_for_one_job(state, expected):
    assert actions([job(state)]) - {"page"} == expected


def test_actions_for_a_selection():
    assert actions([]) == set()
    mixed = actions([job(State.PAUSED), job(State.DOWNLOADING), job(State.DONE)])
    assert mixed == {"resume", "stop", "delete"}, "opening needs exactly one job"


def test_status_text():
    assert status(job(State.DOWNLOADING, progress=0.684)) == "68%"
    assert status(job(State.DOWNLOADING)) == "Starting…"
    assert status(job(State.QUEUED)) == "Queued"
    assert status(job(State.PAUSED, progress=0.21)) == "Paused 21%"
    assert status(job(State.PAUSED)) == "Paused"
    assert status(job(State.PROCESSING)) == "Finishing…"
    assert status(job(State.DONE)) == "Complete"
    assert status(job(State.DONE, silent=True)) == "Complete, no sound"
    assert status(job(State.FAILED, error_code="drm")) == error_text("drm")


def test_every_error_code_has_its_own_text():
    texts = {error_text(code) for code in ErrorCode}
    assert len(texts) == len(ErrorCode)
    assert error_text("from-a-newer-version") == error_text("unknown")


def test_name_shows_the_real_file_type_once_known():
    assert name(job(State.DOWNLOADING, title="Clip v1.5")) == "Clip v1.5"
    assert name(job(State.DONE, title="Clip v1.5", output_path="/x/Clip v1.5 [1].mp4")) == "Clip v1.5.mp4"
    assert name(job(State.QUEUED)) == "https://a.example/v"
    assert name(job(State.DONE, title="Clip", file_name="Mine", output_path="/x/Mine.mp4")) == "Mine.mp4"


def test_quality_in_words():
    heights = [{"height": 1080, "size": 900}, {"height": 720, "size": 500}]
    assert quality(job(State.QUEUED), heights) == ("Best (1080p)", 900)
    assert quality(job(State.QUEUED), []) == ("Best", None)
    assert quality(job(State.QUEUED, format_choice="720"), heights) == ("720p", 500)
    assert quality(job(State.QUEUED, format_choice="480"), heights) == ("480p", None)
    assert quality(job(State.QUEUED, format_choice="audio"), heights) == ("Audio only", None)


def test_size_text():
    assert [size_text(n) for n in (None, 184_000, 900_000, 13_000_000, 3_000_000_000)] == \
        ["", "180 KB", "879 KB", "12 MB", "2.8 GB"]


def test_time_left():
    running = job(State.DOWNLOADING, size=1000, progress=0.5, speed=50.0)
    assert time_left(running) == 10
    running.speed = None
    assert time_left(running) is None
    assert time_left(job(State.PAUSED, size=1000, progress=0.5, speed=50.0)) is None
    assert [time_text(s) for s in (None, 0.4, 59, 61, 3700)] == ["", "1 s", "59 s", "1 min 1 s", "1 h 1 min"]


def test_added_text():
    now = datetime(2026, 12, 26, 1, 0)
    assert added_text(datetime(2026, 12, 26, 0, 58).timestamp(), now) == "Today 00:58"
    assert added_text(datetime(2026, 12, 25, 22, 5).timestamp(), now) == "Yesterday 22:05"
    assert added_text(datetime(2026, 11, 3, 9, 0).timestamp(), now) == "3 Nov 2026"
