import os
import shutil
import subprocess
from pathlib import Path

import pytest

NEEDED = ("xvfb-run", "dbus-run-session")


@pytest.mark.skipif(not all(map(shutil.which, NEEDED)), reason="needs a virtual display")
def test_window(tmp_path):
    env = {**os.environ, "GDK_BACKEND": "x11", "GSK_RENDERER": "cairo", "G_MESSAGES_DEBUG": "",
           "ZDM_DATA_DIR": str(tmp_path / "zdm"), "XDG_RUNTIME_DIR": str(tmp_path / "run"),
           **{f"XDG_{name}_HOME": str(tmp_path / name) for name in ("DATA", "CONFIG", "CACHE")}}
    env.pop("WAYLAND_DISPLAY", None)
    (tmp_path / "run").mkdir(mode=0o700)
    run = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1100x640x24", "dbus-run-session", "--", "/usr/bin/python3",
                          str(Path(__file__).with_name("window_check.py"))],
                         env=env, capture_output=True, text=True, timeout=60)
    assert run.stdout.strip().endswith("window works"), run.stdout + run.stderr
    complaints = [line for line in run.stderr.splitlines() if "CRITICAL" in line or "Traceback" in line
                  or "Gtk-WARNING" in line or "Adwaita-WARNING" in line]
    assert not complaints, "\n".join(complaints)
