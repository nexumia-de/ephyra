"""Series, season and episode pages (issue #52, docs/design.md rule 6):
Play or Resume for the Next Up episode, the season under its show's name
and backdrop, the episode's still and the show's name in line with the
title. Needs a display (CI runs pytest under xvfb-run)."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

SERIES = "3005f49a4acf9e2325113a48321293a9"   # Harbour Tales
SEASON = "56a3efedb71da8708a03fab04616ab8c"   # Season 1, episodes 1-3 played
EPISODE = "6401c0cc04f9062090986291ee4b412f"  # S1:E4, Next Up


def widgets_of(root, kind):
    found, todo = [], [root]
    while todo:
        widget = todo.pop()
        if isinstance(widget, kind):
            found.append(widget)
        child = widget.get_first_child()
        while child is not None:
            todo.append(child)
            child = child.get_next_sibling()
    return found


def labels(root):
    return [w.get_label() for w in widgets_of(root, Gtk.Label)]


def tooltips(root):
    return [w.get_tooltip_text() for w in widgets_of(root, Gtk.ToggleButton)]


def open_page(app, signed_in, item_id, kind, name):
    from ephyra.detail import DetailPage
    from ephyra.window import Window
    window = Window(app, signed_in)
    window.set_default_size(360, 720)
    window.present()
    run_until(lambda: window.main is not None)
    window.show_item({"Id": item_id, "Type": kind, "Name": name})
    page = window.nav.get_visible_page()
    assert isinstance(page, DetailPage)
    run_until(lambda: page.stack.get_visible_child_name() == "content", 20)
    return window, page


def backdrop_key(page):
    """(item id, kind, tag) of the backdrop: the picture in the page's
    top clamp; row thumbnails sit in rows."""
    from ephyra.widgets import Artwork
    art = [a for a in widgets_of(page, Artwork)
           if isinstance(a.get_parent(), Adw.Clamp)]
    return art[0]._key if art else None


def test_series_page_plays_next_up(app, demo, signed_in, monkeypatch):
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    texts = labels(page)
    assert "Play S1:E4" in texts
    assert "Next Up" in texts   # the row stays
    assert {"Mark as Played", "Add to Favorites"} <= set(tooltips(page))
    played = []
    monkeypatch.setattr(window, "play", lambda item, start=0, **_:
                        played.append((item["Id"], start)))
    pill = next(b for b in widgets_of(page, Gtk.Button)
                if b.has_css_class("suggested-action"))
    pill.emit("clicked")
    assert played == [(EPISODE, 0)]
    window.destroy()


def test_series_page_resumes_a_started_episode(app, demo, signed_in):
    data = demo.items[EPISODE]["UserData"]
    data["PlaybackPositionTicks"] = 720 * 10_000_000
    try:
        window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
        assert "Resume S1:E4 · 12:00" in labels(page)
        window.destroy()
    finally:
        data["PlaybackPositionTicks"] = 0


def test_season_page_has_its_show_and_marks_the_season(app, demo, signed_in):
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    assert page.get_title() == "Season 1"
    texts = labels(page)
    assert "Harbour Tales" in texts and "Season 1 · 6 episodes" in texts
    run_until(lambda: backdrop_key(page) is not None)
    assert backdrop_key(page)[:2] == (SERIES, "Backdrop")
    toggle, = widgets_of(page, Gtk.ToggleButton)   # played, no favourite
    assert toggle.get_tooltip_text() == "Mark as Played"
    before = page.stack.get_child_by_name("content")
    try:
        toggle.set_active(True)
        run_until(lambda: ("POST Played", SEASON, None) in demo.user_data_calls)
        # The page loads again to show the episodes marked.
        run_until(lambda: page.stack.get_child_by_name("content") is not before)
    finally:
        demo.items[SEASON]["UserData"]["Played"] = False
    window.destroy()


def test_marking_a_season_reloads_the_series_page_below(app, demo, signed_in,
                                                       monkeypatch):
    """The series page under the season page shows Next Up and the
    seasons' marks: it loads again too, and smart downloads look again."""
    window, series = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    looked = []
    monkeypatch.setattr(window.offline.smart, "later",
                        lambda *a: looked.append(a))
    window.show_item({"Id": SEASON, "Type": "Season", "Name": "Season 1"})
    season = window.nav.get_visible_page()
    run_until(lambda: season.stack.get_visible_child_name() == "content", 20)
    before = series.stack.get_child_by_name("content")
    toggle, = widgets_of(season, Gtk.ToggleButton)
    try:
        toggle.set_active(True)
        run_until(lambda: series.stack.get_child_by_name("content") is not before)
        assert looked
    finally:
        demo.items[SEASON]["UserData"]["Played"] = False
    window.destroy()


def test_a_long_show_name_wraps_on_the_episode_page(app, demo, signed_in):
    episode = demo.items[EPISODE]
    name = episode["SeriesName"]
    episode["SeriesName"] = "The Remarkably Long-Running Chronicles of the Harbourmaster"
    try:
        window, page = open_page(app, signed_in, EPISODE, "Episode", "Episode 4")
        assert page.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360
        window.destroy()
    finally:
        episode["SeriesName"] = name


def test_episode_page_has_its_still_and_the_show_in_line(app, demo, signed_in):
    window, page = open_page(app, signed_in, EPISODE, "Episode", "Episode 4")
    run_until(lambda: backdrop_key(page) is not None)
    assert backdrop_key(page)[:2] == (EPISODE, "Primary")
    link = next(b for b in widgets_of(page, Gtk.Button)
                if b.has_css_class("ephyra-series-link"))
    title = next(w for w in widgets_of(page, Gtk.Label)
                 if w.has_css_class("title-1"))
    run_until(lambda: link.get_width() > 0 and title.get_width() > 0)
    ok, link_at = link.get_child().compute_bounds(page)
    ok2, title_at = title.compute_bounds(page)
    assert ok and ok2
    assert abs(link_at.get_x() - title_at.get_x()) <= 1
    assert link.get_height() >= 44
    shown = []
    window.show_item = lambda item: shown.append(item["Id"])
    link.emit("clicked")
    assert shown == [SERIES]
    window.destroy()
