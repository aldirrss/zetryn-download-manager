from zdm.tools import find_program, newest_node


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    path.chmod(0o755)
    return path


def test_newest_node_is_chosen_by_number(tmp_path):
    executable(tmp_path / "v9.9.0/bin/node")
    newest = executable(tmp_path / "v24.1.0/bin/node")
    executable(tmp_path / "v22.5.0/bin/node")
    (tmp_path / "v26.0.0").mkdir()
    assert newest_node(tmp_path) == str(newest)
    assert newest_node(tmp_path / "missing") is None


def test_find_program_returns_first_executable(tmp_path):
    (tmp_path / "a").write_text("")
    good = executable(tmp_path / "b")
    assert find_program([tmp_path / "a", None, good]) == str(good)
    assert find_program([tmp_path / "a"]) is None
