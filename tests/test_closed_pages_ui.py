"""Closed pages and dialogs are freed (#160, docs/closed-pages.md): each
kind is opened over the demo server, closed as the user does, and then
nothing of it may be left. GTK's own weak references watch the widgets, as
a Python one may be dead while its widget is still shown (toolkit docs).
What this does not show: the memory of a phone. Needs a display."""
import gc
import os
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk  # noqa: E402
from phosh_toolkit import closing  # noqa: E402
from phosh_toolkit.http import NETWORK, Client, HttpError  # noqa: E402

from ephyra import favorites, keyring, settings  # noqa: E402
from ephyra.demo import PASSWORD  # noqa: E402
from ephyra.preferences import PreferencesDialog  # noqa: E402
from ephyra.upload_library import LibraryDialog  # noqa: E402
from ephyra.videos.catalog import CONTINUE_WATCHING, NEXT_UP  # noqa: E402
from test_offline_ui import walk, window_for  # noqa: E402

# 30 s: no player goes on or closes by itself during a test.
TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"
MOVIE = "97ad993bf16905897954eb9e2fcd41cb"
SERIES = "3005f49a4acf9e2325113a48321293a9"
SEASON = "56a3efedb71da8708a03fab04616ab8c"
EPISODE = "7cdc6aaa219a0375166473e2c4e46d98"
ALBUM = "2a33ffb1b642d37b6a4aedc133886b96"
TIMES = 3


@pytest.fixture
def window(app, demo, monkeypatch):
    demo.media = TRACKS.read_bytes()
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == "remote" and window.main.views)
    run_until(lambda: window.main.stack.get_visible_child_name() == "home")
    with owning_main_context():
        yield window
        page = window.nav.get_visible_page()
        if hasattr(page, "stopped"):
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


@pytest.fixture
def gate(monkeypatch):
    """While it is clear, the server's answers wait."""
    gate, request = threading.Event(), Client.request
    gate.set()

    def slow(self, *args, **kwargs):
        gate.wait(20)
        return request(self, *args, **kwargs)
    monkeypatch.setattr(Client, "request", slow)
    yield gate
    gate.set()


def wait(seconds):
    end = time.monotonic() + seconds
    run_until(lambda: time.monotonic() > end)


def opened(dialog):
    """Wait until `dialog` has slid in: libadwaita 1.5 forgets a close()
    that comes earlier, or never frees the dialog after it. Counted in
    frames, as the animation is: on a busy machine 0.4 s may pass with two
    frames drawn, so one counts for 50 ms at most."""
    drawn, last = 0, None

    def tick(_dialog, clock):
        nonlocal drawn, last
        now = clock.get_frame_time()
        drawn += min(now - last, 50_000) if last is not None else 0
        last = now
        return drawn < 400_000
    dialog.add_tick_callback(tick)
    run_until(lambda: drawn >= 400_000)


def parts(widget):
    """(type, weak reference) of `widget` and everything in it."""
    return [(type(w).__name__, w.weak_ref()) for w in walk(widget)]


def left(refs):
    """What is still there after a while."""
    end = time.monotonic() + 10
    # Not a collection for every turn of the main loop: they are slow.
    while any(ref() is not None for _name, ref in refs) and time.monotonic() < end:
        wait(0.1)
        gc.collect()
    return Counter(name for name, ref in refs if ref() is not None)


def shown(window, name="content"):
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == name)
    return page


# --- pages ---------------------------------------------------------------

def item(item_id):
    def open_page(window, demo):
        window.show_item(demo.items[item_id])
        shown(window)
    return open_page


def search(window, _demo):
    window.show_search()
    window.nav.get_visible_page().entry.set_text("the")
    shown(window, "results")


def recent_searches(window, _demo):
    window.connection.account.recent_searches = ["the", "tide"]
    window.show_search()
    shown(window, "recent")


def search_group(window, demo):
    from ephyra.search_group_page import SearchGroupPage
    search(window, demo)
    page = window.nav.get_visible_page()
    window.nav.push(SearchGroupPage(window, "the", page.groups[0]))


def shelf(window, _demo):
    window.show_shelf(CONTINUE_WATCHING)
    shown(window)


def favorites_shelf(window, demo):
    demo.items[MOVIE].setdefault("UserData", {})["IsFavorite"] = True
    window.show_favorites(favorites.GROUPS[0])
    shown(window)


def genre(window, demo):
    window.show_genre("movies", demo.items[MOVIE]["Genres"][0])
    page = window.nav.get_visible_page()
    run_until(lambda: page.library.get_visible_child_name() == "content")


def player(window, demo):
    window.play(demo.items[MOVIE])
    page = window.nav.get_visible_page()
    run_until(lambda: page.started, 20)
    page.seek_bar._show_time(5)     # puts the time and the picture over the video
    assert page.preview.picture.get_parent() is page.overlay
    page.open_settings()
    page.close_settings()


def music(window, demo):
    item(ALBUM)(window, demo)
    page = window.nav.get_visible_page()
    page._play(page.tracks[0], 0)
    page = window.nav.get_visible_page()
    run_until(lambda: page.started, 20)


PAGES = {"film": item(MOVIE), "series": item(SERIES), "season": item(SEASON),
         "episode": item(EPISODE), "album": item(ALBUM), "search": search,
         "recent-searches": recent_searches, "search-group": search_group,
         "shelf": shelf, "favorites": favorites_shelf, "genre": genre,
         "player": player, "music": music}


def close_pages(window):
    """The weak references of the pages over the main one, which go back
    one by one."""
    refs = []
    while window.nav.get_visible_page() is not window.main:
        page = window.nav.get_visible_page()
        refs += parts(page)
        window.nav.pop()
        # A page of the same tag can't be opened while it slides out.
        run_until(lambda: page.get_parent() is None)
    return refs


@pytest.mark.parametrize("name", PAGES)
def test_a_closed_page_is_freed(window, demo, name):
    refs = []
    for _ in range(TIMES):
        PAGES[name](window, demo)
        refs += close_pages(window)
    assert len(refs) > TIMES
    assert not left(refs)


@pytest.mark.parametrize("open_page", [
    lambda w, d: w.show_item(d.items[MOVIE]),
    lambda w, d: w.show_item(d.items[SERIES]),
    lambda w, d: w.show_shelf(NEXT_UP),
    lambda w, d: w.show_favorites(favorites.GROUPS[0]),
    lambda w, d: w.show_genre("movies", d.items[MOVIE]["Genres"][0]),
    lambda w, d: (w.show_search(), w.nav.get_visible_page().entry.set_text("the"),
                  w.nav.get_visible_page()._search()),
    lambda w, d: w.play(d.items[MOVIE])],
    ids=["film", "series", "shelf", "favorites", "genre", "search", "player"])
def test_a_page_closed_before_its_answer_is_freed(window, demo, gate, open_page, capfd):
    """The answer finds the page without its content and leaves it so."""
    refs = []
    for _ in range(TIMES):
        gate.clear()
        open_page(window, demo)
        page = window.nav.get_visible_page()
        refs += close_pages(window)
        run_until(lambda: closing.closed(page))
        del page
        gate.set()
        wait(0.3)
    assert not left(refs)
    # What the main loop's callbacks raise is only printed.
    assert "Traceback" not in capfd.readouterr().err


def test_a_replaced_player_is_freed(window, demo):
    """The next track takes the place of the player before."""
    music(window, demo)
    refs = []
    for _ in range(2):
        page = window.nav.get_visible_page()
        refs += parts(page)
        window.set_focus(None)      # phosh-toolkit#232, see below
        page.play_track(1)
        page = window.nav.get_visible_page()
        run_until(lambda: page.started, 20)
    del page
    assert not left(refs)


# --- dialogs ---------------------------------------------------------------

def preferences(window):
    return PreferencesDialog(window)


def connection_page(window):
    dialog = PreferencesDialog(window)
    dialog.set_visible_page(dialog.connection_page)
    return dialog


def upload_folder(window):
    """Closed with its subpage open."""
    dialog = PreferencesDialog(window)
    dialog.show_uploads()
    return dialog


def upload_folder_left(window):
    dialog = PreferencesDialog(window)
    dialog.show_uploads()
    dialog.present(window)
    wait(0.4)
    dialog.pop_subpage()
    return dialog


def library(window):
    return LibraryDialog(window, "movies", lambda: None)


DIALOGS = [preferences, connection_page, upload_folder, upload_folder_left, library]


def open_and_close(window, make):
    """The weak references of a dialog that was opened and closed."""
    dialog = make(window)
    refs = parts(dialog)
    if dialog.get_parent() is None:
        dialog.present(window)
    opened(dialog)
    refs += parts(dialog)
    dialog.close()
    run_until(lambda: dialog.get_parent() is None)
    return refs


@pytest.mark.parametrize("make", DIALOGS, ids=lambda f: f.__name__)
def test_a_closed_dialog_is_freed(window, make):
    refs = []
    for _ in range(TIMES):
        refs += open_and_close(window, make)
    assert not left(refs)


def test_a_library_question_closed_before_its_answer_is_freed(window, gate, capfd):
    gate.clear()
    refs = open_and_close(window, library)
    wait(0.7)
    gate.set()
    assert not left(refs)
    assert "Traceback" not in capfd.readouterr().err


def test_preferences_discarded_while_the_server_is_asked_are_freed(window, gate, capfd):
    """The toolkit keeps the form until the answer, which then saves
    nothing."""
    dialog = connection_page(window)
    dialog.present(window)
    opened(dialog)
    dialog.form.home_networks.add("Home")
    gate.clear()
    dialog.connection_page.save_button.emit("clicked")
    assert dialog.waiting
    refs = parts(dialog)
    # Now and then the focus is still in it when it is gone, and then
    # libadwaita 1.5 keeps its (empty) frame, as in phosh-toolkit#232.
    window.set_focus(None)
    dialog.force_close()
    run_until(lambda: dialog.get_parent() is None)
    wait(0.7)
    assert dialog.connection_page.asking        # still whole
    del dialog
    gate.set()
    assert not left(refs)
    assert settings.Store().load().home_networks == []
    assert "Traceback" not in capfd.readouterr().err


# --- signing in and out ------------------------------------------------------

def sign_out(window):
    """The weak references of all open pages, the main one included, after
    signing out from them."""
    refs = [ref for page in window.nav.get_navigation_stack() for ref in parts(page)]
    assert "MainPage" in dict(refs)
    refs.append(("SortActions", window.main.sort_actions.weak_ref()))
    window.set_focus(None)      # phosh-toolkit#232, see below
    window.connection.sign_out()
    window.show_setup()
    return refs


@pytest.mark.parametrize("above", [
    lambda w, d: None, item(SERIES), player], ids=["main", "series", "player"])
def test_signing_out_frees_the_main_page_and_the_pages_above_it(
        window, demo, above, capfd):
    """Also a video that still plays."""
    demo.items[MOVIE].setdefault("UserData", {})["IsFavorite"] = True
    for key in ("downloads", "favorites", window.main.views[0]["Id"], "home"):
        window.main.show(key)
        page = window.main.content_pages[key]
        run_until(lambda: page.get_visible_child_name() != "loading")
        wait(0.2)
    del page
    assert {"CardRows", "CardGrid", "FavoritesView"} <= set(dict(parts(window.main)))
    above(window, demo)
    wait(0.5)       # libadwaita 1.5 keeps a page replaced while it slides in
    assert not left(sign_out(window))
    wait(1.2)       # a timer of the player left running would fail
    assert "Traceback" not in capfd.readouterr().err


def test_signing_out_frees_the_rows_of_the_downloads_page(app, demo, monkeypatch, capfd):
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: conn.state == "remote" and window.main.views)
    window.main.show("downloads")
    page = window.main.content_pages["downloads"]
    run_until(lambda: page.get_visible_child_name() == "list")
    page.uploads.add(page.uploads._row("a-video"))
    assert page._rows and page._series_rows
    wait(0.5)
    del page
    assert not left(sign_out(window))
    assert "Traceback" not in capfd.readouterr().err
    window.destroy()


def test_signing_out_frees_the_error_pages(window, monkeypatch, capfd):
    """Their Try Again calls the page they are on."""
    def gone(*_args, **_kwargs):
        raise HttpError(NETWORK, "gone")
    monkeypatch.setattr(Client, "request", gone)
    main = window.main
    main.content_pages["home"].set_visible_child_name("loading")
    main.content_pages["home"].load()
    main.show("favorites")
    main.show(main.views[0]["Id"])
    pages = list(main.content_pages.values())
    run_until(lambda: all(p.get_visible_child_name() == "error" for p in pages))
    # As in phosh-toolkit#232: GTK 4.14, not 4.24, keeps the page whose Try
    # Again has the focus while another one takes its place.
    window.set_focus(None)
    main._show_error(HttpError(NETWORK, "gone"), main.reload)
    wait(0.5)
    del main, pages
    assert not left(sign_out(window))
    assert "Traceback" not in capfd.readouterr().err


def test_signing_out_before_the_answers_frees_the_main_page(window, gate, capfd):
    """The answers find nothing to fill and leave it so."""
    gate.clear()
    window.main.reload()
    for key in ("favorites", window.main.views[0]["Id"], "home"):
        window.main.show(key)
    window.main.content_pages["home"].load()
    wait(0.5)
    refs = sign_out(window)
    wait(0.3)
    gate.set()
    assert not left(refs)
    assert "Traceback" not in capfd.readouterr().err


def sign_in_page(window):
    window.connection.sign_out()
    window.show_setup()
    window.nav.get_visible_page().button.emit("clicked")
    run_until(lambda: window.nav.get_visible_page().get_tag() == "sign-in")
    wait(0.4)
    page = window.nav.get_visible_page()
    page.user.set_text("robin")
    return page


def test_the_sign_in_pages_are_freed(window):
    page = sign_in_page(window)
    refs = [ref for p in window.nav.get_navigation_stack() for ref in parts(p)]
    page.password.set_text(PASSWORD)
    # The toolkit's Closer.replace() leaves a page with the focus in it
    # behind, emptied (nexumia-de/phosh-toolkit#232).
    window.set_focus(None)
    page.button.emit("clicked")
    del page
    run_until(lambda: window.main is not None)
    assert not left(refs)


@pytest.mark.parametrize("right", [True, False])
def test_an_answer_after_leaving_the_sign_in_page(window, gate, right, capfd):
    """As before: the account is signed in, or nothing happens."""
    page = sign_in_page(window)
    page.password.set_text(PASSWORD if right else "wrong")
    gate.clear()
    page.button.emit("clicked")
    window.nav.pop()
    run_until(lambda: closing.closed(page))
    gate.set()
    if right:
        run_until(lambda: window.main is not None)
    else:
        wait(1)
        assert window.nav.get_visible_page().get_tag() == "setup"
    assert bool(keyring.lookup(keyring.TOKEN)) == right
    assert "Traceback" not in capfd.readouterr().err


# --- the handlers that know their widget only weakly -----------------------

def test_a_genres_page_loads_more_at_its_end(window, demo, monkeypatch):
    genre(window, demo)
    library, asked = window.nav.get_visible_page().library, []
    library.total = library.store.get_n_items() + 1
    monkeypatch.setattr(library, "_ask", lambda *args: asked.append(args))
    library.scrolled.emit("edge-reached", Gtk.PositionType.BOTTOM)
    assert len(asked) == 1


def test_the_buttons_at_the_end_of_an_episode(window, demo):
    """Play Now, Cancel and Skip Intro reach the player."""
    window.play(demo.items[EPISODE])
    page = window.nav.get_visible_page()
    run_until(lambda: page.started, 20)
    called = []
    page.skipper._play_next = lambda: called.append("play")
    page.skipper._seek = called.append
    page.skipper.segment = SimpleNamespace(end=12)
    for button in walk(page.overlay):
        if isinstance(button, Gtk.Button) and (
                button is page.skipper.button or button.get_label() in ("Play Now", "Cancel")):
            button.emit("clicked")
    assert sorted(map(str, called)) == ["12", "play"] and page.skipper.cancelled
