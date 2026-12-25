"""Preferences."""

import logging
import threading

from gi.repository import Adw, Gio, GLib, Gtk

from ..files import mount_point_of
from ..tools import DATA_DIR, engine_version
from ..updater import update

log = logging.getLogger(__name__)


class SettingsDialog(Adw.PreferencesDialog):
    def __init__(self, app):
        super().__init__(title="Settings")
        self._app = app
        page = Adw.PreferencesPage()
        downloads = Adw.PreferencesGroup(title="Downloads")
        self._folder = Adw.ActionRow(title="Download folder", subtitle=app.settings.output_root,
                                     use_markup=False)
        choose = Gtk.Button(label="Change", valign=Gtk.Align.CENTER)
        choose.connect("clicked", self._choose_folder)
        self._folder.add_suffix(choose)
        parallel = Adw.SpinRow.new_with_range(1, 5, 1)
        parallel.set_title("Simultaneous downloads")
        parallel.set_value(app.settings.max_parallel)
        parallel.connect("notify::value", lambda row, _: self._set_parallel(int(row.get_value())))
        downloads.add(self._folder)
        downloads.add(parallel)
        engine = Adw.PreferencesGroup(title="Download engine")
        self._engine = Adw.ActionRow(title="yt-dlp", subtitle="Checking version…")
        self._update = Gtk.Button(label="Update", valign=Gtk.Align.CENTER)
        self._update.connect("clicked", self._start_update)
        self._engine.add_suffix(self._update)
        engine.add(self._engine)
        page.add(downloads)
        page.add(engine)
        self.add(page)
        self._show_version()

    def _show_version(self) -> None:
        def work():
            version = engine_version() or "not installed"
            GLib.idle_add(lambda: self._engine.set_subtitle(f"Version {version}") and False)

        threading.Thread(target=work, daemon=True).start()

    def _start_update(self, _button) -> None:
        self._update.set_sensitive(False)
        self._engine.set_subtitle("Updating… this can take about a minute")
        self._app.hold()  # Closing the window must not cut the update short.

        def finished(message: str) -> bool:
            self._engine.set_subtitle(message)
            self._update.set_sensitive(True)
            self._app.release()
            return False

        def work():
            try:
                message = f"Version {update(DATA_DIR)} installed"
            except Exception:  # Any failure leaves the previous version in use.
                log.exception("Engine update failed")
                message = "Update failed. The previous version stays in use."
            GLib.idle_add(finished, message)

        threading.Thread(target=work, daemon=True).start()

    def _set_parallel(self, count: int) -> None:
        self._app.settings.max_parallel = count
        self._app.settings.save()
        self._app.queue.set_max_parallel(count)

    def _choose_folder(self, _button) -> None:
        dialog = Gtk.FileDialog(title="Choose the download folder",
                                initial_folder=Gio.File.new_for_path(self._app.settings.output_root))

        def chosen(source, result):
            try:
                folder = source.select_folder_finish(result).get_path()
            except GLib.Error:
                return  # Cancelled.
            settings = self._app.settings
            settings.output_root, settings.mount_point = folder, mount_point_of(folder)
            settings.save()
            # Existing jobs keep the folder they started in.
            self._app.queue.output_root, self._app.queue.mount_point = folder, settings.mount_point
            self._folder.set_subtitle(folder)

        dialog.select_folder(self.get_root(), None, chosen)
