"""Main window."""

from gi.repository import Adw, Gio, Gtk

from .. import thumbnails
from ..models import Job, State
from . import presentation
from .add_dialog import AddDialog
from .job_row import JobRow
from .settings_dialog import SettingsDialog

TABS = [
    ("active", "Mengunduh", "folder-download-symbolic", "Belum ada unduhan",
     "Putar video di Chrome, lalu klik tombol Download video."),
    ("done", "Selesai", "object-select-symbolic", "Belum ada video", "Video yang selesai diunduh muncul di sini."),
    ("failed", "Gagal", "dialog-warning-symbolic", "Tidak ada yang gagal", None),
]


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Zetryn Download Manager", default_width=820, default_height=560)
        self._app = app
        self._rows: dict[str, tuple[str, JobRow]] = {}
        self._lists: dict[str, Gtk.ListBox] = {}
        self._pages: dict[str, Adw.ViewStackPage] = {}
        self._stacks: dict[str, Gtk.Stack] = {}
        self._views = Adw.ViewStack()
        for name, title, icon, empty, hint in TABS:
            rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
            rows.add_css_class("boxed-list")
            clamp = Adw.Clamp(child=rows, maximum_size=900, margin_top=18, margin_bottom=18, margin_start=12,
                              margin_end=12)
            stack = Gtk.Stack()
            stack.add_named(Adw.StatusPage(icon_name=icon, title=empty, description=hint), "empty")
            stack.add_named(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "rows")
            self._lists[name], self._stacks[name] = rows, stack
            self._pages[name] = self._views.add_titled_with_icon(stack, name, title, icon)

        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self._views, policy=Adw.ViewSwitcherPolicy.WIDE))
        header.pack_start(self._button("list-add-symbolic", "Unduh dari link", self._add_link))
        self._pause_all = self._button("media-playback-pause-symbolic", "Jeda semua",
                                       lambda _: app.queue.pause_all())
        header.pack_start(self._pause_all)
        header.pack_end(self._button("emblem-system-symbolic", "Pengaturan",
                                     lambda _: SettingsDialog(app).present(self)))
        self._toasts = Adw.ToastOverlay(child=self._views)
        view = Adw.ToolbarView(content=self._toasts)
        view.add_top_bar(header)
        self.set_content(view)

        for job in app.queue.jobs():
            self._place(job)
        self._refresh_counts()
        app.queue.connect(self._on_change)
        self.connect("close-request", self._on_close)

    @staticmethod
    def _button(icon: str, label: str, action) -> Gtk.Button:
        button = Gtk.Button(icon_name=icon, tooltip_text=label)
        button.connect("clicked", action)
        return button

    def _on_close(self, _window) -> bool:
        self._app.queue.disconnect(self._on_change)
        return False

    def _on_change(self, event: str, job: Job) -> None:
        if event == "gone":
            return
        if event == "removed":
            self._take(job.id)
            thumbnails.forget(job)
        else:
            self._place(job)
        self._refresh_counts()

    def _place(self, job: Job) -> None:
        name = presentation.tab(job)
        current = self._rows.get(job.id)
        if current and current[0] == name:
            current[1].refresh()
            return
        self._take(job.id)
        row = JobRow(job, self._act)
        self._rows[job.id] = (name, row)
        self._lists[name].prepend(row)

    def _take(self, job_id: str) -> None:
        if job_id in self._rows:
            name, row = self._rows.pop(job_id)
            self._lists[name].remove(row)

    def _refresh_counts(self) -> None:
        names = [name for name, _ in self._rows.values()]
        for name, page in self._pages.items():
            page.set_badge_number(names.count(name) if name != "done" else 0)
            self._stacks[name].set_visible_child_name("rows" if name in names else "empty")
        self._pause_all.set_sensitive(any(j.state in (State.QUEUED, State.DOWNLOADING) for j in self._app.queue.jobs()))

    def _act(self, action: str, job: Job) -> None:
        queue = self._app.queue
        if action == "pause":
            queue.pause(job.id)
        elif action in ("resume", "retry"):
            queue.resume(job.id)
        elif action in ("play", "folder"):
            if Gio.File.new_for_path(job.output_path).query_exists():
                self._app.open_path(job.output_path, action == "folder")
            else:
                self._toast("File sudah dipindahkan atau dihapus")
        elif action == "page":
            Gtk.UriLauncher.new(job.page_url).launch(self, None, None)
        elif action == "copy":
            self.get_clipboard().set(f"{job.source_url}\n{job.error_code}\n{job.error_detail}")
            self._toast("Detail kesalahan disalin")
        elif action == "remove":
            self._confirm_removal(job)

    def _toast(self, text: str) -> None:
        self._toasts.add_toast(Adw.Toast(title=text, use_markup=False))

    def _confirm_removal(self, job: Job) -> None:
        done = job.state == State.DONE
        dialog = Adw.AlertDialog(heading="Hapus video?" if done else "Batalkan unduhan?", body=job.title,
                                 body_use_markup=False)
        dialog.add_response("cancel", "Kembali")
        if done:
            dialog.add_response("list", "Hapus dari daftar")
            dialog.add_response("files", "Hapus beserta file")
        else:
            dialog.add_response("files", "Batalkan dan hapus")
        dialog.set_response_appearance("files", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _, answer: answer in ("list", "files")
                       and self._app.queue.remove(job.id, delete_files=answer == "files"))
        dialog.present(self)

    def _add_link(self, _button) -> None:
        dialog = AddDialog(self._app.service)
        dialog.present(self)
