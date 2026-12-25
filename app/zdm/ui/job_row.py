"""One job in a list."""

import threading

from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from .. import thumbnails
from ..models import Job, State
from . import presentation

BUTTONS = {
    "pause": ("media-playback-pause-symbolic", "Jeda"),
    "resume": ("media-playback-start-symbolic", "Lanjutkan"),
    "retry": ("view-refresh-symbolic", "Coba lagi"),
    "play": ("media-playback-start-symbolic", "Putar"),
    "folder": ("folder-open-symbolic", "Buka folder"),
    "page": ("web-browser-symbolic", "Buka halaman video"),
    "copy": ("edit-copy-symbolic", "Salin detail kesalahan"),
    "remove": ("user-trash-symbolic", "Hapus"),
}


class JobRow(Gtk.ListBoxRow):
    def __init__(self, job: Job, on_action):
        super().__init__(activatable=False, selectable=False)
        self._job, self._on_action = job, on_action
        self._shown_actions = None
        box = Gtk.Box(spacing=12, margin_top=10, margin_bottom=10, margin_start=12, margin_end=8)
        self._picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, width_request=96, height_request=54,
                                    overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.CENTER, can_shrink=True)
        self._picture.add_css_class("card")
        # A picture asks for its full size, so both directions need a limit.
        frame = Adw.Clamp(maximum_size=96, tightening_threshold=96, child=Adw.Clamp(
            maximum_size=54, tightening_threshold=54, orientation=Gtk.Orientation.VERTICAL, child=self._picture))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        # Titles come from web pages: plain labels, never markup.
        self._title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, use_markup=False)
        self._title.add_css_class("heading")
        self._status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, use_markup=False)
        self._status.add_css_class("dim-label")
        self._status.add_css_class("caption")
        self._bar = Gtk.ProgressBar()
        for child in (self._title, self._status, self._bar):
            text.append(child)
        self._buttons = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        for child in (frame, text, self._buttons):
            box.append(child)
        self.set_child(box)
        self.refresh()
        threading.Thread(target=self._load_picture, daemon=True).start()

    def refresh(self) -> None:
        job = self._job
        self._title.set_label(job.title or job.source_url)
        self._title.set_tooltip_text(job.title or None)
        self._status.set_label(presentation.status(job))
        self._status.set_tooltip_text(presentation.status(job))
        self._bar.set_visible(presentation.tab(job) == "active")
        if job.state == State.PROCESSING:
            self._bar.pulse()
        else:
            self._bar.set_fraction(job.progress or 0)
        names = presentation.actions(job)
        # Rebuilding on every progress update would swallow clicks and lose keyboard focus.
        if names != self._shown_actions:
            self._shown_actions = names
            while child := self._buttons.get_first_child():
                self._buttons.remove(child)
            for name in names:
                icon, label = BUTTONS[name]
                button = Gtk.Button(icon_name=icon, tooltip_text=label)
                button.add_css_class("flat")
                button.connect("clicked", lambda _, action=name: self._on_action(action, self._job))
                self._buttons.append(button)

    def _load_picture(self) -> None:
        path = thumbnails.fetch(self._job)
        if not path:
            return
        try:
            texture = Gdk.Texture.new_from_filename(str(path))
        except GLib.Error:
            return
        GLib.idle_add(lambda: self._picture.set_paintable(texture) and False)
