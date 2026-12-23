"""The buttons inside the toolkit's dialogs and rows act in the app: Report
a Problem, the video folders and the download folder (#168). The tests do
as the app does and hold no widget themselves, only the window does. From
PyGObject 3.56 on (the GNOME runtime) such a widget has no Python object
between two clicks, and with toolkit v0.22.0 the clicks of the first two
tests were lost; the third passed, as its row holds itself. With Ubuntu's
PyGObject 3.48, which CI has, all pass with v0.22.0 too; how to run them
with a newer one: docs/dev-environment.md. Needs a display."""
import gc
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402
from phosh_toolkit import feedback_dialog, folder_picker  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra.preferences import PreferencesDialog  # noqa: E402
from test_offline_ui import walk, window_for  # noqa: E402


@pytest.fixture
def window(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    yield window
    dialog = window.get_visible_dialog()
    if dialog is not None:
        dialog.force_close()
    window.destroy()


def names(widget):
    """What a user may call it: tooltip, label, title of a row."""
    yield widget.get_tooltip_text()
    if isinstance(widget, Gtk.Button):
        yield widget.get_label()
    if isinstance(widget, Adw.PreferencesRow):
        yield widget.get_title()


def find(widget, kind, name):
    return next((w for w in walk(widget) if isinstance(w, kind) and name in names(w)), None)


def in_dialog(window, kind, name, row=None):
    """The widget with this name in the open dialog, or in its row `row`.
    Afterwards nothing here holds another widget of the dialog."""
    inside = window.get_visible_dialog()
    if row is not None:
        inside = find(inside, Adw.PreferencesRow, row)
    found = find(inside, kind, name)
    del inside
    gc.collect()
    return found


def test_report_a_problem_opens_the_filled_in_form(app, window, monkeypatch):
    opened = []
    monkeypatch.setitem(feedback_dialog.ReportDialog.__init__.__kwdefaults__, "opener",
                        lambda _window, url: opened.append(url))
    app.activate_action("report-problem", None)
    run_until(lambda: isinstance(window.get_visible_dialog(), feedback_dialog.ReportDialog))
    in_dialog(window, Adw.ActionRow, "Create a Token").emit("activated")
    assert opened == [feedback_dialog.TOKEN_PAGE]
    in_dialog(window, Adw.EntryRow, "Title").set_text("No sound")
    in_dialog(window, Gtk.Button, "Open on GitHub").emit("clicked")
    assert len(opened) == 2
    assert opened[1].startswith("https://github.com/nexumia-de/ephyra/issues/new?")
    assert "title=No+sound" in opened[1]


def test_a_video_folder_is_added_and_removed(window, tmp_path, monkeypatch):
    folder = tmp_path / "Card Videos"
    folder.mkdir()
    monkeypatch.setattr(folder_picker, "choose_folders",
                        lambda _parent, _title, done, **_: done([str(folder)]))
    account = window.connection.account
    PreferencesDialog(window).present(window)
    in_dialog(window, Gtk.Button, "Add Folder…").emit("clicked")
    assert account.video_folders == [str(folder)]
    in_dialog(window, Gtk.Button, "Remove Folder", row=folder.name).emit("clicked")
    assert account.video_folders == []
    assert in_dialog(window, Adw.ActionRow, folder.name) is None
    run_until(lambda: not window.offline.videos.scanning)


def test_the_download_folder_goes_back_to_the_app(window, tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    window.offline.downloads.folder = str(folder)
    PreferencesDialog(window).present(window)
    in_dialog(window, Gtk.Button, "Use App Folder").emit("clicked")
    assert not window.offline.downloads.folder
