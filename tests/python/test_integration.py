"""Installs into a temporary home and talks to the bridge as Chrome would."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from zdm.protocol import EXTENSION_ID, read_frame, write_frame

PROJECT = Path(__file__).parents[2]
pytestmark = pytest.mark.skipif(not shutil.which("xvfb-run"), reason="needs xvfb-run")


@pytest.fixture
def home(tmp_path):
    data, share = tmp_path / "zdm", tmp_path / "share"
    # Reuse the development engine instead of downloading it for every test.
    (data / "engine/bin").mkdir(parents=True)
    python = data / "engine/bin/python"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    config = tmp_path / "config/zdm/settings.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"output_root": str(tmp_path / "out"), "mount_point": "/", "ask_first": False}))
    bus_config = tmp_path / "bus.conf"
    bus_config.write_text(
        f'<busconfig><type>session</type><listen>unix:tmpdir={tmp_path}</listen>'
        f'<servicedir>{share}/dbus-1/services</servicedir><policy context="default">'
        '<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/>'
        '</policy></busconfig>')
    env = {**os.environ, "ZDM_DATA_DIR": str(data), "XDG_DATA_HOME": str(share), "GDK_BACKEND": "x11",
           "XDG_CONFIG_HOME": str(tmp_path / "config"), "ZDM_CHROME_HOSTS": str(tmp_path / "hosts"),
           "GSETTINGS_BACKEND": "memory", "GTK_A11Y": "none", "GSK_RENDERER": "cairo"}
    display = subprocess.Popen(["Xvfb", "-displayfd", "1", "-nolisten", "tcp"], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True)
    # Never touch the cookies of an installed app.
    env["XDG_RUNTIME_DIR"] = str(tmp_path / "run")
    (tmp_path / "run").mkdir(mode=0o700)
    env["DISPLAY"] = ":" + display.stdout.readline().strip()
    env.pop("WAYLAND_DISPLAY", None)
    bus = subprocess.Popen(["dbus-daemon", f"--config-file={bus_config}", "--print-address", "--nofork"],
                           stdout=subprocess.PIPE, text=True, env=env)
    env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
    subprocess.run([PROJECT / "install.sh"], env=env, check=True, capture_output=True)
    yield tmp_path, env
    for process in (bus, display):
        process.terminate()
        process.wait()


def bridge(tmp_path, env, origin=f"chrome-extension://{EXTENSION_ID}/"):
    host = json.loads((tmp_path / "hosts/id.zetryn.download_manager.json").read_text())
    return subprocess.Popen([host["path"], origin], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)


def ask(process, type_, payload=None):
    write_frame(process.stdin, {"v": 1, "id": type_, "type": type_, "payload": payload or {}})
    return read_frame(process.stdout)


def click_download(process, server):
    source = {"url": f"{server.url}/movie.mp4", "page_url": "https://www.site.example/w", "headers": {}}
    assert ask(process, "ping")["payload"]["engine_version"]
    found = ask(process, "probe", source)
    assert found["ok"], found
    reply = ask(process, "enqueue", {
        **source, "format": "best", "replace": False,
        **{k: found["payload"][k] for k in ("site", "media_id", "title", "thumbnail_url")}})
    assert reply["ok"], reply
    return reply["payload"]


def test_download_continues_after_chrome_goes_away(home, server):
    tmp_path, env = home
    server.delay = 0.05
    process = bridge(tmp_path, env)
    assert click_download(process, server)["job_id"]
    process.kill()
    process.wait()
    deadline = time.time() + 40
    while not list(tmp_path.glob("out/videos/site.example/*.info.json")):
        assert time.time() < deadline, (tmp_path / "zdm/app.log").read_text()
        time.sleep(0.2)
    assert len(list(tmp_path.glob("out/videos/site.example/*.mp4"))) == 1


def test_a_click_only_asks_when_the_owner_wants_that(home, server):
    tmp_path, env = home
    (tmp_path / "config/zdm/settings.json").write_text(json.dumps({"output_root": str(tmp_path / "out")}))
    process = bridge(tmp_path, env)
    assert click_download(process, server) == {"job_id": "", "existing": False, "asking": True}
    assert ask(process, "ping")["ok"], "the app still answers while it asks"
    process.kill()
    process.wait()
    assert (tmp_path / "zdm/app.log").read_text() == "" and not (tmp_path / "out").exists()


def test_bridge_refuses_other_extensions(home):
    process = bridge(*home, origin="chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/")
    assert process.wait(10) == 1


def test_installer_can_run_twice_and_ids_agree(home):
    tmp_path, env = home
    subprocess.run([PROJECT / "install.sh"], env=env, check=True, capture_output=True)
    host = json.loads((tmp_path / "hosts/id.zetryn.download_manager.json").read_text())
    key = json.loads((PROJECT / "packaging/extension_key.json").read_text())
    assert host["allowed_origins"] == [f"chrome-extension://{EXTENSION_ID}/"] and key["id"] == EXTENSION_ID


def test_uninstall_leaves_only_the_videos(home):
    tmp_path, env = home
    video = tmp_path / "out/videos/s/v.mp4"
    video.parent.mkdir(parents=True)
    video.write_text("x")
    subprocess.run([PROJECT / "uninstall.sh"], env=env, check=True, capture_output=True)
    assert video.exists()
    left = [p for name in ("zdm", "share", "hosts", "config/zdm") for p in (tmp_path / name).rglob("*") if p.is_file()]
    assert [p for p in left if p.name != "mimeinfo.cache"] == []
