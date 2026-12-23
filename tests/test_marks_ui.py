"""The toast with Undo after a played mark on a page (issue #124,
docs/design.md rule 6). Needs a display (CI runs pytest under xvfb-run)."""
import os
import threading
import time

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk  # noqa: E402

from test_marks import FOURTH, MOVIE, SEASON, SERIES, history, state  # noqa: E402,F401
from test_series_ui import labels, open_page, widgets_of  # noqa: E402


@pytest.fixture
def toasts(monkeypatch):
    """Every toast the window shows, as they come."""
    from gi.repository import Adw
    shown, add = [], Adw.ToastOverlay.add_toast
    monkeypatch.setattr(Adw.ToastOverlay, "add_toast",
                        lambda overlay, toast: (shown.append(toast), add(overlay, toast)))
    return shown


def played_button(page):
    return next(b for b in widgets_of(page, Gtk.ToggleButton)
                if "Played" in b.get_tooltip_text() or "Unplayed" in b.get_tooltip_text())


def test_marking_a_show_offers_undo_that_brings_everything_back(
        app, demo, signed_in, toasts, history):  # noqa: F811
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    toggle = played_button(page)
    assert toggle.get_tooltip_text() == "Mark Show as Played"
    assert "Resume S1:E4 · 12:00" in labels(page)
    toggle.set_active(True)
    assert not toggle.get_sensitive()     # a second tap waits for the server
    run_until(lambda: toasts)
    toast, = toasts
    assert toast.get_title() == "7 episodes now played"
    assert toast.get_button_label() == "Undo"
    run_until(lambda: played_button(page).get_tooltip_text() == "Mark Show as Unplayed"
              and "Resume S1:E4 · 12:00" not in labels(page))
    toast.emit("button-clicked")
    run_until(lambda: "Resume S1:E4 · 12:00" in labels(page))
    assert state(demo) == history
    assert not played_button(page).get_active()
    window.destroy()


def test_marking_a_season_as_unplayed_says_so(app, demo, signed_in, toasts):
    for item in demo.children(SEASON):
        item["UserData"]["Played"] = True
    demo.items[SEASON]["UserData"]["Played"] = True
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    assert played_button(page).get_tooltip_text() == "Mark Season as Unplayed"
    played_button(page).set_active(False)
    run_until(lambda: toasts)
    assert toasts[0].get_title() == "6 episodes now unplayed"
    window.destroy()


def test_only_a_started_video_offers_undo(app, demo, signed_in, toasts):
    window, page = open_page(app, signed_in, FOURTH, "Episode", "Episode 4")
    toggle = played_button(page)
    assert toggle.get_tooltip_text() == "Mark as Played"
    toggle.set_active(True)
    run_until(lambda: demo.items[FOURTH]["UserData"]["Played"] and toggle.get_sensitive())
    assert not toasts
    window.show_item({"Id": MOVIE, "Type": "Movie", "Name": "The Lighthouse Keeper"})
    page = window.nav.get_visible_page()
    run_until(lambda: "Resume 40:00" in labels(page), 20)
    played_button(page).set_active(True)
    run_until(lambda: toasts and "Resume 40:00" not in labels(page))
    toasts[0].emit("button-clicked")
    run_until(lambda: "Resume 40:00" in labels(page))
    window.destroy()


def test_a_new_mark_ends_the_undo_of_the_one_before(app, demo, signed_in, toasts):
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    played_button(page).set_active(True)
    run_until(lambda: toasts and played_button(page).get_active()
              and played_button(page).get_sensitive())
    gone = []
    toasts[0].connect("dismissed", lambda *_: gone.append(True))
    played_button(page).set_active(False)
    run_until(lambda: gone and len(toasts) == 2)
    assert toasts[1].get_title() == "6 episodes now unplayed"
    window.destroy()


def test_undo_without_the_server_can_be_tried_again(
        app, demo, signed_in, toasts, history):  # noqa: F811
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    played_button(page).set_active(True)
    run_until(lambda: toasts)
    demo.down = True
    toasts[0].emit("button-clicked")
    run_until(lambda: any(t.get_button_label() == "Try Again" for t in toasts), 30)
    again = next(t for t in toasts if t.get_button_label() == "Try Again")
    assert again.get_title().startswith("Can’t undo: ")
    demo.down = False
    again.emit("button-clicked")
    run_until(lambda: state(demo) == history, 30)
    window.destroy()


def test_a_mark_the_server_refuses_shows_the_old_state(app, demo, signed_in, toasts,
                                                       monkeypatch):
    from phosh_toolkit.http import SERVER, HttpError

    def fails(*_a, **_k):
        raise HttpError(SERVER, "Broken", 500)
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    monkeypatch.setattr(window.connection.jellyfin, "set_played", fails)
    toggle = played_button(page)
    toggle.set_active(True)
    run_until(lambda: toasts)
    assert toasts[0].get_button_label() is None
    assert not toggle.get_active() and toggle.get_sensitive()
    assert toggle.get_tooltip_text() == "Mark Season as Played"
    window.destroy()


@pytest.fixture
def smart(app, demo, signed_in, monkeypatch):
    """The show's page with smart downloads on; `runs` gets every pass that
    could delete something. The debounce is short, the rule stands still."""
    from ephyra.offline.smart_run import SmartRunner
    runs, later = [], SmartRunner.later
    monkeypatch.setattr(SmartRunner, "later", lambda self, delay=0: later(self, 0.05))
    monkeypatch.setattr(SmartRunner, "apply", lambda self, series_id, *_: runs.append(series_id))
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    window.offline.smart.set_series(SERIES, on=True)
    run_until(lambda: runs)
    yield window, page, runs
    window.destroy()


def settle(seconds=1):
    """Let timers and answers come for a while."""
    end = time.monotonic() + seconds
    run_until(lambda: time.monotonic() > end)


def test_smart_downloads_wait_for_the_undo_whatever_asks_for_them(smart, toasts):
    window, page, runs = smart
    played_button(page).set_active(True)
    run_until(lambda: toasts)
    del runs[:]
    # A finished download or a new route asks for a run meanwhile.
    window.offline.smart.later()
    settle()
    assert not runs
    toasts[0].dismiss()
    run_until(lambda: runs)


def test_smart_downloads_wait_until_everything_is_taken_back(
        smart, demo, toasts, history):  # noqa: F811
    window, page, runs = smart
    played_button(page).set_active(True)
    run_until(lambda: toasts)
    del runs[:]
    demo.down = True
    toasts[0].emit("button-clicked")
    toasts[0].dismiss()
    run_until(lambda: any(t.get_button_label() == "Try Again" for t in toasts), 30)
    # The server is back, which asks for a run, but still has the mark.
    demo.down = False
    window.connection.resolve()
    settle()
    assert not runs
    next(t for t in toasts if t.get_button_label() == "Try Again").emit("button-clicked")
    run_until(lambda: runs, 30)
    assert state(demo) == history


def test_a_mark_during_the_undo_has_to_wait(app, demo, signed_in, toasts, history,  # noqa: F811
                                            monkeypatch):
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    played_button(page).set_active(True)
    run_until(lambda: toasts and played_button(page).get_active())
    go, write = threading.Event(), signed_in.jellyfin.set_user_data
    monkeypatch.setattr(signed_in.jellyfin, "set_user_data",
                        lambda *a: (go.wait(20), write(*a))[1])
    toasts[0].emit("button-clicked")
    # From another page, whose button knows nothing of the Undo.
    window.show_item({"Id": SEASON, "Type": "Season", "Name": "Season 1"})
    season = window.nav.get_visible_page()
    run_until(lambda: widgets_of(season, Gtk.ToggleButton), 20)
    toggle = played_button(season)
    was = toggle.get_active()
    toggle.set_active(not was)
    assert toggle.get_active() is was
    assert toasts[-1].get_title() == "Still saving the last mark"
    go.set()
    run_until(lambda: window.marking is None, 20)
    assert state(demo) == history
    window.destroy()
