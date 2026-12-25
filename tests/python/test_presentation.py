import pytest

from zdm.models import ErrorCode, Job, State
from zdm.ui.presentation import actions, error_text, size_text, status, tab


def job(state, **extra):
    return Job(source_url="https://a.example/v", page_url="https://a.example/", site="tiktok", state=state, **extra)


@pytest.mark.parametrize("state,name", [
    (State.QUEUED, "active"), (State.DOWNLOADING, "active"), (State.PROCESSING, "active"),
    (State.PAUSED, "active"), (State.DONE, "done"), (State.FAILED, "failed"),
])
def test_tab(state, name):
    assert tab(job(state)) == name


@pytest.mark.parametrize("state,expected", [
    (State.QUEUED, ["pause", "remove"]), (State.DOWNLOADING, ["pause", "remove"]),
    (State.PROCESSING, []), (State.PAUSED, ["resume", "remove"]), (State.DONE, ["play", "folder", "remove"]),
    (State.FAILED, ["retry", "copy", "remove"]),
])
def test_actions(state, expected):
    assert actions(job(state)) == expected


def test_expired_link_needs_the_page_again():
    assert actions(job(State.FAILED, error_code="link_expired")) == ["page", "retry", "copy", "remove"]


def test_status_text():
    assert status(job(State.DOWNLOADING, progress=0.684, speed=4_400_000)) == "tiktok · 68% · 4,2 MB/dtk"
    assert status(job(State.DOWNLOADING)) == "tiktok · Memulai…"
    assert status(job(State.PAUSED, progress=0.21)) == "tiktok · Dijeda · 21%"
    assert status(job(State.PROCESSING)) == "tiktok · Menyelesaikan…"
    assert status(job(State.FAILED, error_code="drm")) == f"tiktok · {error_text('drm')}"


def test_every_error_code_has_its_own_text():
    texts = {error_text(code) for code in ErrorCode}
    assert len(texts) == len(ErrorCode)
    assert error_text("from-a-newer-version") == error_text("unknown")


def test_size_text():
    assert [size_text(n) for n in (None, 900_000, 13_000_000, 3_000_000_000)] == ["", "0,9 MB", "12 MB", "2,8 GB"]


def test_video_without_sound_says_so():
    assert status(job(State.DONE)) == "tiktok · Selesai"
    assert status(job(State.DONE, silent=True)) == "tiktok · Selesai · Tanpa suara"
