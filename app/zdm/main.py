"""The desktop application."""

import json
import logging
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from . import engine  # noqa: E402
from .cookies import CookieJar  # noqa: E402
from .models import Job, State  # noqa: E402
from .queue import Queue  # noqa: E402
from .service import Service  # noqa: E402
from .settings import Settings  # noqa: E402
from .store import Store  # noqa: E402
from .tools import APP_ID, DATA_DIR, OBJECT_PATH, engine_version, find_tools  # noqa: E402
from .ui.file_info import FileInfoWindow  # noqa: E402
from .ui.window import Window  # noqa: E402

VERSION = "0.2.0"  # Keep equal to the extension manifest.
IDLE_EXIT_MS = 60_000
INTERFACE = f"""<node><interface name="{APP_ID}">
  <method name="Request"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
</interface></node>"""


def on_main_thread(function, *args) -> None:
    def run():
        function(*args)
        return GLib.SOURCE_REMOVE

    GLib.idle_add(run)


class Application(Adw.Application):
    version = VERSION

    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.set_inactivity_timeout(IDLE_EXIT_MS)
        self.settings = Settings.load()
        self.cookies = CookieJar()
        self.queue: Queue | None = None
        self.service: Service | None = None
        self._holding = False

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.queue = Queue(Store(DATA_DIR / "zdm.db"), self._make_download,
                           max_parallel=self.settings.max_parallel,
                           output_root=self.settings.output_root,
                           mount_point=self.settings.mount_point, dispatch=on_main_thread,
                           place=self.settings.place)
        self.cookies.sweep(self.queue.jobs())
        self.queue.connect(self.cookies.on_job)
        self.queue.connect(self._on_job_changed)
        self.service = Service(self.queue, self._probe, dispatch=on_main_thread, open_path=self.open_path,
                               show=self.activate, engine_version=engine_version,
                               save_cookies=self.cookies.save, ask_first=self._ask_first)
        action = Gio.SimpleAction.new("show-file", GLib.VariantType("s"))
        action.connect("activate", lambda _, path: self.open_path(path.get_string(), True))
        self.add_action(action)
        leave = Gio.SimpleAction.new("quit", None)
        leave.connect("activate", lambda *_: self.quit())
        self.add_action(leave)

    def main_window(self) -> Window | None:
        return next((window for window in self.get_windows() if isinstance(window, Window)), None)

    def do_activate(self):
        (self.main_window() or Window(self)).present()

    def _ask_first(self, job: Job, heights: list[dict], add) -> bool:
        if not self.settings.ask_first:
            return False
        for window in self.get_windows():
            if isinstance(window, FileInfoWindow) and window.is_for(job):
                window.close()  # Asked again, perhaps for another quality.
        question = FileInfoWindow(self, job, heights, add)
        parent = self.main_window()
        if parent and parent.is_active():
            question.set_transient_for(parent)
        question.present()
        return True

    def do_dbus_register(self, connection, object_path):
        node = Gio.DBusNodeInfo.new_for_xml(INTERFACE)
        connection.register_object(OBJECT_PATH, node.interfaces[0], self._on_dbus_call, None, None)
        return Adw.Application.do_dbus_register(self, connection, object_path)

    def _on_dbus_call(self, _connection, _sender, _path, _interface, _method, parameters, invocation):
        self.hold()

        def reply(answer: dict) -> None:
            invocation.return_value(GLib.Variant("(s)", (json.dumps(answer),)))
            self.release()

        def handle() -> None:
            try:
                message = json.loads(parameters.unpack()[0])
            except ValueError:
                message = None
            self.service.handle(message, reply)

        # A call may arrive before startup has finished when D-Bus launched the app.
        on_main_thread(handle)

    def _probe(self, url, headers, page_url, page_only, cookies):
        with self.cookies.temporary(cookies) as cookie_file:
            return engine.probe(url, headers, find_tools(), page_url=page_url, page_only=page_only,
                                cookie_file=cookie_file)

    def _make_download(self, job: Job, **callbacks):
        return engine.Download(job, job.output_root, job.mount_point or self.settings.mount_point, find_tools,
                               cookie_file=lambda: self.cookies.require(job), **callbacks)

    def _on_job_changed(self, event: str, job: Job) -> None:
        # Downloads keep the app alive after its window is closed.
        if self.queue.busy != self._holding:
            self._holding = self.queue.busy
            self.hold() if self._holding else self.release()
        if event == "updated" and job.state in (State.DONE, State.FAILED):
            self._notify(job)

    def _notify(self, job: Job) -> None:
        done = job.state == State.DONE
        notification = Gio.Notification.new("Download finished" if done else "Download failed")
        notification.set_body(job.title or job.source_url)
        if done:
            notification.add_button_with_target("Open folder", "app.show-file", GLib.Variant("s", job.output_path))
        self.send_notification(job.id, notification)

    def open_path(self, path: str, folder: bool) -> None:
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(path))
        if folder:
            launcher.open_containing_folder(None, None, None)
        else:
            launcher.launch(None, None, None)


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATA_DIR / "app.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    GLib.set_application_name("Zetryn Download Manager")
    return Application().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
