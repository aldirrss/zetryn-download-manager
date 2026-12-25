import pytest

from zdm.updater import engine_python, update


def builder(version, broken=False):
    def build(folder):
        python = folder / "bin/python"
        python.parent.mkdir(parents=True)
        python.write_text(f"#!/bin/sh\n{'exit 1' if broken else f'echo {version}'}\n")
        python.chmod(0o755)
    return build


def test_update_switches_and_keeps_the_previous_engine_for_running_jobs(tmp_path):
    assert update(tmp_path, builder("1")) == "1"
    first = engine_python(tmp_path)
    assert update(tmp_path, builder("2")) == "2"
    second = engine_python(tmp_path)
    assert first != second and first.exists() and "echo 2" in second.read_text()
    update(tmp_path, builder("3"))
    assert not first.exists() and second.exists()


def test_failed_update_keeps_the_old_engine(tmp_path):
    update(tmp_path, builder("1"))
    before = engine_python(tmp_path)

    def no_network(folder):
        folder.mkdir()
        raise OSError("offline")

    for build in (builder("2", broken=True), no_network):
        with pytest.raises((OSError, RuntimeError)):
            update(tmp_path, build)
        assert engine_python(tmp_path) == before
        assert len(list((tmp_path / "engines").iterdir())) == 1


def test_an_engine_that_is_a_plain_folder_can_be_updated(tmp_path):
    builder("old")(tmp_path / "engine")
    assert update(tmp_path, builder("new")) == "new"
    assert "echo new" in engine_python(tmp_path).read_text()
