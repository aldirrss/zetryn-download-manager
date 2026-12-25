import io
import json
import struct

import pytest

from zdm.protocol import MAX_INCOMING, BadMessage, read_frame, validate, write_frame


class Trickle(io.BytesIO):
    """Returns one byte per read, as a pipe may."""

    def read(self, size=-1):
        return super().read(min(size, 1))


def frame(value):
    data = json.dumps(value).encode()
    return struct.pack("=I", len(data)) + data


def test_frames_survive_split_reads():
    stream = Trickle(frame({"a": "é"}) + frame({"b": 2}))
    assert [read_frame(stream), read_frame(stream), read_frame(stream)] == [{"a": "é"}, {"b": 2}, None]


def test_stream_continues_after_a_malformed_or_oversized_frame():
    big = b"x" * (MAX_INCOMING + 1)
    stream = io.BytesIO(struct.pack("=I", 3) + b"{{{" + struct.pack("=I", len(big)) + big + frame({"ok": 1}))
    for _ in range(2):
        with pytest.raises(BadMessage):
            read_frame(stream)
    assert read_frame(stream) == {"ok": 1}


def test_truncated_frame_ends_the_stream():
    assert read_frame(io.BytesIO(struct.pack("=I", 50) + b"{}")) is None


def test_write_round_trip():
    stream = io.BytesIO()
    write_frame(stream, {"x": "ü"})
    stream.seek(0)
    assert read_frame(stream) == {"x": "ü"}


PROBE = {"url": "https://a.example/v", "page_url": "https://a.example/", "headers": {"Referer": "x"}}


def message(type_="probe", payload=PROBE, **extra):
    return {"v": 1, "id": "1", "type": type_, "payload": payload, **extra}


def test_valid_messages_pass():
    validate(message())
    validate(message("ping", {}))
    validate(message("open", {"job_id": "x", "target": "folder"}))
    validate(message("enqueue", {**PROBE, "site": "s", "media_id": "1", "title": "t", "thumbnail_url": "",
                                 "format": "720", "replace": False}))


@pytest.mark.parametrize("bad", [
    None, [], "x", {}, message(v=2), message("explode"), message(id=5), message(payload=None),
    message(payload={**PROBE, "url": 5}), message(payload={**PROBE, "url": "x" * 9000}),
    message(payload={"page_url": ""}), message(payload={**PROBE, "headers": {"a": 1}}),
    message(payload={**PROBE, "output_path": "/etc"}),
    message("open", {"job_id": "x", "target": "/bin/sh"}),
    message("enqueue", {**PROBE, "site": "s", "media_id": "1", "title": "t", "format": "best; rm", "replace": False}),
])
def test_invalid_messages_are_rejected(bad):
    with pytest.raises(BadMessage):
        validate(bad)
