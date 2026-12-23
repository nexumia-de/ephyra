"""Going on with a series (issue #114, docs/design.md rule 6): started
episodes in the lists, Play on the season page, long descriptions and the
order of the series page. Needs a display (CI runs pytest under
xvfb-run)."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

from test_series_ui import (  # noqa: E402
    EPISODE,
    SEASON,
    SERIES,
    labels,
    open_page,
    widgets_of,
)

from gi.repository import Adw, Gtk  # noqa: E402

from ephyra.overview import Overview  # noqa: E402

FIRST = "7cdc6aaa219a0375166473e2c4e46d98"   # S1:E1, played
MINUTE = 60 * 10_000_000
SENTENCE = "The harbour keeps its secrets, and the tide brings them back. "
LONG = (SENTENCE * 10).strip()


def pill(page):
    return next((b for b in widgets_of(page, Gtk.Button)
                 if b.has_css_class("suggested-action")), None)


def row(page, title):
    return next(r for r in widgets_of(page, Adw.ActionRow)
                if r.get_title() == title)


def bars(root):
    return [b for b in widgets_of(root, Gtk.ProgressBar) if b.get_visible()]


def button(page, label):
    return next((b for b in widgets_of(page, Gtk.Button)
                 if b.get_label() == label), None)


def y(widget, page):
    ok, bounds = widget.compute_bounds(page)
    assert ok
    return bounds.get_y()


@pytest.fixture
def watched_18_minutes(demo):
    demo.items[EPISODE]["UserData"]["PlaybackPositionTicks"] = 18 * MINUTE


def test_a_started_episode_shows_its_position(app, demo, signed_in,
                                              watched_18_minutes):
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    started, fresh = row(page, "4. Episode 4"), row(page, "5. Episode 5")
    assert started.get_subtitle() == "28 min left"
    bar, = bars(started)
    assert bar.has_css_class("ephyra-poster-progress")
    assert abs(bar.get_fraction() - 18 / 46) < 0.01
    assert "Resume" in [b.get_tooltip_text() for b in widgets_of(started, Gtk.Button)]
    assert fresh.get_subtitle() == "47 min"
    assert not bars(fresh) and not bars(row(page, "1. Episode 1"))
    window.destroy()


def test_next_up_shows_the_position_too(app, demo, signed_in, watched_18_minutes):
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    started = row(page, "S1:E4 · Episode 4")
    assert started.get_subtitle() == "28 min left" and bars(started)
    window.destroy()


def played_by(window, page, monkeypatch):
    calls = []
    monkeypatch.setattr(window, "play", lambda item, start=0, **_:
                        calls.append((item["Id"], start)))
    pill(page).emit("clicked")
    return calls


def test_season_plays_its_first_unwatched_episode(app, demo, signed_in, monkeypatch):
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    assert "Play E4" in labels(pill(page))
    # Played sits next to it.
    toggle, = widgets_of(page, Gtk.ToggleButton)
    assert toggle.get_parent() is pill(page).get_parent()
    assert played_by(window, page, monkeypatch) == [(EPISODE, 0)]
    window.destroy()


def test_season_resumes_a_started_episode(app, demo, signed_in, monkeypatch,
                                          watched_18_minutes):
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    assert "Resume E4 · 18:00" in labels(pill(page))
    assert played_by(window, page, monkeypatch) == [(EPISODE, 18 * 60)]
    window.destroy()


def test_a_watched_season_starts_again(app, demo, signed_in, monkeypatch):
    for episode in demo.children(SEASON):
        episode["UserData"]["Played"] = True
    window, page = open_page(app, signed_in, SEASON, "Season", "Season 1")
    assert "Play E1" in labels(pill(page))
    assert played_by(window, page, monkeypatch) == [(FIRST, 0)]
    window.destroy()


def test_season_play_skips_what_the_server_does_not_have():
    from ephyra.series_header import season_episode
    missing = {"Id": "a", "IndexNumber": 1, "LocationType": "Virtual"}
    there = {"Id": "b", "IndexNumber": 2, "LocationType": "FileSystem"}
    assert season_episode([missing, there]) is there
    assert season_episode([missing]) is None
    assert season_episode([]) is None


def test_series_page_leads_to_its_episodes(app, demo, signed_in):
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    run_until(lambda: page.stack.get_visible_child().get_height() > 0)
    headings = {w.get_label(): w for w in widgets_of(page, Gtk.Label)}
    smart = next(r for r in widgets_of(page, Adw.SwitchRow)
                 if r.get_title() == "Smart Downloads")
    keep = next(iter(widgets_of(page, Adw.SpinRow)))
    run_until(lambda: y(smart, page) > 0)
    assert y(headings["Next Up"], page) < y(headings["Seasons"], page) < y(smart, page)
    assert not keep.get_visible()
    smart.set_active(True)
    assert keep.get_visible()
    smart.set_active(False)
    assert not keep.get_visible()
    window.destroy()


def test_a_long_description_opens_and_closes(app, demo, signed_in):
    demo.items[SERIES]["Overview"] = LONG
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    run_until(lambda: button(page, "Show More") is not None
              and button(page, "Show More").get_mapped()
              and button(page, "Show More").get_height() > 0)
    more = button(page, "Show More")
    ok, bounds = more.compute_bounds(page)   # with its padding
    assert ok and bounds.get_height() >= 44
    overview = more.get_parent()
    assert overview.preview.get_mapped() and not overview.label.get_mapped()
    assert overview.preview.get_layout().get_line_count() == 4
    short = overview.get_height()
    more.emit("clicked")
    assert more.get_label() == "Show Less"
    run_until(lambda: overview.label.get_mapped()
              and overview.get_height() > 2 * short)
    assert overview.label.get_label() == LONG
    assert not overview.label.get_layout().is_ellipsized()
    assert not overview.preview.get_mapped()
    more.emit("clicked")
    run_until(lambda: overview.get_height() == short)
    assert page.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360
    window.destroy()


def test_paragraphs_count_as_one_description(app, demo, signed_in):
    """Pango limits the lines of each paragraph, not of the label."""
    text = "\n\n".join([(SENTENCE * 4).strip()] * 3)
    demo.items[SERIES]["Overview"] = text
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    run_until(lambda: button(page, "Show More") is not None
              and button(page, "Show More").get_height() > 0)
    overview = button(page, "Show More").get_parent()
    line = overview.preview.get_layout().get_pixel_size()[1] / 4
    assert overview.preview.get_layout().get_line_count() == 4
    # Four lines and the button, not four lines of each paragraph.
    assert overview.get_height() < 5 * line + 60
    button(page, "Show More").emit("clicked")
    run_until(lambda: overview.label.get_height() > 12 * line)
    assert overview.label.get_label() == text
    window.destroy()


def test_a_short_description_has_no_button(app, demo, signed_in):
    demo.items[SERIES]["Overview"] = text = "Tides.\n\nAnd a harbour."
    window, page = open_page(app, signed_in, SERIES, "Series", "Harbour Tales")
    overview = next(iter(widgets_of(page, Overview)))
    run_until(lambda: overview.label.get_height() > 0)
    assert overview.label.get_label() == text   # its paragraphs stay
    assert not overview.button.get_mapped() and not overview.preview.get_mapped()
    # Nor the space for a button.
    assert overview.get_height() == overview.label.get_height()
    window.destroy()
