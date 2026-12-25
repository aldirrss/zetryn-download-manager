"""Native messaging host: relays messages between Chrome and the app over D-Bus."""

import json
import logging
import sys
import threading

from gi.repository import Gio, GLib

from . import protocol
from .models import ErrorCode
from .tools import APP_ID, DATA_DIR, OBJECT_PATH

REPLY_TIMEOUT_MS = 120_000
log = logging.getLogger("zdm.bridge")


def ask_app(message: dict) -> dict:
    message_id = str(message.get("id", ""))
    try:
        # The call starts the app through D-Bus activation when it is not running.
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        result = bus.call_sync(APP_ID, OBJECT_PATH, APP_ID, "Request",
                               GLib.Variant("(s)", (json.dumps(message),)), GLib.VariantType("(s)"),
                               Gio.DBusCallFlags.NONE, REPLY_TIMEOUT_MS)
        return json.loads(result.unpack()[0])
    except GLib.Error as error:
        log.error("App call failed: %s", error.message)
        timed_out = error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT)
        return protocol.failure(message_id, ErrorCode.NETWORK if timed_out else ErrorCode.APP_MISSING,
                                error.message)


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATA_DIR / "bridge.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    if f"chrome-extension://{protocol.EXTENSION_ID}/" not in sys.argv[1:]:
        log.error("Refused an unknown caller")
        return 1
    source, sink = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # A stray print would corrupt the message stream.
    lock = threading.Lock()

    def send(reply: dict) -> None:
        with lock:
            protocol.write_frame(sink, reply)

    def relay(message: dict) -> None:
        try:
            send(ask_app(message))
        except BrokenPipeError:
            pass  # Chrome closed; the app carries on by itself.

    while True:
        try:
            message = protocol.read_frame(source)
        except protocol.BadMessage as error:
            send(protocol.failure("", ErrorCode.UNSUPPORTED, str(error)))
            continue
        if message is None:
            return 0
        if not isinstance(message, dict):
            send(protocol.failure("", ErrorCode.UNSUPPORTED, "Message is not an object"))
            continue
        threading.Thread(target=relay, args=(message,), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main())
