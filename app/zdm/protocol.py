"""Message format shared by the extension, the bridge, and the app."""

import json
import re
import struct

VERSION = 1
# Derived from the public key in extension/manifest.json.
EXTENSION_ID = "ojobfnalignpfkgdgkhchaadnbdpjblp"
MAX_INCOMING = 4 * 1024 * 1024
URL, TEXT = 8192, 2000


class BadMessage(Exception):
    pass


def _text(limit: int):
    return lambda value: isinstance(value, str) and len(value) <= limit


def _headers(value) -> bool:
    return (isinstance(value, dict) and len(value) <= 20
            and all(isinstance(k, str) and isinstance(v, str) and len(v) <= URL for k, v in value.items()))


def _flag(value) -> bool:
    return isinstance(value, bool)


def _format(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"best|audio|[1-9]\d{1,4}", value))


_SOURCE = {"url": _text(URL), "page_url": _text(URL), "headers": _headers}
_COOKIES = {"cookies": _text(1024 * 1024)}
# type -> (required fields, optional fields)
SCHEMAS = {
    "ping": ({}, {}),
    "show": ({}, {}),
    "probe": (_SOURCE, {"page_only": _flag, **_COOKIES}),
    "enqueue": ({**_SOURCE, "site": _text(253), "media_id": _text(TEXT), "title": _text(TEXT),
                 "thumbnail_url": _text(URL), "format": _format, "replace": _flag}, _COOKIES),
    "open": ({"job_id": _text(64), "target": lambda v: v in ("file", "folder")}, {}),
}


def validate(message) -> dict:
    if not isinstance(message, dict) or message.get("v") != VERSION:
        raise BadMessage("Unsupported message version")
    if not _text(64)(message.get("id")):
        raise BadMessage("Invalid message id")
    if message.get("type") not in SCHEMAS:
        raise BadMessage("Unknown message type")
    required, optional = SCHEMAS[message["type"]]
    payload = message.get("payload")
    if not isinstance(payload, dict):
        raise BadMessage("Invalid payload")
    checks = {**required, **optional}
    if not set(required) <= set(payload) <= set(checks):
        raise BadMessage("Missing or unexpected fields")
    for name, value in payload.items():
        if not checks[name](value):
            raise BadMessage(f"Invalid field: {name}")
    return message


def success(message_id: str, payload: dict | None = None) -> dict:
    return {"v": VERSION, "id": message_id, "ok": True, "payload": payload or {}}


def failure(message_id: str, code: str, text: str = "") -> dict:
    return {"v": VERSION, "id": message_id, "ok": False, "error_code": str(code), "message": text[:2000]}


def _read_exactly(stream, count: int) -> bytes | None:
    data = bytearray()
    while len(data) < count:
        chunk = stream.read(count - len(data))
        if not chunk:
            return None
        data += chunk
    return bytes(data)


def read_frame(stream):
    """Read one native-messaging frame. Returns None at the end of the stream."""
    header = _read_exactly(stream, 4)
    if header is None:
        return None
    length = struct.unpack("=I", header)[0]
    if length > MAX_INCOMING:
        while length:
            chunk = stream.read(min(length, 65536))
            if not chunk:
                return None
            length -= len(chunk)
        raise BadMessage("Message is too large")
    data = _read_exactly(stream, length)
    if data is None:
        return None
    try:
        return json.loads(data)
    except ValueError:
        raise BadMessage("Message is not valid JSON") from None


def write_frame(stream, value: dict) -> None:
    data = json.dumps(value).encode()
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()
