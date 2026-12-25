"""Main window: menus, toolbar, categories, and the table of downloads."""

import contextlib
import time

from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk

from .. import files
from ..models import Job, State
from . import presentation
from .add_dialog import AddDialog
from .settings_dialog import SettingsDialog
from .table import DownloadTable, Row

PROJECT_URL = "https://github.com/aldirrss/zetryn-download-manager"
FREE_SPACE_SECONDS = 5
# Action, label, icon, and color class. None starts a new group.
TOOLBAR = [
    ("add", "Add URL", "list-add-symbolic", "zdm-blue"),
    ("resume", "Resume", "media-playback-start-symbolic", "zdm-green"),
    ("stop", "Stop", "media-playback-pause-symbolic", "zdm-red"),
    ("stop-all", "Stop all", "process-stop-symbolic", "zdm-red"),
    None,
    ("delete", "Delete", "user-trash-symbolic", ""),
    ("clear-finished", "Clear done", "edit-clear-all-symbolic", ""),
    ("folder", "Open folder", "folder-open-symbolic", "zdm-amber"),
    None,
    ("options", "Options", "emblem-system-symbolic", ""),
]
MENUS = [
    ("Tasks", [[("Add URL…", "add")], [("Close window", "close")]]),
    ("File", [[("Open", "open"), ("Open folder", "folder"), ("Open video page", "page")],
              [("Copy error details", "copy-error"), ("Delete…", "delete")]]),
    ("Downloads", [[("Resume", "resume"), ("Stop", "stop"), ("Stop all", "stop-all")],
                   [("Clear finished from the list", "clear-finished")], [("Options", "options")]]),
    ("View", [[("Categories", "categories")], [("Select all", "select-all")]]),
    ("Help", [[("Project page", "project")], [("About", "about")]]),
]
CONTEXT = [[("Open", "open"), ("Open folder", "folder"), ("Open video page", "page")],
           [("Resume", "resume"), ("Stop", "stop")], [("Copy error details", "copy-error"), ("Delete…", "delete")]]
SHORTCUTS = {"add": "<Control>n", "delete": "Delete", "close": "<Control>w", "options": "<Control>comma"}
CSS = """
.zdm-toolbar { padding: 6px 8px; }
.zdm-toolbar button { min-width: 76px; padding: 6px 4px; font-weight: normal; }
.zdm-toolbar label { font-size: 0.9em; }
.zdm-blue image, .zdm-video { color: #1668dc; }
.zdm-green image { color: #188a42; }
.zdm-red image { color: #c93a2e; }
.zdm-amber image { color: #b7791f; }
.zdm-audio { color: #9a4bd0; }
.zdm-dark .zdm-blue image, .zdm-dark .zdm-video { color: #6cabff; }
.zdm-dark .zdm-green image { color: #57d183; }
.zdm-dark .zdm-red image { color: #ff8074; }
.zdm-dark .zdm-amber image { color: #f0b95a; }
.zdm-dark .zdm-audio { color: #cf93fa; }
columnview row:selected { background: alpha(#1668dc, 0.16); }
.zdm-dark columnview row:selected { background: alpha(#6cabff, 0.22); }
.zdm-progress trough, .zdm-progress progress { min-height: 18px; border-radius: 4px; }
.zdm-progress progress { background: #5b9cf5; }
.zdm-dark .zdm-progress progress { background: #2563c4; }
.zdm-percent { font-size: 0.85em; font-weight: bold; font-feature-settings: "tnum"; }
.zdm-status { padding: 5px 14px; font-size: 0.9em; }
"""


def _menu(sections) -> Gio.Menu:
    menu = Gio.Menu()
    for entries in sections:
        section = Gio.Menu()
        for label, action in entries:
            section.append(label, f"win.{action}")
        menu.append_section(None, section)
    return menu


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Zetryn Download Manager", default_width=1080, default_height=600)
        self._app = app
        self._rows: dict[str, Row] = {}
        self._free, self._free_checked = 0, 0.0
        self._add_actions()
        self._load_style()

        self._table = DownloadTable(self._show_context_menu)
        self._table.connect("activate", lambda *_: self.activate_action("win.open"))
        self._table.selection.connect("selection-changed", lambda *_: self._refresh_actions())
        self._empty = Adw.StatusPage(icon_name="folder-download-symbolic", title="No downloads here",
                                     description="Play a video in Chrome, then click Download video.")
        self._pages = Gtk.Stack(hexpand=True)
        self._pages.add_named(Gtk.ScrolledWindow(child=self._table), "table")
        self._pages.add_named(self._empty, "empty")

        self._context = Gtk.PopoverMenu.new_from_model(_menu(CONTEXT))
        self._context.set_has_arrow(False)
        self._context.set_halign(Gtk.Align.START)
        self._context.set_parent(self._pages)

        self._categories = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self._categories.add_css_class("navigation-sidebar")
        self._counts: dict[str, Gtk.Label] = {}
        for key, label, icon, nested in presentation.CATEGORIES:
            self._categories.append(self._category(key, label, icon, nested))
        self._categories.connect("row-selected", lambda _, row: row and self._choose_category(row.get_index()))
        self._sidebar = Gtk.ScrolledWindow(child=self._categories, width_request=190,
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        content = Gtk.Box()
        content.append(self._sidebar)
        content.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        content.append(self._pages)

        self._toasts = Adw.ToastOverlay(child=content)
        view = Adw.ToolbarView(content=self._toasts, top_bar_style=Adw.ToolbarStyle.RAISED_BORDER,
                               bottom_bar_style=Adw.ToolbarStyle.RAISED_BORDER)
        view.add_top_bar(Adw.HeaderBar())
        bar = Gio.Menu()
        for label, sections in MENUS:
            bar.append_submenu(label, _menu(sections))
        view.add_top_bar(Gtk.PopoverMenuBar.new_from_model(bar))
        view.add_top_bar(self._toolbar())
        self._running, self._space = Gtk.Label(xalign=0, hexpand=True), Gtk.Label(xalign=1)
        status = Gtk.Box()
        status.add_css_class("zdm-status")
        for label in (self._running, self._space):
            label.add_css_class("numeric")
            status.append(label)
        view.add_bottom_bar(status)
        self.set_content(view)

        for job in app.queue.jobs():
            self._rows[job.id] = Row(job)
            self._table.rows.append(self._rows[job.id])
        self._categories.select_row(self._categories.get_row_at_index(0))
        self._refresh()
        app.queue.connect(self._on_change)
        self.connect("close-request", self._on_close)

    # Building

    def _add_actions(self) -> None:
        queue = self._app.queue
        handlers = {
            "add": lambda: AddDialog(self._app.service).present(self),
            "resume": lambda: self._each("resume", queue.resume),
            "stop": lambda: self._each("stop", queue.pause),
            "stop-all": queue.pause_all,
            "delete": self._confirm_removal,
            "clear-finished": queue.clear_finished,
            "open": lambda: self._open(False),
            "folder": lambda: self._open(True),
            "page": lambda: Gtk.UriLauncher.new(self._table.selected()[0].page_url).launch(self, None, None),
            "copy-error": self._copy_error,
            "options": lambda: SettingsDialog(self._app).present(self),
            "select-all": lambda: self._table.selection.select_all(),
            "project": lambda: Gtk.UriLauncher.new(PROJECT_URL).launch(self, None, None),
            "about": self._about,
            "close": self.close,
        }
        self._actions = {}
        for name, handler in handlers.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, run=handler: run())
            self.add_action(action)
            self._actions[name] = action
        toggle = Gio.SimpleAction.new_stateful("categories", None, GLib.Variant("b", True))
        toggle.connect("change-state", self._show_categories)
        self.add_action(toggle)
        for name, keys in SHORTCUTS.items():
            self._app.set_accels_for_action(f"win.{name}", [keys])

    def _load_style(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        manager = Adw.StyleManager.get_default()

        def follow(*_):
            (self.add_css_class if manager.get_dark() else self.remove_css_class)("zdm-dark")

        self._style_handler = manager.connect("notify::dark", follow)
        follow()

    def _toolbar(self) -> Gtk.Widget:
        box = Gtk.Box(spacing=2)
        box.add_css_class("zdm-toolbar")
        for entry in TOOLBAR:
            if not entry:
                box.append(Gtk.Separator(margin_start=4, margin_end=4))
                continue
            name, label, icon, color = entry
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            content.append(Gtk.Image(icon_name=icon, pixel_size=24))
            content.append(Gtk.Label(label=label))
            button = Gtk.Button(child=content, action_name=f"win.{name}")
            button.add_css_class("flat")
            if color:
                button.add_css_class(color)
            box.append(button)
        return box

    def _category(self, key: str, label: str, icon: str, nested: bool) -> Gtk.ListBoxRow:
        box = Gtk.Box(spacing=10, margin_start=22 if nested else 4, margin_end=4)
        box.append(Gtk.Image(icon_name=icon))
        box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
        self._counts[key] = Gtk.Label()
        self._counts[key].add_css_class("dim-label")
        self._counts[key].add_css_class("numeric")
        box.append(self._counts[key])
        return Gtk.ListBoxRow(child=box)

    # Following the queue

    def _on_close(self, _window) -> bool:
        self._context.unparent()
        self._app.queue.disconnect(self._on_change)
        Adw.StyleManager.get_default().disconnect(self._style_handler)
        return False

    def _on_change(self, event: str, job: Job) -> None:
        if event == "gone":
            return
        row = self._rows.get(job.id)
        if event == "removed":
            if row:
                del self._rows[job.id]
                self._table.rows.remove(self._table.rows.find(row)[1])
        elif not row:
            row = self._rows[job.id] = Row(job)
            self._table.rows.append(row)
        else:
            row.emit("changed")
            if row.state == job.state:
                self._refresh_status()  # Progress arrives often and changes nothing else.
                return
            row.state = job.state
            self._table.refilter()
        self._refresh()

    def _refresh(self) -> None:
        jobs = self._app.queue.jobs()
        for key, label in self._counts.items():
            label.set_label(str(sum(presentation.in_category(key, job) for job in jobs)))
        self._pages.set_visible_child_name("table" if self._table.sorted.get_n_items() else "empty")
        self._refresh_actions()
        self._refresh_status()

    def _refresh_actions(self) -> None:
        jobs, possible = self._app.queue.jobs(), presentation.actions(self._table.selected())
        for name in ("open", "folder", "page", "copy-error", "resume", "stop", "delete"):
            self._actions[name].set_enabled(name in possible)
        self._actions["stop-all"].set_enabled(any(j.state in (State.QUEUED, State.DOWNLOADING) for j in jobs))
        self._actions["clear-finished"].set_enabled(any(j.state == State.DONE for j in jobs))

    def _refresh_status(self) -> None:
        running = [j for j in self._app.queue.jobs() if j.state in (State.DOWNLOADING, State.PROCESSING)]
        speed = presentation.speed_text(sum(job.speed or 0 for job in running))
        text = f"{len(running)} downloading" if running else "Nothing is downloading"
        self._running.set_label(f"{text}   {speed}".rstrip())
        if time.monotonic() - self._free_checked > FREE_SPACE_SECONDS:
            self._free_checked = time.monotonic()
            with contextlib.suppress(OSError):
                self._free = files.free_bytes(self._app.settings.output_root)
        self._space.set_label(f"{presentation.size_text(self._free)} free")

    # Doing things

    def _choose_category(self, index: int) -> None:
        self._table.set_category(presentation.CATEGORIES[index][0])
        self._refresh()

    def _show_categories(self, action: Gio.SimpleAction, value: GLib.Variant) -> None:
        action.set_state(value)
        self._sidebar.set_visible(value.get_boolean())

    def _show_context_menu(self, widget: Gtk.Widget, x: float, y: float) -> None:
        area = Gdk.Rectangle()
        found, point = widget.compute_point(self._pages, Graphene.Point().init(x, y))
        if found:
            area.x, area.y = int(point.x), int(point.y)
        self._context.set_pointing_to(area)
        self._context.popup()

    def _each(self, name: str, run) -> None:
        for job in self._table.selected():
            if name in presentation.actions([job]):
                run(job.id)

    def _open(self, folder: bool) -> None:
        job = self._table.selected()[0]
        if Gio.File.new_for_path(job.output_path).query_exists():
            self._app.open_path(job.output_path, folder)
        else:
            self._toast("The file was moved or deleted")

    def _copy_error(self) -> None:
        job = self._table.selected()[0]
        self.get_clipboard().set(f"{job.source_url}\n{job.error_code}\n{job.error_detail}")
        self._toast("Error details copied")

    def _toast(self, text: str) -> None:
        self._toasts.add_toast(Adw.Toast(title=text, use_markup=False))

    def _confirm_removal(self) -> None:
        jobs = [job for job in self._table.selected() if "delete" in presentation.actions([job])]
        done = [job for job in jobs if job.state == State.DONE]
        body = presentation.name(jobs[0]) if len(jobs) == 1 else f"{len(jobs)} downloads are selected."
        dialog = Adw.AlertDialog(heading="Delete?" if done else "Cancel and delete?", body=body, body_use_markup=False)
        dialog.add_response("cancel", "Back")
        if done:
            dialog.add_response("list", "Remove from list")
        dialog.add_response("files", "Delete with file" if done else "Cancel and delete")
        dialog.set_response_appearance("files", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")

        def answered(_dialog, answer: str) -> None:
            if answer in ("list", "files"):
                for job in jobs:
                    self._app.queue.remove(job.id, delete_files=answer == "files")

        dialog.connect("response", answered)
        dialog.present(self)

    def _about(self) -> None:
        Adw.AboutDialog(application_name="Zetryn Download Manager", application_icon="id.zetryn.DownloadManager",
                        version=self._app.version, website=PROJECT_URL, license_type=Gtk.License.MIT_X11,
                        comments="Save videos from Chrome. Downloads are done by yt-dlp and ffmpeg.").present(self)
