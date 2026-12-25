"""Runs yt-dlp and turns its output into a verified, playable file."""

import contextlib
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .files import check_storage, safe_output_path
from .models import ErrorCode, Job, ZdmError

RETRIES = 5
STOP_TIMEOUT = 20  # Killing yt-dlp early loses the data it has not written yet.
PROBE_TIMEOUT = 90
SAFE_HEADERS = {"referer": "Referer", "origin": "Origin", "user-agent": "User-Agent"}
MP4_CODECS = {"h264", "hevc", "av1", "vp9", "aac", "mp3", "ac3", "eac3", "opus"}
IMAGE_CODECS = {"bmp", "png", "apng", "gif", "webp", "mjpeg"}
SITE_NAMES = {"biliintl": "bstation", "bilibili": "bilibili", "youtube": "youtube", "tiktok": "tiktok"}
PROGRESS_FIELDS = "{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,fragment_index,fragment_count}"

# First match wins, so specific causes come before general ones.
ERROR_PATTERNS = [
    (ErrorCode.DISK_FULL, r"No space left on device|Errno 28"),
    (ErrorCode.DRM, r"\bDRM\b"),
    (ErrorCode.LOGIN_REQUIRED, r"sign in|log ?in|registered users|--cookies|premium|members.only"),
    (ErrorCode.REGION_BLOCKED, r"in your (country|region|location)|geo.?restrict"),
    (ErrorCode.NETWORK, r"HTTP Error 5\d\d|curl: \(\d+\)|could not resolve|failed to connect"),
    (ErrorCode.LINK_EXPIRED, r"HTTP Error (403|410)"),
    (ErrorCode.UNAVAILABLE, r"HTTP Error 404|unavailable|private video|removed|does not exist|not available"),
    (ErrorCode.NETWORK, r"urlopen error|timed? ?out|name resolution|connection|incompleteread|bytes read"
                        r"|network|unreachable|did not get any data|SSL"),
    (ErrorCode.UNSUPPORTED, r"unsupported url|no suitable extractor|no video formats"),
]


@dataclass
class Tools:
    ytdlp: list[str]
    ffmpeg: str
    node: str | None = None

    @property
    def ffprobe(self) -> str:
        return str(Path(self.ffmpeg).with_name("ffprobe"))


@dataclass
class ProbeResult:
    url: str
    site: str
    media_id: str
    title: str
    thumbnail_url: str
    heights: list[dict] = field(default_factory=list)


def classify_error(text: str) -> ErrorCode:
    # Warnings mention DRM and premium formats even when something else went wrong.
    lines = [line for line in text.splitlines() if "WARNING" not in line]
    for candidate in ([line for line in lines if "ERROR" in line], lines):
        for code, pattern in ERROR_PATTERNS:
            if re.search(pattern, "\n".join(candidate), re.IGNORECASE):
                return code
    return ErrorCode.UNKNOWN


def check_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid or re.search(r"[\x00-\x20]", url):
        raise ZdmError(ErrorCode.UNSUPPORTED, "Only http and https links are supported")
    return url


def safe_headers(headers: dict) -> dict[str, str]:
    """Keep the few headers a media server may need; drop anything that could inject more."""
    return {SAFE_HEADERS[name.lower()]: value for name, value in headers.items()
            if name.lower() in SAFE_HEADERS and isinstance(value, str) and value.isprintable()}


def base_command(tools: Tools, headers: dict) -> list[str]:
    command = [*tools.ytdlp, "--ignore-config", "--no-playlist", "--playlist-items", "1",
               "--no-colors", "--socket-timeout", "20", "--ffmpeg-location", tools.ffmpeg]
    if tools.node:
        command += ["--js-runtimes", f"node:{tools.node}"]
    for name, value in safe_headers(headers).items():
        command += ["--add-headers", f"{name}:{value}"]
    return command


def _size(entry: dict) -> int | None:
    size = entry.get("filesize") or entry.get("filesize_approx")
    return int(size) if size else None


def space_needed(formats: list[dict], written: int) -> int | None:
    """Return the bytes still to be written, or None if the site does not tell the sizes."""
    sizes = [_size(f) for f in formats]
    if not sizes or not all(sizes):
        return None
    ready = (len(formats) == 1 and formats[0].get("ext") == "mp4"
             and "m3u8" not in (formats[0].get("protocol") or ""))
    # Merging and repackaging write a second copy before the first one is deleted.
    return max(0, sum(sizes) * (1 if ready else 2) - written)


def list_heights(formats: list[dict]) -> list[dict]:
    """Return available resolutions, highest first, with an estimated total size."""
    audio = max((_size(f) or 0 for f in formats
                 if f.get("vcodec") == "none" and f.get("acodec") != "none"), default=0)
    heights: dict[int, int | None] = {}
    for entry in formats:
        if entry.get("vcodec") == "none" or not entry.get("height"):
            continue
        # Portrait video is known by its short side: 576x1024 is "576p".
        height = min(entry["height"], entry.get("width") or entry["height"])
        size = _size(entry)
        if size and entry.get("acodec") == "none":
            size += audio
        heights[height] = max(heights.get(height) or 0, size or 0) or None
    return [{"height": h, "size": heights[h]} for h in sorted(heights, reverse=True)]


def site_name(extractor: str, page_url: str) -> str:
    key = extractor.lower().split(":")[0]
    if key == "generic":
        return (urlsplit(page_url).hostname or "other").removeprefix("www.")
    return next((name for prefix, name in SITE_NAMES.items() if key.startswith(prefix)), key)


def _generic_id(url: str, page_url: str) -> str:
    """Plain streams are often all called "index", so identify them by page and path."""
    parts = urlsplit(url)
    key = f"{page_url.split('#')[0]}|{parts.hostname}{parts.path}"
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:12]


def _last_error(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if "ERROR" in line]
    return "\n".join((errors or lines)[-3:])


def probe(url: str, headers: dict, tools: Tools, page_url: str = "", page_only: bool = False,
          cookie_file: str | None = None) -> ProbeResult:
    """Read title and formats. With page_only, refuse sites yt-dlp has no extractor for."""
    check_url(url)
    command = [*base_command(tools, headers), "--dump-single-json", "--retries", "2"]
    if page_only:
        command += ["--ies", "default,-generic"]
    if cookie_file:
        command += ["--cookies", cookie_file]
    try:
        result = subprocess.run([*command, "--", url], capture_output=True, text=True,
                                timeout=PROBE_TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ZdmError(ErrorCode.NETWORK, "The site took too long to answer") from None
    try:
        info = json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        info = None
    if info and info.get("_type") == "playlist":
        if page_only:
            raise ZdmError(ErrorCode.UNSUPPORTED, "This page lists several videos")
        info = next((entry for entry in info.get("entries") or [] if entry), None)
    if not info:
        raise ZdmError(classify_error(result.stderr), _last_error(result.stderr))
    if info.get("is_live"):
        raise ZdmError(ErrorCode.UNSUPPORTED, "Live streams are not supported")
    extractor = info.get("extractor_key") or "generic"
    media_id = _generic_id(url, page_url) if extractor.lower() == "generic" else str(info.get("id") or "")
    return ProbeResult(
        url=url, site=site_name(extractor, page_url or url), media_id=media_id, title=info.get("title") or "",
        thumbnail_url=info.get("thumbnail") or "", heights=list_heights(info.get("formats") or []))


def format_arguments(choice: str) -> list[str]:
    if choice == "audio":
        return ["-f", "ba[acodec^=mp4a]/ba/b", "--extract-audio"]
    resolution = f"res:{int(choice)}" if choice != "best" else "res"
    return ["-f", "bv*+ba/b", "-S", f"{resolution},vcodec:h264,acodec:aac", "--merge-output-format", "mkv"]


class _Progress:
    """Combines the separate video and audio downloads into one rising fraction."""

    def __init__(self):
        self.weights: dict[str, float] = {}
        self.done: dict[str, float] = {}
        self.highest = 0.0

    def expect(self, formats: list[dict]) -> None:
        sizes = [_size(f) for f in formats]
        self.weights = {str(f.get("format_id")): (s if all(sizes) else 1) for f, s in zip(formats, sizes)}

    def update(self, format_id: str, data: dict) -> float | None:
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        if data.get("status") == "finished":
            fraction = 1.0
        elif data.get("fragment_count"):
            fraction = (data.get("fragment_index") or 0) / data["fragment_count"]
        elif total:
            fraction = (data.get("downloaded_bytes") or 0) / total
        else:
            return None
        self.weights.setdefault(format_id, 1)
        self.done[format_id] = min(1.0, fraction)
        overall = sum(self.done.get(k, 0) * w for k, w in self.weights.items()) / sum(self.weights.values())
        self.highest = max(self.highest, overall)
        return self.highest


class Download:
    """One attempt at one job. Callbacks arrive on a worker thread."""

    def __init__(self, job: Job, root: Path | str, mount_point: str,
                 tools: Tools | Callable[[], Tools], *,
                 on_progress: Callable, on_processing: Callable, on_finished: Callable,
                 on_failed: Callable, cookie_file: Callable[[], str | None] = lambda: None):
        self.job, self.root, self.mount_point, self.tools = job, root, mount_point, tools
        self.on_progress, self.on_processing = on_progress, on_processing
        self.on_finished, self.on_failed = on_finished, on_failed
        self.cookie_file = cookie_file
        self._process: subprocess.Popen | None = None
        self._stopped = False
        self._silent = False
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Stop and keep partial data. No finished or failed callback follows."""
        with self._lock:
            self._stopped = True
            process = self._process
        if process:
            self._signal(process, signal.SIGINT)
            try:
                process.wait(STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                self._signal(process, signal.SIGKILL)
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(STOP_TIMEOUT)

    @staticmethod
    def _signal(process: subprocess.Popen, number: int) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, number)

    def _run(self) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="zdm-") as private:
                path = self._download(Path(private))
        except ZdmError as error:
            if not self._stopped:
                self.on_failed(error)
        except Exception as error:  # A bug must fail the job, not leave it running forever.
            if not self._stopped:
                self.on_failed(ZdmError(classify_error(str(error)), f"{type(error).__name__}: {error}"))
        else:
            if not self._stopped:
                self.on_finished(str(path), self._silent)

    def _spawn(self, command: list[str]) -> subprocess.Popen:
        with self._lock:
            if self._stopped:
                raise ZdmError(ErrorCode.UNKNOWN, "stopped")
            # An ignored interrupt would be inherited and make pausing impossible, so env resets it.
            # setpriv stops the child if the app dies, so no orphan writes to the same file.
            self._process = subprocess.Popen(
                ["/usr/bin/env", "--default-signal=INT", "/usr/bin/setpriv", "--pdeathsig", "INT", *command], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                start_new_session=True)
            return self._process

    def _download(self, private: Path) -> Path:
        check_url(self.job.source_url)
        check_storage(self.root, None, self.mount_point)
        if callable(self.tools):
            self.tools = self.tools()
        stem = safe_output_path(self.job, self.root)
        stem.parent.mkdir(parents=True, exist_ok=True)
        template = str(stem).replace("%", "%%")
        info_stem = private / "video"
        command = [
            *base_command(self.tools, self.job.request_headers), *format_arguments(self.job.format_choice),
            "--newline", "--progress", "--progress-delta", "0.25", "--no-quiet", "--no-simulate", "--continue", "--no-mtime",
            "--retries", str(RETRIES), "--fragment-retries", str(RETRIES),
            "--retry-sleep", "exp=1:10", "--abort-on-unavailable-fragments", "--concurrent-fragments", "4",
            "--match-filters", "!is_live", "--write-info-json",
            "-o", f"{template}.%(ext)s", "-o", f"infojson:{info_stem}",
            "--progress-template",
            f'download:ZDM-PROGRESS {{"id":%(info.format_id)j,"data":%(progress.{PROGRESS_FIELDS})j}}',
            "--print", "after_move:ZDM-FILE %(filepath)j"]
        cookie_file = self.cookie_file()
        if cookie_file:
            command += ["--cookies", cookie_file]
        process = self._spawn([*command, "--", self.job.source_url])
        errors: deque[str] = deque(maxlen=60)
        reader = threading.Thread(target=lambda: errors.extend(process.stderr), daemon=True)
        reader.start()

        info_path = private / "video.info.json"
        info: dict = {}
        progress = _Progress()
        output = size = None
        for line in process.stdout:
            if line.startswith("ZDM-PROGRESS "):
                if not info and info_path.exists():
                    info = json.loads(info_path.read_text())
                    selected = info.get("requested_formats") or [info]
                    progress.expect(selected)
                    sizes = [_size(f) for f in selected]
                    size = sum(sizes) if all(sizes) else None
                    written = sum(file.stat().st_size for file in stem.parent.iterdir()
                                  if file.name.startswith(f"{stem.name}.") and file.is_file())
                    try:
                        check_storage(self.root, space_needed(selected, written), self.mount_point)
                    except ZdmError:
                        self._signal(process, signal.SIGINT)
                        process.wait()
                        raise
                message = json.loads(line.removeprefix("ZDM-PROGRESS "))
                data = message["data"]
                known = size or (data.get("total_bytes") if len(progress.weights) == 1 else None)
                self.on_progress(progress.update(str(message["id"]), data), data.get("speed"), known)
            elif line.startswith("ZDM-FILE "):
                output = Path(json.loads(line.removeprefix("ZDM-FILE ")))
        process.wait()
        reader.join(5)
        if self._stopped:
            raise ZdmError(ErrorCode.UNKNOWN, "stopped")
        text = "".join(errors)
        if process.returncode != 0:
            raise ZdmError(classify_error(text), _last_error(text))
        if not output or not output.exists():
            raise ZdmError(ErrorCode.UNSUPPORTED, _last_error(text) or "Nothing was downloaded")

        self.on_processing()
        info = info or json.loads(info_path.read_text())
        output = self._finalize(output, info)
        self._write_subtitles(info, info_path, template)
        self._write_sidecar(info, stem)
        self.on_progress(1.0, None, output.stat().st_size)
        return output

    def _inspect(self, path: Path, read_as: str | None = None) -> tuple[dict[str, str], str, float]:
        result = subprocess.run(
            [self.tools.ffprobe, "-v", "error", *(["-f", read_as] if read_as else []), "-show_entries",
             "stream=codec_type,codec_name:format=format_name,duration", "-of", "json", str(path)],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        data = json.loads(result.stdout or "{}")
        codecs = {s["codec_type"]: s.get("codec_name", "") for s in data.get("streams", [])}
        container = data.get("format", {})
        return codecs, container.get("format_name", ""), float(container.get("duration") or 0)

    def _finalize(self, path: Path, info: dict) -> Path:
        """Check the streams and repackage to MP4, or MKV when a codec does not fit. Never re-encodes."""
        codecs, container, _ = self._inspect(path)
        read_as = None
        if codecs.get("video") in IMAGE_CODECS:
            # Some sites put a tiny image in front of every segment, which hides the transport stream.
            hidden = self._inspect(path, "mpegts")
            if "video" in hidden[0]:
                codecs, container, _ = hidden
                read_as = "mpegts"
        audio_only = self.job.format_choice == "audio"
        selected = info.get("requested_formats") or [info]
        expects_audio = audio_only or any(f.get("acodec") not in (None, "none") for f in selected)
        missing = [kind for kind, expected in (("video", not audio_only), ("audio", expects_audio))
                   if expected and kind not in codecs]
        if missing:
            path.unlink()
            raise ZdmError(ErrorCode.UNKNOWN, f"The downloaded file has no {' or '.join(missing)}")
        self._silent = "audio" not in codecs
        if not audio_only:
            fits_mp4 = {codecs["video"], codecs.get("audio", "aac")} <= MP4_CODECS
            wanted = "mp4" if fits_mp4 else "matroska"
            if wanted not in container:
                path = self._remux(path, ".mp4" if fits_mp4 else ".mkv", codecs, read_as)
        expected = info.get("duration") or 0
        if self._inspect(path)[2] < expected * 0.9 - 2:
            path.unlink()
            raise ZdmError(ErrorCode.NETWORK, "The downloaded file is shorter than the source")
        return path

    def _remux(self, path: Path, suffix: str, codecs: dict[str, str], read_as: str | None = None) -> Path:
        temporary = path.with_name(path.stem + ".zdm-tmp" + suffix)
        command = [self.tools.ffmpeg, "-v", "error", "-y", *(["-f", read_as] if read_as else []),
                   "-i", str(path), "-map", "0:v:0", "-map", "0:a?", "-c", "copy"]
        if suffix == ".mp4":
            command += ["-movflags", "+faststart"]
            if codecs["video"] == "hevc":
                command += ["-tag:v", "hvc1"]  # Many players ignore HEVC under its default tag.
        process = self._spawn([*command, str(temporary)])
        _, errors = process.communicate()
        if process.returncode != 0:
            temporary.unlink(missing_ok=True)
            raise ZdmError(classify_error(errors), errors.strip()[-500:])
        final = path.with_suffix(suffix)
        temporary.replace(final)
        if path != final:
            path.unlink()
        return final

    def _write_subtitles(self, info: dict, info_path: Path, template: str) -> None:
        if not set(info.get("subtitles") or {}) - {"live_chat", "danmaku"}:
            return
        command = [*base_command(self.tools, self.job.request_headers), "--load-info-json", str(info_path),
                   "--skip-download", "--write-subs", "--sub-langs", "all,-live_chat,-danmaku",
                   "--ignore-errors", "-o", f"{template}.%(ext)s"]
        # The video is already complete, so a subtitle problem is not worth failing it.
        with contextlib.suppress(subprocess.TimeoutExpired):
            process = self._spawn(command)
            try:
                process.communicate(timeout=120)
            except subprocess.TimeoutExpired:
                self._signal(process, signal.SIGKILL)
                raise

    def _write_sidecar(self, info: dict, stem: Path) -> None:
        data = {"title": info.get("title") if not self.job.title else self.job.title,
                "creator": info.get("uploader") or info.get("channel") or "",
                "date": info.get("upload_date") or "",
                "source_url": self.job.page_url or self.job.source_url,
                "duration": info.get("duration")}
        Path(f"{stem}.info.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
