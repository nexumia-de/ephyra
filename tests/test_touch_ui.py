"""Sizes and spacing on the screen (issue #120, docs/design.md): touch
targets of 44 px, library grids spaced like Home's sections, placeholder
icons that fit their picture. Needs a display (CI runs pytest under
xvfb-run)."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gio, Gtk  # noqa: E402

from ephyra import widgets  # noqa: E402
from test_series_ui import EPISODE, SEASON, SERIES, open_page, widgets_of  # noqa: E402

MOVIE = "The Lighthouse Keeper"     # started: Resume and Play from Start
ALBUM = "Tidal Sketches"
# The width of "Resume 1:23:45" on the button in Inter 11, the design
# Adwaita Sans, the font of the GNOME runtime, is made from.
RESUME_TEXT = 115


def item(demo, name):
    return next(i for i in demo.items.values() if i.get("Name") == name)


def round_buttons(page):
    return [b for b in widgets_of(page.stack, Gtk.Button) if b.has_css_class("circular")]


def assert_touchable(widget):
    assert widget.get_width() >= 44 and widget.get_height() >= 44, widget


@pytest.mark.parametrize("what, count", [
    (SERIES, 3), (SEASON, 7), (EPISODE, 2), (MOVIE, 3), (ALBUM, 4)])
def test_round_buttons_of_the_detail_pages(app, demo, signed_in, what, count):
    data = demo.items.get(what) or item(demo, what)
    window, page = open_page(app, signed_in, data["Id"], data["Type"], data["Name"])
    buttons = round_buttons(page)
    assert len(buttons) == count
    run_until(lambda: buttons[-1].get_width() > 0)
    for button in buttons:
        assert_touchable(button)
    assert page.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360
    window.destroy()


def test_resuming_after_an_hour_leaves_room_for_the_round_buttons(app, demo, signed_in):
    data = item(demo, MOVIE)["UserData"]
    before = data["PlaybackPositionTicks"]
    data["PlaybackPositionTicks"] = (3600 + 23 * 60 + 45) * 10_000_000
    try:
        movie = item(demo, MOVIE)
        window, page = open_page(app, signed_in, movie["Id"], "Movie", MOVIE)
        play = next(b for b in widgets_of(page.stack, Gtk.Button) if b.has_css_class("suggested-action"))
        assert play.get_child().get_label() == "Resume 1:23:45"
        run_until(lambda: play.get_width() > 0)
        # What a 360 px page leaves for the text once margins, the round
        # buttons, gaps, padding and the icon are taken off. Not the text's
        # own width here: fonts differ, CI's is wider than the phone's.
        def natural(widget):
            return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        row = play.get_parent()
        text = next(w for w in widgets_of(play, Gtk.Label) if w.get_label() == "Resume 1:23:45")
        margins = page.get_width() - row.get_width()
        room = 360 - margins - (natural(row) - natural(text))
        assert room >= RESUME_TEXT
        assert page.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360
        window.destroy()
    finally:
        data["PlaybackPositionTicks"] = before


def test_sidebar_rows(app, signed_in):
    from ephyra.window import Window
    window = Window(app, signed_in)
    window.set_default_size(1000, 700)
    window.present()
    run_until(lambda: window.main is not None and window.main.views)
    row = window.main.sidebar_list.get_row_at_index(0)
    run_until(lambda: row.get_width() > 0)
    assert_touchable(row)
    window.destroy()


def gaps(root, view, count):
    """The space between the first card and the next one beside and below it."""
    cards = widgets_of(view, widgets.Card)
    run_until(lambda: len(widgets_of(view, widgets.Card)) >= count
              and all(c.get_width() > 0 for c in widgets_of(view, widgets.Card)[:count]))
    cards = [c.compute_bounds(root)[1] for c in widgets_of(view, widgets.Card)]
    first = min(cards, key=lambda b: (b.get_y(), b.get_x()))
    right = min(b.get_x() for b in cards if b.get_x() > first.get_x())
    below = min(b.get_y() for b in cards if b.get_y() > first.get_y())
    return (round(right - first.get_x() - first.get_width()),
            round(below - first.get_y() - first.get_height()))


def test_a_library_is_spaced_like_home(app, demo, signed_in):
    movies = [i for i in demo.items.values() if i.get("Type") == "Movie"][:6]
    store = Gio.ListStore.new(widgets.Item)
    for data in movies:
        store.append(widgets.Item(data))
    from ephyra.window import Window
    owner = Window(app, signed_in)
    flow = widgets.card_box(owner.images, movies, print)
    grid = widgets.CardGrid(owner.images, store, print)
    found = []
    for view in (flow, grid):
        scrolled = Gtk.ScrolledWindow(child=view, hscrollbar_policy=Gtk.PolicyType.NEVER)
        window = Gtk.Window(default_width=336, default_height=700, child=scrolled)
        window.present()
        found.append(gaps(window, view, 4))
        window.destroy()
    owner.destroy()
    assert found[0] == found[1]
    assert found[1][0] >= 12 and found[1][1] >= 18


@pytest.mark.parametrize("landscape", [False, True])
def test_a_placeholder_icon_fits_its_thumbnail(app, signed_in, landscape):
    art = widgets.thumbnail(None, {"Id": "x", "Type": "Season"}, landscape)
    width = art.get_size_request()[0]
    assert art.placeholder.get_pixel_size() < min(width, width / art.frame.ratio)
