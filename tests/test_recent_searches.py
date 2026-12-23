"""The last searches on the empty search page (issue #134,
docs/design.md rule 4). Needs a display."""
import json
import logging
import time

import pytest

from conftest import run_until
from pointer import Pointer
from test_offline_ui import labels, walk, window_for  # skips without a display
from test_home_ui import cards, flows, show_all
from test_marks_ui import toasts  # noqa: F401
from test_search_ui import full  # noqa: F401

from gi.repository import Adw, Gtk  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import recent_searches, settings  # noqa: E402


def test_the_newest_five_each_once():
    assert recent_searches.merged(["Tide"], ["harbour", "TIDE"]) == ["Tide", "harbour"]
    assert recent_searches.merged(["6"], list("54321")) == list("65432")
    assert recent_searches.merged([], []) == []


def test_an_account_file_without_the_field_opens(tmp_path):
    path = tmp_path / "account.json"
    old = {"remote_url": "https://example.org", "user_id": "u", "server_id": "s",
           "device_id": "d", "library_options": {"l": {"sort": "SortName"}}}
    path.write_text(json.dumps({"version": 1, "account": old}))
    store = settings.Store(path)
    account = store.load()
    assert account.recent_searches == [] and account.signed_in
    account.recent_searches = ["tide"]
    store.save(account)
    again = store.load()
    assert again.recent_searches == ["tide"]
    assert {key: getattr(again, key) for key in old} == old


def opened(app, server, monkeypatch, terms=()):
    window, conn = window_for(app, server, monkeypatch)
    conn.account.recent_searches = list(terms)
    run_until(lambda: conn.state == REMOTE and window.main is not None)
    window.show_search()
    return window, conn, window.nav.get_visible_page()


def shown(page):
    return page.stack.get_visible_child_name()


def titles(page):
    return [w.get_title() for w in walk(page.recent)
            if isinstance(w, Adw.ActionRow)]


def saved():
    return settings.Store().load().recent_searches


def search(page, term):
    page.entry.set_text(term)
    page._on_changed()
    run_until(lambda: shown(page) == "results", 10)


def back(window, page):
    window.nav.pop()
    assert window.nav.get_visible_page() is page


def button(page):
    return next(w for w in walk(page.recent) if isinstance(w, Gtk.Button)
                and w.get_label() == "Clear")


def test_a_term_is_kept_once_something_is_opened_from_it(app, full, monkeypatch):  # noqa: F811
    window, _conn, page = opened(app, full, monkeypatch)
    assert shown(page) == "start"
    search(page, "tide")
    page.entry.set_text("")
    page._on_changed()
    assert shown(page) == "start" and saved() == []
    # A result, then a Show All page.
    search(page, "tide 000")
    flow = flows(page)["Movies"]
    flow.emit("child-activated", cards(flow)[0])
    assert saved() == ["tide 000"]
    back(window, page)
    search(page, "tide")
    show_all(page, "Episodes").emit("clicked")
    assert saved() == ["tide", "tide 000"]
    back(window, page)
    # The same again, written differently, moves to the top.
    search(page, "TIDE 000")
    flow = flows(page)["Movies"]
    flow.emit("child-activated", cards(flow)[0])
    back(window, page)
    page.entry.set_text("")
    page._on_changed()
    assert shown(page) == "recent" and titles(page) == ["TIDE 000", "tide"]
    window.destroy()


@pytest.fixture
def pointer():
    try:
        found = Pointer()
    except OSError as e:
        pytest.skip(f"no pointer to move: {e}")
    yield found
    found.close()


def settle(seconds=0.3):
    end = time.monotonic() + seconds
    run_until(lambda: time.monotonic() > end)


def test_a_tap_searches_again(app, full, monkeypatch, pointer):  # noqa: F811
    # Markup in a term is only text.
    window, conn, page = opened(app, full, monkeypatch, ["<b>R&B", "tide"])
    assert shown(page) == "recent"
    assert titles(page) == ["<b>R&B", "tide"] and "<b>R&B" in labels(page.recent)
    row = page.recent.rows[1]
    run_until(lambda: row.get_mapped() and row.get_width() > 0
              and window.nav.get_visible_page() is page
              and window.get_focus() is not None)
    settle()
    pointer.move(row, 60, 20)
    settle()
    pointer.press()
    settle()
    pointer.release()
    run_until(lambda: shown(page) == "results", 10)
    settle()
    # The field has no focus, or the keyboard would cover the results.
    focus = window.get_focus()
    assert focus is None or not focus.is_ancestor(page.entry)
    assert page.entry.get_text() == "tide"
    # Looking is not opening: the order stays.
    assert conn.account.recent_searches == ["<b>R&B", "tide"]
    window.destroy()


def test_clear_can_be_undone(app, demo, monkeypatch, toasts):  # noqa: F811
    window, conn, page = opened(app, demo, monkeypatch, ["one", "two"])
    button(page).emit("clicked")
    assert shown(page) == "start" and saved() == []
    toast, = toasts
    assert (toast.get_title(), toast.get_button_label()) == (
        "Recent searches cleared", "Undo")
    # A search kept meanwhile stays the newest; the page was opened anew.
    window.nav.pop()
    run_until(lambda: page.get_parent() is None)
    recent_searches.keep(conn, "three")
    window.show_search()
    page = window.nav.get_visible_page()
    toast.emit("button-clicked")
    assert saved() == ["three", "one", "two"]
    assert titles(page) == ["three", "one", "two"]
    window.destroy()


def test_sign_out_forgets_them_for_good(app, demo, monkeypatch, toasts):  # noqa: F811
    window, conn, page = opened(app, demo, monkeypatch, ["one"])
    button(page).emit("clicked")
    recent_searches.keep(conn, "two")
    conn.sign_out()
    window.show_setup()
    assert saved() == []
    # An Undo still on screen brings nothing back.
    toasts[0].emit("button-clicked")
    assert saved() == [] and conn.account.recent_searches == []
    window.destroy()


def test_terms_are_not_logged(app, full, monkeypatch, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    window, _conn, page = opened(app, full, monkeypatch)
    search(page, "tide 000")
    flow = flows(page)["Movies"]
    flow.emit("child-activated", cards(flow)[0])
    assert saved() == ["tide 000"] and "tide" not in caplog.text.lower()
    window.destroy()
