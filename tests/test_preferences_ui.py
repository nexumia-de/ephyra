"""Unsaved changes in the preferences (#117): the connection is saved with
a button and asks before the dialog closes, the upload folder is saved when
its page is left. Needs a display."""
import os
import threading

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402
from phosh_toolkit import upload_channel  # noqa: E402

from ephyra import keyring, settings  # noqa: E402
from ephyra.preferences import PreferencesDialog  # noqa: E402
from test_offline_ui import walk, window_for  # noqa: E402


def wait(seconds):
    """Let animations run: libadwaita ignores close() until the opening
    has begun on screen."""
    over = []
    GLib.timeout_add(int(seconds * 1000), over.append, True)
    run_until(lambda: over)


@pytest.fixture
def window(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.offline is not None and conn.state == "remote")
    yield window
    window.destroy()


@pytest.fixture
def dialog(window):
    dialog = PreferencesDialog(window)
    dialog.present(window)
    dialog.set_visible_page(dialog.connection_page)
    wait(0.5)
    yield dialog
    dialog.force_close()


def asked(window):
    run_until(lambda: isinstance(window.get_visible_dialog(), Adw.AlertDialog))
    return window.get_visible_dialog()


def answer(alert, response):
    wait(0.3)
    alert.set_close_response(response)
    alert.close()


def saved():
    return settings.Store().load()


def test_closing_with_a_changed_address_asks_first(window, dialog, demo):
    dialog.form.remote.set_text("https://new.example.org")
    dialog.close()
    alert = asked(window)
    assert alert.get_heading() == "Save Changes?"
    answer(alert, "cancel")
    run_until(lambda: window.get_visible_dialog() is dialog)
    assert dialog.form.remote.get_text() == "https://new.example.org"
    dialog.close()
    answer(asked(window), "discard")
    run_until(lambda: window.get_visible_dialog() is None)
    assert saved().remote_url == demo.url


def test_save_in_the_question_saves_and_closes(window, dialog, demo):
    dialog.form.home_networks.add("Home")
    dialog.close()
    answer(asked(window), "save")
    run_until(lambda: window.get_visible_dialog() is None)
    assert saved().home_networks == ["Home"] and saved().remote_url == demo.url


@pytest.mark.parametrize("by_button", (True, False))
def test_a_save_that_ends_under_the_question_closes_both(window, dialog, by_button):
    probe, go_on = dialog.form.probe, threading.Event()

    def slow(http):
        def ask(url, timeout):
            go_on.wait(10)
            return probe(http)(url, timeout)
        return ask
    dialog.form.probe = slow
    dialog.form.home_networks.add("Home")
    if by_button:
        dialog.connection_page.save_button.emit("clicked")
    else:
        dialog.close()
        answer(asked(window), "save")
        run_until(lambda: window.get_visible_dialog() is dialog)
    dialog.close()
    asked(window)
    wait(0.3)
    go_on.set()
    # Not left behind with a Discard that discards nothing.
    run_until(lambda: window.get_visible_dialog() is None)
    assert dialog.closed
    run_until(lambda: saved().home_networks == ["Home"])


def test_a_save_that_fails_keeps_the_dialog_and_says_why(window, dialog, demo):
    dialog.form.remote.set_text("http://127.0.0.1:9")
    dialog.set_visible_page(dialog.library_page)
    dialog.close()
    answer(asked(window), "save")
    run_until(lambda: dialog.form.server_message.text)
    assert window.get_visible_dialog() is dialog
    assert dialog.get_visible_page() is dialog.connection_page
    assert saved().remote_url == demo.url
    # Discarded while the server is asked: its answer saves nothing.
    dialog.form.remote.set_text(demo.url)
    dialog.form.home_networks.add("Home")
    probe, go_on, answered = dialog.form.probe, threading.Event(), []

    def slow(http):
        def ask(url, timeout):
            go_on.wait(10)
            answered.append(url)
            return probe(http)(url, timeout)
        return ask
    dialog.form.probe = slow
    dialog.connection_page.save_button.emit("clicked")
    dialog.close()
    answer(asked(window), "discard")
    run_until(lambda: window.get_visible_dialog() is None)
    go_on.set()
    run_until(lambda: answered)
    wait(0.5)
    assert saved().home_networks == []


def test_the_save_bar_shows_only_while_something_changed(window, dialog):
    page, form = dialog.connection_page, dialog.form
    bar, url = page.bar, form.remote.get_text()
    assert not bar.get_revealed() and dialog.get_can_close()
    form.remote.set_text(url + "/x")
    assert bar.get_revealed() and not dialog.get_can_close()
    form.remote.set_text(url)
    assert not bar.get_revealed() and dialog.get_can_close()
    # Every field of the form counts, also a Wi-Fi name not added yet.
    for change, undo in (
            (lambda: form.local.set_text("http://10.0.0.1"), lambda: form.local.set_text("")),
            (lambda: form.hosts_entry.set_text("a.org"), lambda: form.hosts_entry.set_text("")),
            (lambda: form.home_networks.add("Home"),
             lambda: form.home_networks._on_remove_network(None, "Home")),
            (lambda: form.choose_data(b"-----BEGIN", "a.pem"), form.certificate_rows.remove),
            (lambda: form.add_named.set_text("Cabin"), lambda: form.add_named.set_text(""))):
        change()
        assert bar.get_revealed()
        undo()
        assert not bar.get_revealed()
    form.add_named.set_text("Cabin")
    # In view without scrolling, and gone after saving.
    run_until(lambda: page.save_button.get_mapped() and page.save_button.get_height() > 0)
    ok, bounds = page.save_button.compute_bounds(dialog)
    assert ok and bounds.get_y() + bounds.get_height() <= dialog.get_height()
    page.save_button.emit("clicked")
    run_until(lambda: saved().home_networks == ["Cabin"])
    assert not bar.get_revealed() and dialog.get_can_close()
    dialog.close()
    run_until(lambda: window.get_visible_dialog() is None)


def test_the_account_is_first_on_the_connection_page(dialog):
    titles = [w.get_title() for w in walk(dialog.connection_page)
              if isinstance(w, Adw.PreferencesGroup)]
    assert titles == ["Account", "Server", "Home Network"]


def test_the_upload_folder_is_saved_when_its_page_is_left(window, dialog, webdav):
    dialog.set_visible_page(dialog.library_page)
    row = dialog.upload_folder.row
    assert row.is_ancestor(dialog.library_page) and row.get_subtitle() == "Not set up"
    libraries = [w for w in walk(dialog.library_page) if isinstance(w, Adw.ActionRow)
                 and w.get_title() in ("Library for Movies", "Library for Shows")]
    assert len(libraries) == 2 and not any(w.get_sensitive() for w in libraries)
    row.emit("activated")
    page, form = dialog.upload_folder.page, dialog.upload_folder.form
    run_until(form.address.get_mapped)
    wait(0.4)
    assert not isinstance(dialog.get_focus(), Gtk.Editable)
    form.address.set_text(webdav.url)
    form.user.set_text("me")
    form.password.set_text("secret")
    assert saved().upload_url == ""
    dialog.pop_subpage()
    run_until(lambda: page.get_parent() is None)
    run_until(lambda: saved().upload_url == webdav.url)
    assert upload_channel.Credentials(keyring.KEYRING).get() == ("me", "secret")
    run_until(lambda: window.offline.uploads.uploader.send.url == webdav.url + "/")
    assert row.get_subtitle() == webdav.url
    assert all(w.get_sensitive() for w in libraries)
    # An address that can't be used is kept in the form, not saved.
    row.emit("activated")
    run_until(form.address.get_mapped)
    form.address.set_text("ftp://nowhere")
    dialog.pop_subpage()
    run_until(lambda: page.get_parent() is None)
    assert row.get_subtitle().startswith("Not saved: ")
    assert saved().upload_url == webdav.url
    dialog.close()
    answer(asked(window), "save")
    run_until(form.address.get_mapped)      # back where it is wrong
    assert form.message.text and window.get_visible_dialog() is dialog
    # Closing right on the page saves too, without a question.
    wait(0.4)
    form.address.set_text(webdav.url + "/movies")
    dialog.close()
    run_until(lambda: window.get_visible_dialog() is None)
    run_until(lambda: saved().upload_url == webdav.url + "/movies")


def test_show_uploads_opens_the_upload_folder_without_the_keyboard(window):
    dialog = PreferencesDialog(window)
    dialog.show_uploads()
    dialog.present(window)
    run_until(dialog.upload_folder.form.address.get_mapped)
    wait(0.5)
    assert not isinstance(dialog.get_focus(), Gtk.Editable)
    # Changed and left with the window's close button: asked, not lost.
    dialog.form.remote.set_text("https://new.example.org")
    window.close()
    answer(asked(window), "cancel")
    dialog.force_close()


def test_the_dialog_still_closes_after_the_server_signed_out(window, dialog):
    window._stop_offline()
    dialog.upload_folder.form.address.set_text("https://dav.example.org")
    dialog.close()
    run_until(lambda: window.get_visible_dialog() is None)
    run_until(lambda: saved().upload_url == "https://dav.example.org")
