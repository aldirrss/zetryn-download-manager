import json

import pytest

from zdm.settings import Settings


def test_defaults_when_no_file(tmp_path):
    settings = Settings.load(tmp_path / "settings.json")
    assert settings.output_root == "/mnt/data/ZDM"
    assert settings.mount_point == "/mnt/data"
    assert settings.max_parallel == 2


def test_round_trip(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    settings = Settings.load(path)
    settings.max_parallel = 4
    settings.save()
    assert Settings.load(path).max_parallel == 4


@pytest.mark.parametrize("content", ["{broken", "[]", '{"max_parallel": "many"}'])
def test_corrupt_file_gives_defaults_and_keeps_a_backup(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content)
    assert Settings.load(path).max_parallel == 2
    assert (tmp_path / "settings.json.bad").read_text() == content


@pytest.mark.parametrize("stored,expected", [(0, 1), (99, 5)])
def test_parallel_is_kept_between_one_and_five(tmp_path, stored, expected):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"max_parallel": stored}))
    assert Settings.load(path).max_parallel == expected


def test_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"future": 1, "max_parallel": 3}))
    assert Settings.load(path).max_parallel == 3
