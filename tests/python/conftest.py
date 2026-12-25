import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from media_server import MediaServer

from zdm.engine import Tools

FFMPEG = shutil.which("ffmpeg")


def ffmpeg(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *map(str, args)], check=True)


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    """Six seconds of test video in every shape the engine must handle."""
    folder = tmp_path_factory.mktemp("media")
    source = ["-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=6", "-f", "lavfi", "-i", "sine=d=6"]
    codec = ["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-minrate", "3M",
             "-maxrate", "3M", "-bufsize", "1M", "-g", "25", "-c:a", "aac", "-shortest"]
    ffmpeg(*source, *codec, folder / "movie.mp4")
    ffmpeg("-i", folder / "movie.mp4", "-c", "copy", folder / "movie.ts")
    ffmpeg("-i", folder / "movie.mp4", "-c", "copy", "-f", "hls", "-hls_time", "1",
           "-hls_playlist_type", "vod", "-hls_segment_filename", folder / "seg%03d.ts",
           folder / "index.m3u8")
    ffmpeg("-i", folder / "movie.mp4", "-c", "copy", "-an", folder / "silent.mp4")
    (folder / "master.m3u8").write_text(
        '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=320x240,'
        'CODECS="avc1.42c01e,mp4a.40.2"\nindex.m3u8\n')
    (folder / "lying.m3u8").write_text(
        '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=320x240,'
        'CODECS="avc1.42c01e,mp4a.40.2"\nsilent.m3u8\n')
    ffmpeg("-i", folder / "silent.mp4", "-c", "copy", "-f", "hls", "-hls_time", "1",
           "-hls_playlist_type", "vod", "-hls_segment_filename", folder / "mute%03d.ts",
           folder / "silent.m3u8")
    # Some sites put a tiny image in front of every segment, so an image host will store it.
    ffmpeg("-f", "lavfi", "-i", "color=s=1x1", "-frames:v", "1", folder / "pixel.bmp")
    ffmpeg("-f", "lavfi", "-i", "color=s=1x1", "-frames:v", "1", folder / "pixel.png")
    for name, source_list, image in (("bmp", "index", "pixel.bmp"), ("png", "index", "pixel.png"),
                                     ("mutebmp", "silent", "pixel.bmp")):
        playlist = (folder / f"{source_list}.m3u8").read_text()
        for segment in [line for line in playlist.splitlines() if line and not line.startswith("#")]:
            data = (folder / image).read_bytes() + (folder / segment).read_bytes()
            (folder / f"{name}-{segment}").write_bytes(data)
            playlist = playlist.replace(segment, f"{name}-{segment}")
        (folder / f"{name}.m3u8").write_text(playlist)
        (folder / f"{name}-master.m3u8").write_text(
            '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=320x240,'
            f'CODECS="avc1.42c01e,mp4a.40.2"\n{name}.m3u8\n')
    drm = (folder / "index.m3u8").read_text().replace(
        "#EXTINF", '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key",KEYFORMAT="com.apple.streamingkeydelivery"'
        "\n#EXTINF", 1)
    (folder / "drm.m3u8").write_text(drm)
    (folder / "page.html").write_text("<html><title>A page</title><body>hi</body></html>")
    return folder


@pytest.fixture
def server(media):
    instance = MediaServer(media)
    yield instance
    instance.close()


@pytest.fixture(scope="session")
def tools():
    return Tools(ytdlp=[sys.executable, "-m", "yt_dlp"], ffmpeg=FFMPEG, node=shutil.which("node"))


@pytest.fixture
def root(tmp_path) -> Path:
    return tmp_path / "ZDM"
