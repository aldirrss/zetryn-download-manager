"""Asks for the name and folder of a download before it starts."""

import os
from collections.abc import Callable
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from ..files import category, clean_name, default_folder, default_name, free_bytes, mount_point_of
from ..models import Job
from . import presentation

CATEGORIES = [("video", "Video", ".mp4", "video-x-generic"), ("audio", "Audio", ".m4a", "audio-x-generic")]
KEYS = [key for key, *_ in CATEGORIES]


def short_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def _folder_problem(folder: str) -> str:
    if not os.path.isabs(folder):
        return "Enter the full path of a folder."
    if "$" in folder:  # yt-dlp would read it as the name of a variable.
        return "The folder name must not contain a dollar sign."
    existing = Path(folder)
    while not existing.exists():
        existing = existing.parent
    if not existing.is_dir() or not os.access(existing, os.W_OK | os.X_OK):
        return "Files cannot be saved in this folder."
    return ""


class FileInfoWindow(Adw.ApplicationWindow):
    """A window of its own, so a click in Chrome does not bring up the whole app."""

    def __init__(self, app, job: Job, heights: list[dict], add: Callable):
        """add(start) queues the job, with start=False for later. Closing the window drops it."""
        super().__init__(application=app, title="Download File Info", default_width=640)
        self._app, self._job, self._heights, self._add = app, job, heights, add
        self._asked = category(job)
        self._video_format = "best" if self._asked == "audio" else job.format_choice

        address = Gtk.Entry(text=job.page_url or job.source_url, editable=False, hexpand=True)
        address.add_css_class("dim-label")
        self._category = Gtk.DropDown.new_from_strings([label for _, label, *_ in CATEGORIES])
        self._category.set_selected(KEYS.index(self._asked))
        self._category.set_halign(Gtk.Align.START)
        self._name = Gtk.Entry(text=default_name(job), hexpand=True, activates_default=True)
        self._extension = Gtk.Label(xalign=0)
        self._extension.add_css_class("dim-label")
        self._folder = Gtk.Entry(hexpand=True, activates_default=True)
        browse = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Choose a folder")
        browse.update_property([Gtk.AccessibleProperty.LABEL], ["Choose a folder"])
        browse.connect("clicked", self._browse)
        self._remember = Gtk.CheckButton()
        self._details = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self._details.add_css_class("numeric")
        self._problem = Gtk.Label(xalign=0, wrap=True, visible=False, margin_start=18, margin_end=18)
        self._problem.add_css_class("error")

        grid = Gtk.Grid(row_spacing=10, column_spacing=12)
        rows = [("URL", address, None), ("Category", self._category, None),
                ("Save as", self._name, self._extension), ("Folder", self._folder, browse),
                ("", self._remember, None), ("Quality", self._details, None)]
        for number, (text, field, extra) in enumerate(rows):
            if text:
                label = Gtk.Label(label=text, xalign=1)
                label.add_css_class("dim-label")
                field.update_relation([Gtk.AccessibleRelation.LABELLED_BY], [Gtk.AccessibleList.new_from_list([label])])
                grid.attach(label, 0, number, 1, 1)
            grid.attach(field, 1, number, 1 if extra else 2, 1)
            if extra:
                grid.attach(extra, 2, number, 1, 1)

        self._icon = Gtk.Image(pixel_size=64, valign=Gtk.Align.START, margin_top=4)
        top = Gtk.Box(spacing=18, margin_top=12, margin_bottom=6, margin_start=18, margin_end=18)
        top.append(grid)
        top.append(self._icon)
        self._later = Gtk.Button(label="Download Later", tooltip_text="Add it to the list without starting it")
        self._later.connect("clicked", lambda _: self._finish(False))
        self._start = Gtk.Button(label="Start Download")
        self._start.add_css_class("suggested-action")
        self._start.connect("clicked", lambda _: self._finish(True))
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _: self.close())
        buttons = Gtk.Box(spacing=8, margin_top=12, margin_bottom=18, margin_start=18, margin_end=18)
        for button in (self._later, Gtk.Box(hexpand=True), self._start, cancel):
            buttons.append(button)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for child in (top, self._problem, buttons):
            content.append(child)
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(Adw.HeaderBar())
        self.set_content(view)

        self.set_default_widget(self._start)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("Escape"),
                                           Gtk.NamedAction.new("window.close")))
        self.add_controller(keys)
        self._suggest()
        self._category.connect("notify::selected", lambda *_: self._change_category())
        for entry in (self._name, self._folder):
            entry.connect("changed", lambda _: self._check())
        self._start.grab_focus()

    def is_for(self, job: Job) -> bool:
        return (self._job.site, self._job.media_id) == (job.site, job.media_id)

    def _suggest(self) -> None:
        """Fill in what depends on the category."""
        _, label, extension, icon = CATEGORIES[self._category.get_selected()]
        self._job.folder = ""
        self._app.queue.place(self._job)
        self._suggested = self._job.folder
        self._folder.set_text(short_path(self._suggested))
        self._extension.set_label(extension)
        self._icon.set_from_icon_name(icon)
        self._remember.set_label(f"Remember this folder for {label}")
        self._check()

    def _change_category(self) -> None:
        usual = self._name.get_text() == default_name(self._job)
        self._job.format_choice = "audio" if KEYS[self._category.get_selected()] == "audio" else self._video_format
        if usual:
            self._name.set_text(default_name(self._job))
        self._suggest()

    def _apply(self) -> str:
        """Copy what was typed into the job. Return what is wrong with it, or an empty string."""
        job, extension = self._job, CATEGORIES[self._category.get_selected()][2]
        name = clean_name(self._name.get_text().strip().removesuffix(extension))
        job.file_name = "" if name == default_name(job) else name
        typed = self._folder.get_text().strip()
        folder = os.path.normpath(os.path.expanduser(typed)) if typed else ""
        problem = "" if name else "Enter a file name."
        problem = problem or _folder_problem(folder)
        if problem:
            return problem
        if folder == self._suggested:
            job.folder = ""
            self._app.queue.place(job)
        else:
            job.folder = job.output_root = folder
            job.mount_point = mount_point_of(folder)
        if category(job) != self._asked and self._app.queue.find_existing(job):
            return f"You already have this as {category(job)}."
        if self._app.queue.name_taken(job):
            return "This folder already has a file with this name. Choose another name."
        return ""

    def _check(self) -> bool:
        problem = self._apply()
        self._problem.set_label(problem)
        self._problem.set_visible(bool(problem))
        for button in (self._start, self._later):
            button.set_sensitive(not problem)
        self._remember.set_sensitive(not problem and self._job.folder != self._suggested)
        quality, size = presentation.quality(self._job, self._heights)
        parts = [quality, f"Size: {presentation.size_text(size) or 'not known yet'}"]
        if not problem:
            parts.append(f"Free: {presentation.size_text(free_bytes(self._job.folder))}")
        self._details.set_label("     ".join(parts))
        return not problem

    def _finish(self, start: bool) -> None:
        if not self._check():  # The folder may have changed since the last key press.
            return
        job, settings = self._job, self._app.settings
        if self._remember.get_active() and self._remember.get_sensitive():
            usual = str(default_folder(job, settings.output_root))
            settings.remember_folder(category(job), None if job.folder == usual else job.folder)
        self._add(start)
        self.close()

    def _browse(self, _button) -> None:
        folder = Path(os.path.expanduser(self._folder.get_text().strip()) or self._suggested)
        if not folder.is_absolute():
            folder = Path(self._suggested)
        while not folder.is_dir():
            folder = folder.parent
        dialog = Gtk.FileDialog(title="Choose a folder", initial_folder=Gio.File.new_for_path(str(folder)))

        def chosen(source, result):
            try:
                path = source.select_folder_finish(result).get_path()
            except GLib.Error:
                return  # Cancelled.
            if path:
                self._folder.set_text(short_path(path))

        dialog.select_folder(self, None, chosen)
