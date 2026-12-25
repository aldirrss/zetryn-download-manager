"""Adds a download from a pasted link."""

from gi.repository import Adw, Gtk

from ..protocol import VERSION
from .presentation import error_text, size_text


class AddDialog(Adw.Dialog):
    def __init__(self, service, link: str = ""):
        super().__init__(title="Download from link", content_width=460)
        self._service, self._found = service, None
        self._entry = Adw.EntryRow(title="Video link", text=link)
        self._entry.connect("changed", lambda _: self._reset())
        self._entry.connect("entry-activated", lambda _: self._submit())
        self._format = Adw.ComboRow(title="Quality", visible=False)
        group = Adw.PreferencesGroup()
        group.add(self._entry)
        group.add(self._format)
        self._message = Gtk.Label(wrap=True, xalign=0, visible=False, use_markup=False)
        self._spinner = Adw.Spinner(visible=False)
        self._button = Gtk.Button(label="Check video", halign=Gtk.Align.END)
        self._button.add_css_class("suggested-action")
        self._button.add_css_class("pill")
        self._button.connect("clicked", lambda _: self._submit())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=12, margin_bottom=20,
                      margin_start=20, margin_end=20)
        for child in (group, self._message, self._spinner, self._button):
            box.append(child)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def _reset(self) -> None:
        self._found = None
        self._format.set_visible(False)
        self._message.set_visible(False)
        self._button.set_label("Check video")

    def _ask(self, type_: str, payload: dict, then) -> None:
        self._button.set_sensitive(False)
        self._entry.set_sensitive(False)
        self._spinner.set_visible(True)

        def answered(reply: dict) -> None:
            self._button.set_sensitive(True)
            self._entry.set_sensitive(True)
            self._spinner.set_visible(False)
            if reply["ok"]:
                then(reply["payload"])
            else:
                self._say(error_text(reply["error_code"]))

        self._service.handle({"v": VERSION, "id": type_, "type": type_, "payload": payload}, answered)

    def _say(self, text: str) -> None:
        self._message.set_label(text)
        self._message.set_visible(True)

    def _submit(self) -> None:
        link = self._entry.get_text().strip()
        source = {"url": link, "page_url": link, "headers": {}}
        if not self._found:
            if link:
                self._ask("probe", source, self._show_formats)
            return
        choice = self._choices[self._format.get_selected()]
        found = {key: self._found[key] for key in ("site", "media_id", "title", "thumbnail_url")}
        found["title"], found["thumbnail_url"] = found["title"][:2000], found["thumbnail_url"][:8192]
        self._ask("enqueue", {**source, **found, "format": choice, "replace": self._found["existing"] is not None},
                  lambda _: self.close())

    def _show_formats(self, found: dict) -> None:
        self._found = found
        heights = [h for h in found["heights"] if h["height"] >= 10]
        self._choices = ["best", *(str(h["height"]) for h in heights), "audio"]
        names = ["Best", *(" · ".join(filter(None, [f"{h['height']}p", size_text(h["size"])])) for h in heights),
                 "Audio only"]
        self._format.set_model(Gtk.StringList.new(names))
        self._format.set_visible(True)
        again = found["existing"] is not None
        self._say(found["title"] + ("\nYou already have this video. Downloading again replaces the old file." if again else ""))
        self._button.set_label("Download again" if again else "Download")
