import stat

import pytest

from zdm.cookies import CookieJar
from zdm.models import Job, State, ZdmError

TEXT = "# Netscape HTTP Cookie File\n.a.example\tTRUE\t/\tTRUE\t0\tsid\tsecret\n"


@pytest.fixture
def jar(tmp_path):
    return CookieJar(tmp_path / "zdm")


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_only_the_owner_can_read_cookie_files(jar):
    path = jar.save("job1", TEXT)
    assert path.read_text() == TEXT and mode(path) == 0o600 and mode(path.parent) == 0o700


@pytest.mark.parametrize("state", [State.DONE, State.FAILED])
def test_cookies_disappear_when_a_job_ends(jar, state):
    job = Job(source_url="u", uses_login=True, state=state)
    jar.save(job.id, TEXT)
    jar.on_job("updated", job)
    assert jar.path_for(job) is None


def test_cookies_disappear_when_a_job_is_removed_but_not_when_paused(jar):
    job = Job(source_url="u", uses_login=True, state=State.PAUSED)
    path = jar.save(job.id, TEXT)
    jar.on_job("updated", job)
    assert jar.require(job) == str(path)
    jar.on_job("removed", job)
    assert not path.exists()


def test_a_job_whose_cookies_are_gone_asks_for_a_new_click(jar):
    with pytest.raises(ZdmError) as error:
        jar.require(Job(source_url="u", uses_login=True))
    assert error.value.code == "link_expired"
    assert jar.require(Job(source_url="u")) is None


def test_leftovers_are_removed_at_startup(jar):
    paused = Job(source_url="u", uses_login=True, state=State.PAUSED)
    kept, stale = jar.save(paused.id, TEXT), jar.save("old", TEXT)
    jar.sweep([paused])
    assert kept.exists() and not stale.exists()


def test_temporary_cookies_vanish_even_after_an_error(jar):
    with pytest.raises(RuntimeError), jar.temporary(TEXT) as path:
        assert mode(jar.folder / path.rsplit("/", 1)[1]) == 0o600
        raise RuntimeError
    assert list(jar.folder.iterdir()) == []
    with jar.temporary(None) as path:
        assert path is None


def test_cookies_rewritten_by_a_stopping_process_are_deleted_again(jar):
    job = Job(source_url="u", uses_login=True, state=State.DOWNLOADING)
    jar.on_job("removed", job)
    path = jar.save(job.id, TEXT)
    jar.on_job("gone", job)
    assert not path.exists()
