"""Uploads through the real widgets (docs/uploads.md): the button of a
film that is only on the phone, choosing the library, the Downloads page
and the preferences. Needs a display."""
import os
import time

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402
from phosh_toolkit import upload_channel  # noqa: E402

from ephyra import keyring, settings  # noqa: E402
from ephyra.preferences import PreferencesDialog  # noqa: E402
from ephyra.upload_library import LibraryDialog  # noqa: E402
from ephyra.videos import uploads  # noqa: E402
from test_local_videos import tree  # noqa: E402,F401
from test_offline_ui import by_label, labels, walk, window_for  # noqa: E402


@pytest.fixture
def window(app, demo, monkeypatch, tree, webdav):  # noqa: F811
    monkeypatch.setattr(uploads.download_network, "metered", lambda: False)
    store = settings.Store()
    account = store.load()
    account.video_folders, account.video_default_on = [str(tree)], False
    account.upload_url = webdav.url
    store.save(account)
    window, _conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.offline is not None and window.offline.videos_matched
              and window.offline.videos.has_videos() and window.main.views)
    yield window
    window.destroy()


def page_of(window, name):
    videos = window.offline.videos
    item = next(i for i in videos.by_id.values() if i["Name"] == name)
    window.show_item(item)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    return item, page


def library_dialog(window):
    """The open LibraryDialog, half a second after it came: libadwaita
    ignores close() until the opening has begun on screen."""
    run_until(lambda: isinstance(window.get_visible_dialog(), LibraryDialog))
    ready = time.monotonic() + 0.5
    run_until(lambda: time.monotonic() > ready)
    return window.get_visible_dialog()


def press(page, label):
    run_until(lambda: by_label(page, label) is not None)
    button = by_label(page, label).get_parent()
    assert button.get_sensitive()
    button.emit("clicked")


def test_the_first_upload_asks_for_the_library(window, webdav, demo):
    heat, page = page_of(window, "Heat")
    press(page, "Upload to Server")
    run_until(lambda: isinstance(window.get_visible_dialog(), LibraryDialog))
    dialog = window.get_visible_dialog()
    # The folder is the library's own on the server, from the admin's list.
    run_until(lambda: dialog.folder.get_text() == "movies")
    dialog.folder.set_text("films")
    dialog.button.emit("clicked")
    run_until(lambda: "There is no folder “films”" in dialog.message.text)
    assert window.offline.uploads.library("movies") is None
    dialog.folder.set_text("movies")
    assert not dialog.message.text
    dialog.button.emit("clicked")
    run_until(lambda: by_label(page, "Uploaded") is not None)
    assert (webdav.root / "movies/Heat (1995)/Heat (1995).mkv").is_file()
    assert not by_label(page, "Uploaded").get_parent().get_sensitive()
    # The next film asks nothing.
    alien, page = page_of(window, "Alien")
    press(page, "Upload to Server")
    run_until(lambda: window.offline.uploads.state(alien["Id"])[0] == uploads.UPLOADED)
    # Once the server lists it, the page says so.
    window.offline.videos.set_matches({heat["Id"]: "a", alien["Id"]: "b"})
    assert by_label(page, "On Your Server") is not None
    assert "On this phone and your server" in labels(page)


def test_a_dialog_closed_during_the_check_uploads_nothing(window, monkeypatch):
    heat, page = page_of(window, "Heat")
    press(page, "Upload to Server")
    dialog, waiting = library_dialog(window), []
    uploads_ = window.offline.uploads
    monkeypatch.setattr(uploads_, "set_library", lambda *args: waiting.append(args[3]))
    dialog.button.emit("clicked")
    dialog.close()
    run_until(lambda: window.get_visible_dialog() is None)
    waiting[0](None)    # the slow server's answer: the folder is there
    assert uploads_.state(heat["Id"])[0] == uploads.NONE


def test_the_queue_is_on_the_downloads_page(window, webdav):
    window.offline.conn.account.upload_libraries = {
        "tvshows": {"id": "s", "name": "Shows", "folder": "shows"}}
    window.show_downloads()
    downloads = window.main.content_pages["downloads"]
    run_until(downloads.get_mapped)
    assert downloads.get_visible_child_name() == "empty"
    window.offline.uploads.uploader.set_allowed(False)
    series, page = page_of(window, "Loose Show")
    press(page, "Upload Series to Server")
    run_until(lambda: by_label(page, "Waiting to Upload") is not None)
    window.nav.pop()
    run_until(lambda: downloads.get_visible_child_name() == "list")
    found = " ".join(labels(downloads))
    assert "Loose Show" in found and "Waiting for a network that is allowed" in found
    cancel = next(w for w in walk(downloads.uploads) if isinstance(w, Gtk.Button)
                  and w.get_tooltip_text() == "Cancel Upload")
    cancel.emit("clicked")
    run_until(lambda: downloads.get_visible_child_name() == "empty")
    assert not list((webdav.root / "shows").iterdir())


def test_without_an_address_the_button_leads_to_the_preferences(window):
    window.connection.account.upload_url = ""
    _item, page = page_of(window, "Heat")
    press(page, "Upload to Server")
    run_until(lambda: isinstance(window.get_visible_dialog(), Adw.AlertDialog))
    window.get_visible_dialog().emit("response", "open")
    run_until(lambda: isinstance(window.get_visible_dialog(), PreferencesDialog))
    dialog = window.get_visible_dialog()
    assert dialog.get_visible_page() is dialog.connection_page


def test_the_upload_folder_is_saved_with_the_connection(window, webdav):
    dialog = PreferencesDialog(window)
    dialog.show_uploads()
    dialog.present(window)
    form = dialog.upload_folder.form
    assert form.address.get_text() == webdav.url
    form.address.set_text("ftp://nowhere")
    dialog.save.emit("clicked")
    assert form.message.text and dialog.save.get_sensitive()
    form.address.set_text(webdav.url + "/movies")
    form.user.set_text("me")
    form.password.set_text("secret")
    dialog.save.emit("clicked")
    account = window.connection.account
    run_until(lambda: account.upload_url == webdav.url + "/movies")
    assert settings.Store().load().upload_url == webdav.url + "/movies"
    assert upload_channel.Credentials(keyring.KEYRING).get() == ("me", "secret")
    assert window.offline.uploads.uploader.send.url == webdav.url + "/movies/"
    # The library's dialog above the preferences saves too.
    row = next(w for w in walk(dialog) if isinstance(w, Adw.ActionRow)
               and w.get_title() == "Film Library")
    row.emit("activated")
    library = library_dialog(window)
    library.folder.set_text("")
    library.button.emit("clicked")
    run_until(lambda: window.get_visible_dialog() is dialog)
    assert window.offline.uploads.library("movies")["folder"] == ""
    # The libraries on the Library page, and the network.
    text = labels(dialog)
    assert "Film Library" in text and "Series Library" in text and "Not chosen" in text
    dialog.close()
