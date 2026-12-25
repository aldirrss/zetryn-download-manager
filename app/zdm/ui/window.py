"""Main window."""

from gi.repository import Adw, Gtk


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Zetryn Download Manager", default_width=760, default_height=520)
        self._rows: dict[str, Adw.ActionRow] = {}
        self._list = Gtk.ListBox()
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self._list))
        view.add_top_bar(Adw.HeaderBar())
        self.set_content(view)
        for job in app.queue.jobs():
            self._show("added", job)
        app.queue.connect(self._show)

    def _show(self, event, job):
        if event == "removed":
            self._list.remove(self._rows.pop(job.id))
            return
        if job.id not in self._rows:
            self._rows[job.id] = Adw.ActionRow(use_markup=False)
            self._list.append(self._rows[job.id])
        self._rows[job.id].set_title(job.title)
        self._rows[job.id].set_subtitle(f"{job.state} {round((job.progress or 0) * 100)}%")
