import os

import pytest

from zdm import files
from zdm.files import check_storage, safe_output_path
from zdm.models import Job, ZdmError


def job(title="Hello", media_id="abc123", site="tiktok"):
    return Job(source_url="https://example.com/v", site=site, title=title, media_id=media_id)


@pytest.mark.parametrize("title", [
    "a/b\\c", "../../etc/passwd", "line\nbreak\x00nul", "..hidden", "🎬 emoji 🎬",
    "x" * 300, "🎬" * 300, "", "   ", ".", "100% real",
])
def test_name_is_valid_and_stays_in_site_folder(tmp_path, title):
    stem = safe_output_path(job(title), tmp_path)
    assert stem.parent == tmp_path / "Video" / "tiktok"
    assert not stem.name.startswith(".")
    assert all(ord(c) >= 32 for c in stem.name)
    # Room is left for suffixes such as ".f137.mp4.part-Frag1234.part".
    assert len(os.fsencode(stem.name)) <= 200
    assert "[abc123]" in stem.name


def test_hostile_site_and_id_cannot_leave_the_root(tmp_path):
    stem = safe_output_path(job(site="../../x", media_id="../../y"), tmp_path)
    assert stem.parent.parent == tmp_path / "Video"
    assert ".." not in stem.parent.name
    assert "/" not in stem.name


def test_very_long_id_still_fits_and_stays_distinct(tmp_path):
    a = safe_output_path(job(media_id="z" * 500 + "a"), tmp_path)
    b = safe_output_path(job(media_id="z" * 500 + "b"), tmp_path)
    assert a != b
    assert len(os.fsencode(a.name)) <= 200


def test_same_title_different_id_does_not_collide(tmp_path):
    assert safe_output_path(job(media_id="1"), tmp_path) != safe_output_path(job(media_id="2"), tmp_path)


def test_unknown_size_is_allowed(tmp_path):
    check_storage(tmp_path / "ZDM", None, "/")


def test_size_that_leaves_under_two_gb_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "free_bytes", lambda path: 5 * 1024**3)
    check_storage(tmp_path, 3 * 1024**3, "/")
    with pytest.raises(ZdmError) as error:
        check_storage(tmp_path, 3 * 1024**3 + 1, "/")
    assert error.value.code == "disk_full"


def test_unmounted_drive_is_reported_and_nothing_is_created(tmp_path):
    root = tmp_path / "ZDM"
    with pytest.raises(ZdmError) as error:
        check_storage(root, None, str(tmp_path))
    assert error.value.code == "storage_missing"
    assert not root.exists()


def test_mount_point_of_missing_folder_is_its_nearest_mount():
    assert files.mount_point_of("/proc/does/not/exist") == "/proc"


def test_audio_and_video_of_one_source_have_separate_names(tmp_path):
    audio = Job(source_url="u", site="tiktok", title="Hello", media_id="1", format_choice="audio")
    video = Job(source_url="u", site="tiktok", title="Hello", media_id="1")
    assert not safe_output_path(audio, tmp_path).name.startswith(safe_output_path(video, tmp_path).name)


def test_delete_removes_only_this_jobs_files(tmp_path):
    mine = Job(source_url="u", site="tiktok", title="A [x]*", media_id="1", output_root=str(tmp_path))
    stem = safe_output_path(mine, tmp_path)
    stem.parent.mkdir(parents=True)
    own = [stem.parent / (stem.name + s) for s in (".mp4", ".en.vtt", ".info.json", ".f137.mp4.part")]
    other = stem.parent / "A x [2].mp4"
    for file in [*own, other]:
        file.write_text("x")
    files.delete_job_files(mine)
    assert list(stem.parent.iterdir()) == [other]


def test_delete_refuses_a_site_folder_linked_outside_the_root(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "ZDM"
    (root / "Video").mkdir(parents=True)
    (root / "Video" / "tiktok").symlink_to(outside)
    mine = Job(source_url="u", site="tiktok", title="A", media_id="1", output_root=str(root))
    victim = outside / "A [1].mp4"
    victim.write_text("x")
    files.delete_job_files(mine)
    assert victim.exists()


def test_each_category_has_its_own_folder_per_site(tmp_path):
    assert files.default_folder(job(), tmp_path) == tmp_path / "videos/tiktok"
    song = Job(source_url="u", site="tiktok", title="A", media_id="1", format_choice="audio")
    assert files.default_folder(song, tmp_path) == tmp_path / "audio/tiktok"
    assert files.default_folder(job(site="../../x"), tmp_path).parent == tmp_path / "videos"


@pytest.mark.parametrize("typed,used", [
    ("Holiday", "Holiday"), ("../../etc/x", "etc x"), (" .hidden. ", "hidden"), ("$HOME", "＄HOME"), ("🎬" * 300, "🎬" * 50),
])
def test_chosen_name_and_folder_are_used_safely(tmp_path, typed, used):
    mine = Job(source_url="u", site="s", title="T", media_id="1", folder=str(tmp_path / "here"), file_name=typed)
    assert safe_output_path(mine, tmp_path) == tmp_path / "here" / used


def test_a_chosen_name_leaves_files_of_others_alone(tmp_path):
    mine = Job(source_url="u", site="s", title="T", media_id="1", folder=str(tmp_path), output_root=str(tmp_path),
               file_name="Holiday")
    own = [".mp4", ".en.vtt", ".info.json", ".f137.mp4.part", ".mp4.part-Frag3.part", ".mp4.ytdl", ".temp.mkv",
           ".zdm-tmp.mp4", ".fhls-3000.mp4"]
    others = [".txt", ".2024.mp4", ".final.mp4", ".backup.mp4.part", ".zip", ".mp4.torrent"]
    for suffix in own + others:
        (tmp_path / f"Holiday{suffix}").write_text("x")
    files.delete_job_files(mine)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f"Holiday{s}" for s in others)


def test_title_cannot_expand_environment_variables(tmp_path):
    assert "$" not in safe_output_path(job("What is $HOME in ${SHELL}"), tmp_path).name


def test_finished_and_partial_files_are_told_apart(tmp_path):
    mine = Job(source_url="u", site="s", title="A", media_id="1", output_root=str(tmp_path))
    stem = safe_output_path(mine, tmp_path)
    stem.parent.mkdir(parents=True)
    finished = [".mp4", ".en.vtt", ".info.json"]
    partial = [".mp4.part", ".mp4.ytdl", ".mp4.part-Frag3", ".f137.mp4", ".zdm-tmp.mp4", ".f251.webm.part"]
    for suffix in finished + partial:
        (stem.parent / (stem.name + suffix)).write_text("x")
    assert sorted(p.name for p in files.finished_files(mine)) == sorted(stem.name + s for s in finished)
