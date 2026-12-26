import sqlite3

import pytest

from zdm.files import safe_output_path
from zdm.models import Job, State, ZdmError
from zdm.queue import Queue
from zdm.store import Store


class FakeDownload:
    def __init__(self, job, callbacks):
        self.job, self.callbacks, self.running = job, callbacks, False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def finish(self, path="/x.mp4", silent=False):
        self.running = False
        self.callbacks["on_finished"](path, silent)

    def fail(self, code="network"):
        self.running = False
        self.callbacks["on_failed"](ZdmError(code, "why"))


class Bench:
    def __init__(self, tmp_path, parallel=2):
        self.db, self.root, self.downloads, self.deferred = tmp_path / "zdm.db", tmp_path / "ZDM", [], None
        self.parallel = parallel
        self.open()

    def open(self):
        self.queue = Queue(Store(self.db), self.make, max_parallel=self.parallel, output_root=str(self.root),
                           dispatch=lambda f, *a: f(*a), run_async=self.run_async, mount_point="/old")

    def run_async(self, work):
        if self.deferred is None:
            work()
        else:
            self.deferred.append(work)

    def make(self, job, **callbacks):
        download = FakeDownload(job, callbacks)
        self.downloads.append(download)
        return download

    def add(self, name, **extra):
        return self.queue.add(Job(source_url=f"https://e.com/{name}", site="s", media_id=name, title=name, **extra))

    def running(self):
        return [d.job.media_id for d in self.downloads if d.running]


@pytest.fixture
def bench(tmp_path):
    return Bench(tmp_path)


def test_limit_is_respected_and_next_job_starts(bench):
    for name in "abcd":
        bench.add(name)
    assert bench.running() == ["a", "b"]
    bench.downloads[0].finish()
    assert bench.running() == ["b", "c"]
    bench.downloads[1].fail()
    assert bench.running() == ["c", "d"]


def test_raising_the_limit_starts_waiting_jobs(bench):
    for name in "abcd":
        bench.add(name)
    bench.queue.set_max_parallel(4)
    assert bench.running() == list("abcd")


def test_finished_job_records_path_and_time(bench):
    job = bench.add("a")
    bench.downloads[0].finish("/out/a.mp4")
    assert (job.state, job.output_path, job.progress) == (State.DONE, "/out/a.mp4", 1)
    assert job.finished_at


def test_failed_job_can_be_retried(bench):
    job = bench.add("a")
    bench.downloads[0].fail("link_expired")
    assert (job.state, job.error_code, job.error_detail) == (State.FAILED, "link_expired", "why")
    bench.queue.resume(job.id)
    assert (job.state, job.error_code) == (State.DOWNLOADING, "")


def test_pause_and_resume(bench):
    job = bench.add("a")
    bench.queue.pause(job.id)
    assert job.state == State.PAUSED and bench.running() == []
    bench.queue.resume(job.id)
    assert job.state == State.DOWNLOADING and bench.running() == ["a"]


def test_invalid_changes_are_ignored(bench):
    job = bench.add("a")
    bench.queue.resume(job.id)
    assert len(bench.downloads) == 1
    bench.downloads[0].finish()
    bench.queue.pause(job.id)
    bench.queue.resume(job.id)
    assert job.state == State.DONE and len(bench.downloads) == 1
    bench.queue.pause("missing")


def test_pause_while_processing_lets_it_finish(bench):
    job = bench.add("a")
    bench.downloads[0].callbacks["on_processing"]()
    bench.queue.pause(job.id)
    assert job.state == State.PROCESSING and bench.running() == ["a"]


def test_resume_waits_until_the_old_process_has_stopped(bench):
    job = bench.add("a")
    bench.deferred = []
    bench.queue.pause(job.id)
    bench.queue.resume(job.id)
    assert job.state == State.QUEUED and len(bench.downloads) == 1
    bench.deferred.pop()()
    assert job.state == State.DOWNLOADING and len(bench.downloads) == 2


def test_late_callback_from_a_stopped_download_is_ignored(bench):
    job = bench.add("a")
    bench.queue.pause(job.id)
    bench.downloads[0].finish()
    assert job.state == State.PAUSED


def test_pause_all(bench):
    jobs = [bench.add(n) for n in "abc"]
    bench.queue.pause_all()
    assert {j.state for j in jobs} == {State.PAUSED} and bench.running() == []


def test_interrupted_jobs_return_paused_after_restart(bench):
    done = bench.add("a")
    bench.downloads[0].finish()
    for name in "bcd":
        bench.add(name)
    bench.downloads[1].callbacks["on_processing"]()
    bench.open()
    states = {j.media_id: j.state for j in bench.queue.jobs()}
    assert states == {"a": State.DONE, "b": State.PAUSED, "c": State.PAUSED, "d": State.PAUSED}
    assert bench.queue.get(done.id).output_path == "/x.mp4"


def make_files(bench, job, suffix):
    stem = safe_output_path(job, bench.root)
    stem.parent.mkdir(parents=True, exist_ok=True)
    file = stem.parent / (stem.name + suffix)
    file.write_text("x")
    return file


def test_removing_a_finished_job_keeps_files_unless_asked(bench):
    job = bench.add("a")
    file = make_files(bench, job, ".mp4")
    bench.downloads[0].finish(str(file))
    bench.queue.remove(job.id)
    assert file.exists() and bench.queue.jobs() == []
    job = bench.add("a")
    bench.downloads[1].finish(str(file))
    bench.queue.remove(job.id, delete_files=True)
    assert not file.exists()


def test_removing_an_unfinished_job_stops_it_and_clears_partial_data(bench):
    job = bench.add("a")
    partial = make_files(bench, job, ".mp4.part")
    bench.queue.remove(job.id)
    assert bench.running() == [] and not partial.exists()
    bench.open()
    assert bench.queue.jobs() == []


def test_existing_video_is_found_only_while_its_file_exists(bench):
    job = bench.add("a")
    file = make_files(bench, job, ".mp4")
    assert bench.queue.find_existing(job) is job
    bench.downloads[0].finish(str(file))
    assert bench.queue.find_existing(Job(source_url="u", site="s", media_id="a")) is job
    assert bench.queue.find_existing(Job(source_url="u", site="s", media_id="a", format_choice="audio")) is None
    file.unlink()
    assert bench.queue.find_existing(job) is None


def test_adding_an_unfinished_video_again_replaces_the_old_attempt(bench):
    old = bench.add("a")
    partial = make_files(bench, old, ".mp4.part")
    bench.downloads[0].fail()
    new = bench.add("a", format_choice="480")
    assert [j.id for j in bench.queue.jobs()] == [new.id] and not partial.exists()


def test_listeners_hear_about_changes(bench):
    heard = []
    bench.queue.connect(lambda event, job: heard.append((event, job.state)))
    job = bench.add("a")
    bench.downloads[0].callbacks["on_progress"](0.5, 100.0, 2000)
    bench.queue.remove(job.id)
    assert heard[0] == ("added", State.QUEUED) and ("updated", State.DOWNLOADING) in heard
    assert [event for event, _ in heard[-2:]] == ["removed", "gone"]


def test_newer_database_is_not_opened(tmp_path):
    path = tmp_path / "zdm.db"
    Store(path).close()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError):
        Store(path)


def test_new_download_waits_for_a_cancelled_one_to_clean_up(bench):
    old = bench.add("a")
    partial = make_files(bench, old, ".mp4.part")
    bench.deferred = []
    bench.queue.remove(old.id)
    new = bench.add("a")
    bench.queue.set_max_parallel(5)
    assert new.state == State.QUEUED and bench.running() == ["a"]
    bench.deferred.pop()()
    assert not partial.exists() and new.state == State.DOWNLOADING
    assert bench.downloads[1].job is new


def test_same_choice_again_continues_an_unfinished_job(bench):
    old = bench.add("a")
    partial = make_files(bench, old, ".mp4.part")
    bench.downloads[0].fail("link_expired")
    fresh = Job(source_url="https://e.com/new-link", site="s", media_id="a", title="renamed", uses_login=True)
    assert bench.queue.find_resumable(fresh) is old
    bench.queue.renew(old, fresh)
    assert (old.source_url, old.title, old.uses_login) == ("https://e.com/new-link", "a", True)
    assert partial.exists() and old.state == State.DOWNLOADING and len(bench.queue.jobs()) == 1
    other = Job(source_url="u", site="s", media_id="a", format_choice="480")
    assert bench.queue.find_resumable(other) is None


def finished(bench):
    old = bench.add("a")
    file = make_files(bench, old, ".mp4")
    file.write_text("old")
    bench.downloads[-1].finish(str(file))
    return old, file


def test_old_video_survives_a_failed_replacement(bench):
    old, file = finished(bench)
    new = bench.add("a", format_choice="480")
    assert not file.exists(), "yt-dlp would skip a download whose file exists"
    make_files(bench, new, ".mp4.part")
    bench.downloads[-1].fail()
    assert file.read_text() == "old" and bench.queue.get(old.id) is old
    bench.queue.remove(new.id)
    assert file.read_text() == "old" and [p.name for p in file.parent.iterdir()] == [file.name]


def test_old_video_survives_a_cancelled_replacement(bench):
    _, file = finished(bench)
    new = bench.add("a")
    make_files(bench, new, ".mp4.part")
    bench.queue.remove(new.id)
    assert file.read_text() == "old" and [p.name for p in file.parent.iterdir()] == [file.name]


def test_old_video_goes_once_the_replacement_is_done(bench):
    old, file = finished(bench)
    new = bench.add("a")
    bench.queue.pause(new.id)
    bench.queue.resume(new.id)
    file.write_text("new")
    bench.downloads[-1].finish(str(file))
    assert file.read_text() == "new" and bench.queue.jobs() == [new]
    assert [p.name for p in file.parent.iterdir()] == [file.name]


def test_leftover_file_without_a_job_is_not_mistaken_for_the_download(bench):
    old, file = finished(bench)
    bench.queue.remove(old.id)
    assert file.exists()
    bench.add("a")
    assert not file.exists()
    bench.downloads[-1].fail()
    assert file.read_text() == "old"


def test_slot_is_freed_and_reported_after_a_stop(bench, monkeypatch):
    heard = []
    job = bench.add("a")
    bench.queue.connect(lambda event, job: heard.append((event, bench.queue.busy)))
    bench.queue.pause(job.id)
    assert heard[-1] == ("updated", False)
    bench.queue.resume(job.id)
    monkeypatch.setattr("zdm.queue.delete_job_files", lambda job: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        bench.queue.remove(job.id)
    assert heard[-1] == ("gone", False)


def test_job_remembers_its_drive_when_the_folder_setting_changes(bench):
    job = bench.add("a")
    bench.queue.output_root, bench.queue.mount_point = "/new/ZDM", "/new"
    assert job.mount_point == "/old" and bench.add("b").mount_point == "/new"


def test_new_jobs_get_their_folder_and_keep_it(bench):
    job = bench.add("a")
    assert job.folder == str(bench.root / "videos/s")
    assert bench.add("b", format_choice="audio").folder == str(bench.root / "audio/s")
    bench.open()
    assert bench.queue.get(job.id).folder == job.folder


def test_a_chosen_folder_wins_over_a_remembered_one(bench):
    bench.queue._place = lambda job: setattr(job, "folder", "/remembered")
    assert bench.add("a").folder == "/remembered"
    assert bench.add("b", folder="/chosen", output_root="/chosen").folder == "/chosen"


def test_partial_files_of_jobs_from_older_versions_are_still_found(bench):
    old = Job(source_url="u", site="s", media_id="a", title="a", state=State.PAUSED, output_root=str(bench.root))
    Store(bench.db).save(old)
    partial = bench.root / "Video/s/a [a].mp4.part"
    partial.parent.mkdir(parents=True)
    partial.write_text("x")
    bench.open()
    bench.queue.remove(old.id)
    assert not partial.exists()


def test_download_later_waits_for_the_owner(bench):
    job = bench.queue.add(Job(source_url="u", site="s", media_id="a", title="a"), start=False)
    bench.add("b")
    assert job.state == State.PAUSED and bench.running() == ["b"]
    bench.queue.resume(job.id)
    assert bench.running() == ["b", "a"]


def named(bench, name, media_id="new", **extra):
    return Job(source_url="u", site="s", media_id=media_id, title="T", folder=str(bench.root),
               output_root=str(bench.root), file_name=name, **extra)


def test_a_name_in_use_is_noticed(bench):
    bench.root.mkdir()
    (bench.root / "Holiday.mp4").write_text("mine")
    (bench.root / "Notes.txt").write_text("mine")
    assert bench.queue.name_taken(named(bench, "Holiday"))
    assert not bench.queue.name_taken(named(bench, "Notes")), "ZDM would not touch a text file"
    bench.queue.add(named(bench, "Waiting", "other"), start=False)
    assert bench.queue.name_taken(named(bench, "Waiting")), "another job will write this file"
    assert not bench.queue.name_taken(named(bench, ""))


def test_the_same_video_may_replace_its_own_file_under_the_same_name(bench):
    old = bench.queue.add(named(bench, "Holiday"))
    file = make_files(bench, old, ".mp4")
    bench.downloads[-1].finish(str(file))
    again = named(bench, "Holiday", format_choice="480")
    assert not bench.queue.name_taken(again)
    bench.queue.add(again)
    file.write_text("new")
    bench.downloads[-1].finish(str(file))
    assert file.read_text() == "new" and bench.queue.jobs() == [again]


def test_finished_job_remembers_missing_sound(bench):
    bench.add("a")
    bench.downloads[0].finish(silent=True)
    bench.open()
    assert bench.queue.jobs()[0].silent


def test_size_is_kept_and_old_finished_jobs_get_theirs_from_the_file(bench):
    first = bench.add("a")
    bench.downloads[0].callbacks["on_progress"](0.5, 100.0, 2000)
    bench.downloads[0].callbacks["on_progress"](0.6, 100.0, None)
    assert first.size == 2000
    old = bench.add("b")
    file = make_files(bench, old, ".mp4")
    file.write_text("12345")
    bench.downloads[1].finish(str(file))
    assert old.size == 0
    bench.open()
    assert bench.queue.get(old.id).size == 5
    assert bench.queue.get(first.id).size == 2000


def test_clearing_finished_jobs_keeps_their_files(bench):
    done, file = finished(bench)
    running = bench.add("b")
    bench.queue.clear_finished()
    assert bench.queue.jobs() == [running] and file.exists()
