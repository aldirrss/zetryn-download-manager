"""Drives the real window. Run by test_window.py on a virtual display with its own data folders."""

import os
import subprocess
import sys
import time
from pathlib import Path

if not os.environ.get("ZDM_DATA_DIR"):  # It clears the list, so it must never see a real one.
    sys.exit("set ZDM_DATA_DIR to an empty test folder")
sys.path.insert(0, str(Path(__file__).parents[2] / "app"))
from zdm import main  # noqa: E402
from zdm.models import Job, State  # noqa: E402
from zdm.store import Store  # noqa: E402
from zdm.ui import presentation  # noqa: E402
from gi.repository import Adw, GLib, Gtk  # noqa: E402

MB = 1024**2
folder = main.DATA_DIR
folder.mkdir(parents=True, exist_ok=True)
if (folder / "zdm.db").exists():
    sys.exit("the test folder already holds a list")
finished = folder / "Night market tour [3].mp4"
finished.write_bytes(b"0" * 1000)


def job(number, title, state, **extra):
    return Job(source_url=f"http://127.0.0.1:9/{number}", page_url="http://127.0.0.1:9/", media_id=str(number),
               site=extra.pop("site", "youtube.com"), title=title, state=state,
               created_at=time.time() - number * 9000, **extra)


store = Store(main.DATA_DIR / "zdm.db")
for saved in [job(1, "How bridges are built", State.PAUSED, progress=0.41, size=812 * MB),
              job(2, "Rain sounds for sleeping", State.PAUSED, format_choice="audio", progress=0.1, size=64 * MB),
              job(3, "Night market tour", State.DONE, site="tiktok.com", output_path=str(finished), size=48 * MB),
              job(4, "Questions & answers, part 2", State.FAILED, site="bilibili.tv", error_code="login_required")]:
    store.save(saved)
store.close()

app = main.Application()
problems = []


def check(what, actual, expected):
    if actual != expected:
        problems.append(f"{what}: {actual!r} instead of {expected!r}")


def snap(name):
    if target := os.environ.get("ZDM_SHOTS"):
        subprocess.run(["import", "-window", "root", f"{target}/{name}.png"], check=True)


def enabled(window):
    names = ("open", "folder", "page", "copy-error", "resume", "stop", "stop-all", "delete", "clear-finished")
    return {name for name in names if window.lookup_action(name).get_enabled()}


def select(window, title):
    table = window._table
    table.selection.unselect_all()
    for position in range(table.sorted.get_n_items()):
        if table.sorted.get_item(position).job.title == title:
            table.selection.select_item(position, True)


def steps():
    window, queue = app.get_active_window(), app.queue
    counts = lambda: {key: int(label.get_label()) for key, label in window._counts.items()}  # noqa: E731
    check("counts", counts(), {"all": 4, "video": 3, "audio": 1, "unfinished": 2, "finished": 1, "failed": 1})
    check("newest first", window._table.sorted.get_item(0).job.title, "How bridges are built")
    check("nothing selected", enabled(window), {"clear-finished"})
    select(window, "Night market tour")
    check("finished job", enabled(window), {"open", "folder", "page", "delete", "clear-finished"})
    snap("window")
    yield
    paused = next(job for job in queue.jobs() if job.media_id == "1")
    paused.state, paused.speed, paused.progress = State.DOWNLOADING, 4.2 * MB, 0.68
    queue._notify("updated", paused)
    select(window, paused.title)
    check("running job", enabled(window), {"stop", "stop-all", "page", "delete", "clear-finished"})
    check("status bar", window._running.get_label(), "1 downloading   4.2 MB/s")
    yield
    snap("running")
    window._show_context_menu(window._table, 200, 60)
    yield
    snap("menu")
    menu = window._context
    scroll = menu.get_child()
    while not isinstance(scroll, Gtk.ScrolledWindow):
        scroll = scroll.get_first_child()
    bar = scroll.get_vadjustment()
    check("menu fits without scrolling", bar.get_upper() - bar.get_page_size(), 0)
    menu.popdown()
    yield
    window._categories.select_row(window._categories.get_row_at_index(4))
    check("finished category", window._table.sorted.get_n_items(), 1)
    check("time left", presentation.time_text(presentation.time_left(paused)), "1 min 2 s")
    paused.state, paused.speed = State.DONE, None
    queue._notify("updated", paused)
    check("a job that finishes moves here", window._table.sorted.get_n_items(), 2)
    queue.clear_finished()
    yield
    check("cleared", counts()["all"], 2)
    check("empty page", window._pages.get_visible_child_name(), "empty")
    check("file is kept", finished.exists(), True)
    snap("empty")
    window._categories.select_row(window._categories.get_row_at_index(0))
    window._table.selection.select_all()
    window.activate_action("win.delete")
    yield
    snap("delete")
    check("delete question", isinstance(window.get_visible_dialog(), Adw.AlertDialog), True)
    window.get_visible_dialog().close()
    yield
    window.activate_action("win.options")
    yield
    snap("options")
    window.get_visible_dialog().close()
    yield
    window.activate_action("win.add")
    yield
    snap("add")
    window.get_visible_dialog().close()
    yield
    window.activate_action("win.about")
    yield
    window.get_visible_dialog().close()
    window.close()
    yield
    check("window closed", app.get_active_window(), None)
    check("listener removed", window._on_change in queue._listeners, False)
    yield from asking(queue)


def ask(number, **extra):
    """Ask about a new download as a click in Chrome does. Return its window and what was answered."""
    answers = []
    new = job(number, "Harbour at dawn", State.QUEUED, **extra)
    heights = [{"height": 1080, "size": 300 * MB}, {"height": 720, "size": 142 * MB}]
    check("asks", app._ask_first(new, heights, answers.append), True)
    return new, app.get_active_window(), answers


def asking(queue):
    root = Path(app.settings.output_root)
    new, question, answers = ask(5, format_choice="720")
    yield
    snap("file-info")
    check("only the question opens", app.main_window(), None)
    check("suggested name", question._name.get_text(), "Harbour at dawn [5]")
    check("suggested folder", new.folder, str(root / "videos/youtube.com"))
    check("details", question._details.get_label().startswith("720p     Size: 142 MB     Free: "), True)
    check("nothing to remember yet", question._remember.get_sensitive(), False)
    question._category.set_selected(1)
    check("audio", (new.format_choice, new.folder), ("audio", str(root / "audio/youtube.com")))
    check("audio name", question._name.get_text(), "Harbour at dawn (audio) [5]")
    question._category.set_selected(0)
    check("back to video", (new.format_choice, question._name.get_text()), ("720", "Harbour at dawn [5]"))

    ours = folder / "chosen"
    ours.mkdir()
    (ours / "Holiday.mp4").write_text("mine")
    question._folder.set_text(str(ours))
    for typed, fine in (("", False), ("Holiday", False), ("Holiday.mp4", False), ("Holiday 2.mp4", True)):
        question._name.set_text(typed)
        check(f"name {typed!r}", question._start.get_sensitive(), fine)
        check(f"complaint about {typed!r}", question._problem.get_visible(), not fine)
        if typed == "Holiday":
            yield
            snap("file-info-problem")
    for typed in ("", "relative", "/proc/nope", str(finished), "/tmp/$HOME"):
        question._folder.set_text(typed)
        check(f"folder {typed!r}", question._later.get_sensitive(), False)
    question._folder.set_text(str(ours))
    question._remember.set_active(True)
    question._start.emit("clicked")
    yield
    check("started", answers, [True])
    check("choice", (new.folder, new.output_root, new.file_name), (str(ours), str(ours), "Holiday 2"))
    check("question closed", app.get_active_window(), None)
    check("remembered", app.settings.folders["video"]["folder"], str(ours))

    new, question, answers = ask(6)
    _, second, _ = ask(6, format_choice="720")
    yield
    check("asking again replaces the question", app.get_windows(), [second])
    check("remembered folder is suggested", new.folder, str(ours))
    second.close()
    yield
    check("cancelled", (answers, len(queue.jobs())), ([], 2))

    new, question, answers = ask(7)
    question._folder.set_text(str(root / "videos/youtube.com"))
    question._remember.set_active(True)
    question._later.emit("clicked")
    yield
    check("later", (answers, new.file_name), ([False], ""))
    check("the usual folder is not pinned to one site", app.settings.folders, {})
    app.settings.ask_first = False
    check("does not ask", app._ask_first(new, [], answers.append), False)


run = steps()


def advance():
    try:
        next(run)
        return True
    except StopIteration:
        pass
    except Exception as error:  # noqa: BLE001
        problems.append(repr(error))
    app.quit()
    return False


GLib.timeout_add(700, lambda: GLib.timeout_add(500, advance) and False)
app.run(["zdm"])
print("\n".join(problems) or "window works")
