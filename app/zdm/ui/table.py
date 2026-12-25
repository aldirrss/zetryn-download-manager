"""The sortable table of downloads."""

from gi.repository import Gio, GObject, Gtk, Pango

from ..models import Job, State
from . import presentation


class Row(GObject.Object):
    """Lets the table follow one job."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_LAST, None, ())}

    def __init__(self, job: Job):
        super().__init__()
        self.job, self.state = job, job.state


class _Cell(Gtk.Box):
    """Base of all cells: shows one row and refreshes when its job changes."""

    def __init__(self):
        super().__init__(spacing=8)
        self._row, self._handler = None, 0

    def bind(self, row: Row) -> None:
        self._row, self._handler = row, row.connect("changed", lambda row: self.show_job(row.job))
        self.show_job(row.job)

    def unbind(self) -> None:
        self._row.disconnect(self._handler)
        self._row = None


def _label() -> Gtk.Label:
    # Titles come from web pages: plain labels, never markup.
    label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, use_markup=False)
    label.add_css_class("numeric")
    return label


class _NameCell(_Cell):
    def __init__(self):
        super().__init__()
        self._icon, self._label = Gtk.Image(), _label()
        self.append(self._icon)
        self.append(self._label)

    def show_job(self, job: Job) -> None:
        audio = presentation.is_audio(job)
        self._icon.set_from_icon_name("audio-x-generic-symbolic" if audio else "video-x-generic-symbolic")
        self._icon.set_css_classes(["zdm-audio" if audio else "zdm-video"])
        self._label.set_label(presentation.name(job))
        self._label.set_tooltip_text(presentation.name(job))


class _StatusCell(_Cell):
    def __init__(self):
        super().__init__()
        self._bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        self._bar.add_css_class("zdm-progress")
        self._percent = Gtk.Label(use_markup=False)
        self._percent.add_css_class("zdm-percent")
        self._overlay = Gtk.Overlay(child=self._bar, hexpand=True, valign=Gtk.Align.CENTER)
        self._overlay.add_overlay(self._percent)
        self._label = _label()
        self.append(self._overlay)
        self.append(self._label)

    def show_job(self, job: Job) -> None:
        text = presentation.status(job)
        running = job.state in (State.DOWNLOADING, State.PROCESSING)
        self._overlay.set_visible(running)
        self._label.set_visible(not running)
        self._bar.set_fraction(1 if job.state == State.PROCESSING else job.progress or 0)
        self._percent.set_label(text)
        self._label.set_label(text)
        self._label.set_css_classes({State.DONE: ["success"], State.FAILED: ["error"]}.get(job.state, ["dim-label"]))
        self._label.set_tooltip_text(f"{text}\n{job.error_detail}".strip() if job.state == State.FAILED else None)


def _text_cell(text):
    class TextCell(_Cell):
        def __init__(self):
            super().__init__()
            self._label = _label()
            self.append(self._label)

        def show_job(self, job: Job) -> None:
            self._label.set_label(text(job))

    return TextCell


# Title, cell, value to sort by, and width (0 fills the rest).
COLUMNS = [
    ("File name", _NameCell, lambda job: presentation.name(job).casefold(), 0),
    ("Size", _text_cell(lambda job: presentation.size_text(job.size)), lambda job: job.size, 80),
    ("Status", _StatusCell, lambda job: (str(job.state), job.progress or 0), 150),
    ("Speed", _text_cell(lambda job: presentation.speed_text(job.speed)), lambda job: job.speed or 0, 85),
    ("Time left", _text_cell(lambda job: presentation.time_text(presentation.time_left(job))),
     lambda job: presentation.time_left(job) or 0, 95),
    ("Added", _text_cell(lambda job: presentation.added_text(job.created_at)), lambda job: job.created_at, 125),
    ("Site", _text_cell(lambda job: job.site), lambda job: job.site, 95),
]


class DownloadTable(Gtk.ColumnView):
    def __init__(self, on_menu):
        """on_menu(widget, x, y) is called for a right click, after the clicked row was selected."""
        self.rows = Gio.ListStore(item_type=Row)
        self._category = "all"
        self._filter = Gtk.CustomFilter.new(lambda row: presentation.in_category(self._category, row.job))
        shown = Gtk.FilterListModel(model=self.rows, filter=self._filter)
        self.sorted = Gtk.SortListModel(model=shown)
        self.selection = Gtk.MultiSelection(model=self.sorted)
        super().__init__(model=self.selection, show_row_separators=True, reorderable=False)
        self._on_menu = on_menu
        for title, cell, key, width in COLUMNS:
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self._setup, cell)
            factory.connect("bind", lambda _, item: item.get_child().bind(item.get_item()))
            factory.connect("unbind", lambda _, item: item.get_child().unbind())
            column = Gtk.ColumnViewColumn(title=title, factory=factory, resizable=True, expand=not width)
            if width:
                column.set_fixed_width(width)
            column.set_sorter(Gtk.CustomSorter.new(
                lambda a, b, _, key=key: (key(a.job) > key(b.job)) - (key(a.job) < key(b.job))))
            self.append_column(column)
            if title == "Added":
                newest = column
        self.sorted.set_sorter(self.get_sorter())
        self.sort_by_column(newest, Gtk.SortType.DESCENDING)

    def _setup(self, _factory, item, cell) -> None:
        child = cell()
        item.set_child(child)
        click = Gtk.GestureClick(button=3)

        def pressed(_gesture, _count, x, y):
            if not self.selection.is_selected(item.get_position()):
                self.selection.select_item(item.get_position(), True)
            self._on_menu(child, x, y)

        click.connect("pressed", pressed)
        child.add_controller(click)

    def set_category(self, key: str) -> None:
        self._category = key
        self._filter.changed(Gtk.FilterChange.DIFFERENT)

    def refilter(self) -> None:
        """Call after a job moved to another category."""
        self._filter.changed(Gtk.FilterChange.DIFFERENT)

    def selected(self) -> list[Job]:
        chosen = self.selection.get_selection()
        return [self.sorted.get_item(chosen.get_nth(n)).job for n in range(chosen.get_size())]
