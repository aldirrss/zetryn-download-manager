import json
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest

from zdm import engine, files
from zdm.engine import Download, classify_error, probe
from zdm.models import Job, ZdmError


def streams(tools, path):
    output = subprocess.run([tools.ffprobe, "-v", "error", "-show_entries",
                             "stream=codec_type,codec_name:format=format_name,duration", "-of", "json",
                             str(path)], capture_output=True, text=True, check=True)
    data = json.loads(output.stdout)
    return {s["codec_type"]: s["codec_name"] for s in data["streams"]}, data["format"]


class Run:
    """Collects the callbacks of one download."""

    def __init__(self, job, root, tools):
        self.sizes = []
        self.progress, self.processing, self.path, self.error = [], False, None, None
        self.ended = threading.Event()
        self.download = Download(job, root, "/", tools, on_progress=self.on_progress,
                                 on_processing=self.on_processing, on_finished=self.on_finished,
                                 on_failed=self.on_failed)

    def on_progress(self, fraction, speed, size):
        self.progress.append(fraction)
        self.sizes.append(size)

    def on_processing(self):
        self.processing = True

    def on_finished(self, path, silent):
        self.path, self.silent = Path(path), silent
        self.ended.set()

    def on_failed(self, error):
        self.error = error
        self.ended.set()

    def wait(self):
        self.download.start()
        assert self.ended.wait(90), "download did not end"
        return self


def job(url, **extra):
    return Job(source_url=url, site="local", title="Test 100% video", media_id="m1", **extra)


@pytest.mark.parametrize("name", ["index.m3u8", "master.m3u8", "movie.ts"])
def test_transport_streams_become_one_mp4_without_reencoding(server, tools, root, name):
    run = Run(job(f"{server.url}/{name}"), root, tools).wait()
    assert run.error is None
    codecs, container = streams(tools, run.path)
    assert run.path.suffix == ".mp4" and "mp4" in container["format_name"]
    assert codecs == {"video": "h264", "audio": "aac"}
    assert float(container["duration"]) == pytest.approx(6, abs=0.5)
    assert run.processing
    assert run.progress == sorted(run.progress) and run.progress[-1] == 1
    assert run.path.name == "Test 100% video [m1].mp4"
    leftovers = [p.name for p in run.path.parent.iterdir() if p.suffix not in (".mp4", ".json")]
    assert leftovers == []


def test_sidecar_has_metadata_but_no_headers(server, tools, root):
    url = f"{server.url}/movie.mp4"
    run = Run(job(url, page_url="https://site.example/watch",
                  request_headers={"Referer": "https://secret.example/"}), root, tools).wait()
    sidecar = run.path.with_name("Test 100% video [m1].info.json")
    data = json.loads(sidecar.read_text())
    assert data["title"] == "Test 100% video"
    assert data["source_url"] == "https://site.example/watch"
    assert set(data) == {"title", "creator", "date", "source_url", "duration"}
    assert "secret" not in sidecar.read_text()


def test_chosen_name_and_folder(server, tools, root, tmp_path):
    folder = tmp_path / "50% off"
    run = Run(job(f"{server.url}/index.m3u8", folder=str(folder), file_name="Holiday %(id)s"), root, tools).wait()
    assert run.error is None
    assert sorted(p.name for p in folder.iterdir()) == ["Holiday %(id)s.info.json", "Holiday %(id)s.mp4"]
    assert not root.exists()


def test_audio_only(server, tools, root):
    run = Run(job(f"{server.url}/movie.mp4", format_choice="audio"), root, tools).wait()
    assert run.error is None
    assert streams(tools, run.path)[0] == {"audio": "aac"}


def test_stop_then_start_reuses_partial_data(server, tools, root):
    server.delay = 0.2
    first = Run(job(f"{server.url}/movie.mp4"), root, tools)
    first.download.start()
    deadline = time.time() + 30
    while not (first.progress and 0.1 < first.progress[-1] < 0.6):
        assert time.time() < deadline and not first.ended.is_set()
        time.sleep(0.05)
    first.download.stop()
    assert not first.ended.is_set(), "a stopped download is neither finished nor failed"
    partial = [(p.name, p.stat().st_size) for p in root.rglob("*") if p.is_file()]
    assert partial[0][0].endswith(".part") and partial[0][1] > 0
    server.delay = 0
    server.requests.clear()
    second = Run(job(f"{server.url}/movie.mp4"), root, tools).wait()
    assert second.error is None
    ranges = [headers.get("Range", "") for _, headers in server.requests]
    assert any(r.startswith("bytes=") and not r.startswith("bytes=0-") for r in ranges), (partial, ranges)
    subprocess.run([tools.ffmpeg, "-v", "error", "-xerror", "-i", str(second.path), "-f", "null", "-"], check=True)


def test_stop_works_when_the_app_was_started_with_interrupts_ignored(server, tools, root):
    server.delay = 0.2
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)  # As shells do for background jobs.
    try:
        run = Run(job(f"{server.url}/movie.mp4"), root, tools)
        run.download.start()
        while not (run.progress and run.progress[-1]):
            assert not run.ended.is_set()
            time.sleep(0.05)
        started = time.time()
        run.download.stop()
        assert time.time() - started < 3
    finally:
        signal.signal(signal.SIGINT, previous)
    assert [p.suffix for p in root.rglob("*") if p.is_file()] == [".part"]


def test_missing_audio_is_a_failure(server, tools, root):
    run = Run(job(f"{server.url}/lying.m3u8"), root, tools).wait()
    assert run.path is None
    assert run.error.code == "unknown" and "audio" in run.error.detail


@pytest.mark.parametrize("name", ["bmp-master.m3u8", "bmp.m3u8", "png-master.m3u8"])
def test_segments_disguised_as_images_become_a_normal_mp4(server, tools, root, name):
    run = Run(job(f"{server.url}/{name}"), root, tools).wait()
    assert run.error is None and not run.silent
    codecs, container = streams(tools, run.path)
    assert run.path.suffix == ".mp4" and "mp4" in container["format_name"]
    assert codecs == {"video": "h264", "audio": "aac"}
    assert float(container["duration"]) == pytest.approx(6, abs=0.5)
    subprocess.run([tools.ffmpeg, "-v", "error", "-xerror", "-i", str(run.path), "-f", "null", "-"], check=True)
    assert [p.name for p in run.path.parent.iterdir() if p.suffix not in (".mp4", ".json")] == []


def test_missing_audio_is_still_noticed_behind_a_disguise(server, tools, root):
    run = Run(job(f"{server.url}/mutebmp-master.m3u8"), root, tools).wait()
    assert run.path is None
    assert run.error.code == "unknown" and run.error.detail == "The downloaded file has no audio"


@pytest.mark.parametrize("name,status,code", [
    ("movie.mp4", 403, "link_expired"), ("movie.mp4", 404, "unavailable"), ("seg003.ts", 404, "unavailable"),
])
def test_http_failures(server, tools, root, name, status, code):
    server.status[f"/{name}"] = status
    url = f"{server.url}/{'index.m3u8' if name.endswith('.ts') else name}"
    run = Run(job(url), root, tools).wait()
    assert run.path is None and run.error.code == code


def test_drm_is_refused(server, tools, root):
    run = Run(job(f"{server.url}/drm.m3u8"), root, tools).wait()
    assert run.path is None and run.error.code == "drm"
    assert not list(root.rglob("*.mp4"))


def test_dropped_connection_is_a_network_failure(server, tools, root, monkeypatch):
    monkeypatch.setattr(engine, "RETRIES", 1)
    server.cut.add("/seg002.ts")
    run = Run(job(f"{server.url}/index.m3u8"), root, tools).wait()
    assert run.path is None and run.error.code == "network"


def test_full_disk_is_reported_before_downloading(server, tools, root, monkeypatch):
    monkeypatch.setattr(files, "free_bytes", lambda path: 1024)
    run = Run(job(f"{server.url}/movie.mp4"), root, tools).wait()
    assert run.error.code == "disk_full" and server.requests == []


@pytest.mark.parametrize("text,code", [
    ("OSError: [Errno 28] No space left on device", "disk_full"),
    ("ERROR: [youtube] x: Sign in to confirm you're not a bot", "login_required"),
    ("ERROR: This video is only available for registered users. Use --cookies", "login_required"),
    ("ERROR: [x] The uploader has not made this video available in your country", "region_blocked"),
    ("ERROR: [youtube] x: This video is unavailable", "unavailable"),
    ("ERROR: [youtube] x: Private video", "unavailable"),
    ("ERROR: Unable to download webpage: <urlopen error [Errno -3] Temporary failure in name resolution>", "network"),
    ("ERROR: This video is DRM protected", "drm"),
    ("ERROR: something new", "unknown"),
    ("ERROR: HTTP Error 503: Service Unavailable", "network"),
    ("ERROR: [TikTok] 1: Unable to download webpage: curl: (6) Could not resolve host: www.tiktok.com", "network"),
    ("ERROR: curl: (7) Failed to connect to x port 443", "network"),
    ("WARNING: some formats have been skipped as they are DRM protected\nERROR: <urlopen error timed out>", "network"),
    ("WARNING: This format is for premium members only\nERROR: Connection reset by peer", "network"),
])
def test_error_classification(text, code):
    assert classify_error(text) == code


@pytest.mark.parametrize("url", ["--exec=touch /tmp/x", "file:///etc/passwd", "ftp://x/y", "", "http://"])
def test_unsafe_urls_are_refused(url, tools, root):
    with pytest.raises(ZdmError) as error:
        probe(url, {}, tools)
    assert error.value.code == "unsupported"
    assert Run(job(url), root, tools).wait().error.code == "unsupported"


def test_probe_lists_heights_and_forwards_only_safe_headers(server, tools):
    result = probe(f"{server.url}/master.m3u8",
                   {"Referer": "https://a.example/", "Cookie": "s=1", "X-Bad": "a\r\nb: c"}, tools,
                   page_url="https://www.site.example/watch/1")
    assert [h["height"] for h in result.heights] == [240]
    assert result.site == "site.example"
    sent = server.requests[0][1]
    assert sent["Referer"] == "https://a.example/"
    assert "Cookie" not in sent and "X-Bad" not in sent


def test_page_mode_refuses_sites_without_a_dedicated_extractor(server, tools):
    with pytest.raises(ZdmError) as error:
        probe(f"{server.url}/page.html", {}, tools, page_only=True)
    assert error.value.code == "unsupported"


def test_portrait_video_is_labelled_by_its_short_side():
    formats = [{"width": 576, "height": 1024, "vcodec": "hevc", "acodec": "aac", "filesize": 100}]
    assert engine.list_heights(formats) == [{"height": 576, "size": 100}]


def test_height_size_includes_separate_audio():
    formats = [{"width": 1920, "height": 1080, "vcodec": "av1", "acodec": "none", "filesize": 100},
               {"width": 1280, "height": 720, "vcodec": "av1", "acodec": "none"},
               {"vcodec": "none", "acodec": "aac", "filesize": 10}]
    assert engine.list_heights(formats) == [{"height": 1080, "size": 110}, {"height": 720, "size": None}]


def test_page_mode_refuses_lists_of_videos(tools, monkeypatch):
    listing = json.dumps({"_type": "playlist", "entries": [{"id": "1", "title": "x"}]})
    fake = subprocess.CompletedProcess([], 0, stdout=listing, stderr="")
    monkeypatch.setattr(engine.subprocess, "run", lambda *a, **k: fake)
    with pytest.raises(ZdmError) as error:
        probe("https://site.example/@someone", {}, tools, page_only=True)
    assert error.value.code == "unsupported"
    assert probe("https://site.example/x.m3u8", {}, tools).title == "x"


def test_generic_streams_get_ids_that_differ_per_page(server, tools):
    def media_id(page, query=""):
        return probe(f"{server.url}/index.m3u8{query}", {}, tools, page_url=page).media_id

    first = media_id("https://site.example/a#t=1", "?token=1")
    assert first == media_id("https://site.example/a", "?token=2")
    assert first != media_id("https://site.example/b")


def test_space_for_merging_is_counted():
    direct = {"filesize": 100, "ext": "mp4", "protocol": "https"}
    assert engine.space_needed([direct], 0) == 100
    assert engine.space_needed([direct, {**direct, "ext": "m4a", "filesize": 20}], 0) == 240
    assert engine.space_needed([{**direct, "protocol": "m3u8_native"}], 0) == 200
    assert engine.space_needed([{**direct, "ext": "ts"}], 0) == 200
    assert engine.space_needed([{**direct, "protocol": "m3u8_native"}], 80) == 120, "partial data is already on disk"
    assert engine.space_needed([direct], 500) == 0
    assert engine.space_needed([direct, {"ext": "m4a"}], 0) is None


def test_missing_sound_is_reported(server, tools, root):
    silent = Run(job(f"{server.url}/silent.mp4"), root, tools).wait()
    assert silent.error is None and silent.silent
    assert not Run(job(f"{server.url}/movie.mp4"), root / "other", tools).wait().silent


def test_download_reports_its_size(server, tools, root):
    run = Run(job(f"{server.url}/movie.mp4"), root, tools).wait()
    assert run.sizes[-1] == run.path.stat().st_size
