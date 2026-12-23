"""Without the server the pages say so in plain words, with the technical
message behind Details (issue #127, docs/design.md rule 8). Needs a
display."""
import pytest

from conftest import run_until
from test_offline_ui import labels, walk, window_for  # skips without a display

from gi.repository import Gtk  # noqa: E402
from phosh_toolkit.http import (AUTH, NETWORK, PROXY_LOGIN, SERVER, TLS,  # noqa: E402
                                HttpError)
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import errors  # noqa: E402
from ephyra.connection import OFFLINE  # noqa: E402

UNREACHABLE = "The server can’t be reached"
REFUSED = "Could not connect to 127.0.0.1: Connection refused"


def button(widget, text):
    return next((b for b in walk(widget) if isinstance(b, Gtk.Button)
                 and text in (b.get_label(), *labels(b))), None)


def again(page):
    """Try Again; the pinned toolkit still calls it Retry (#143)."""
    return button(page, "Try Again") or button(page, "Retry")


def revealed(widget, text):
    """Whether the label with `text` is behind an open revealer."""
    label = next(w for w in walk(widget) if isinstance(w, Gtk.Label)
                 and w.get_label() == text)
    return label.get_ancestor(Gtk.Revealer).get_reveal_child()


@pytest.mark.parametrize("error, message, details", [
    (HttpError(NETWORK, REFUSED), UNREACHABLE, REFUSED),
    (HttpError(TLS, "Secure connection failed: x"), UNREACHABLE,
     "Secure connection failed: x"),
    (HttpError(SERVER, "Server error 502", 502), UNREACHABLE, "Server error 502"),
    # These were answers, or say what to do.
    (HttpError(SERVER, "Server error 500", 500), "Server error 500", ""),
    (HttpError(AUTH, "Signed out by the server", 401), "Signed out by the server", ""),
    (HttpError(PROXY_LOGIN, "The proxy asks for its own login"),
     "The proxy asks for its own login", ""),
    (OSError("Disk full"), "Disk full", ""),
])
def test_what_an_error_says(error, message, details):
    assert (errors.message(error), errors.details(error)) == (message, details)


def test_an_error_inside_a_sentence():
    assert errors.because("Can’t undo", HttpError(NETWORK, REFUSED)) == \
        "Can’t undo: the server can’t be reached"
    assert errors.because("Can’t undo", OSError("Disk full")) == "Can’t undo: Disk full"


def test_the_first_page_without_the_server(app, demo, monkeypatch):
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch)
    stack = window.main.stack
    run_until(lambda: stack.get_visible_child_name() == "error", 10)
    page = stack.get_visible_child()
    assert page.get_description() == UNREACHABLE
    technical = str(conn.error)
    assert technical != UNREACHABLE and not revealed(page, technical)
    button(page, "Details").set_active(True)
    assert revealed(page, technical)
    assert again(page) is not None
    window.destroy()


def test_home_says_the_server_is_not_there(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: "home" in window.main.content_pages)
    home = window.main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    home._sections = {}
    home.set_visible_child_name("loading")

    def refused(*_args, **_kwargs):
        raise HttpError(NETWORK, REFUSED)
    monkeypatch.setattr(conn.jellyfin, "resume", refused)
    home.load()
    run_until(lambda: home.get_visible_child_name() == "error")
    page = home.get_visible_child()
    assert page.get_description() == UNREACHABLE and not revealed(page, REFUSED)
    window.destroy()


def test_search_when_the_connection_breaks_and_the_phone_has_nothing(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == REMOTE and window.main is not None)
    window.show_search()
    search = window.nav.get_visible_page()

    def look_for(term):
        search.entry.set_text(term)
        search._on_changed()
    demo.down = True
    # The request that notices it, and the next one, already offline.
    for term in ("tide", "tides"):
        look_for(term)
        run_until(lambda: search.stack.get_visible_child_name() == "error", 10)
        page = search.stack.get_visible_child()
        assert page.get_description() == UNREACHABLE
    assert conn.state == OFFLINE
    # Still gone, then back: Try Again looks for the server first.
    again(page).emit("clicked")
    assert search.stack.get_visible_child_name() == "loading"
    run_until(lambda: search.stack.get_visible_child_name() == "error", 10)
    demo.down = False
    look_for("harbour")
    again(search.stack.get_visible_child()).emit("clicked")
    run_until(lambda: search.stack.get_visible_child_name() == "results", 10)
    assert conn.state == REMOTE
    window.destroy()


def test_offline_search_without_hits_names_where_it_looked(app, demo, monkeypatch):
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: conn.state == OFFLINE)
    window.show_search()
    search = window.nav.get_visible_page()
    search.entry.set_text("nothing like it")
    search._on_changed()
    assert search.stack.get_visible_child_name() == "empty"
    assert search.empty.get_description() == "Offline · Only this device was searched"
    window.destroy()
