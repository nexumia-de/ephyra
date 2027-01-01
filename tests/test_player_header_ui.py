"""The header over the video is light on dark in both styles, and has the
window's own colours on the loading and error pages (#148)."""
import os
import statistics
from pathlib import Path

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gtk  # noqa: E402

from phosh_toolkit import router  # noqa: E402

TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"   # 30 s


@pytest.fixture(params=["light", "dark"])
def style(request, app):
    manager = Adw.StyleManager.get_default()
    before = manager.get_color_scheme()
    manager.set_color_scheme(getattr(Adw.ColorScheme, f"FORCE_{request.param.upper()}"))
    yield request.param
    manager.set_color_scheme(before)


@pytest.fixture
def player(app, demo, signed_in, monkeypatch, style):
    from ephyra.window import Window
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)
    # No fades: a colour is final as soon as it is set.
    monkeypatch.setattr(Gtk.Settings.get_default().props,
                        "gtk_enable_animations", False)
    demo.media = TRACKS.read_bytes()
    window = Window(app, signed_in)
    window.set_default_size(360, 720)
    window.present()
    movie = next(i for i in demo.library["items"] if i["Type"] == "Movie")
    with owning_main_context():
        window.play(movie, 0)
        page = window.nav.get_visible_page()
        yield page
        if not page.stopped:
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


def find(widget, kind):
    if isinstance(widget, kind):
        return widget
    child = widget.get_first_child()
    while child is not None:
        found = find(child, kind)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


def header(player):
    return find(player.view, Adw.HeaderBar)


def drawn(widget):
    """`widget` as a render node. GTK has none while a redraw is pending,
    e.g. for the next frame of the video, so this waits for one."""
    nodes = []

    def found():
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(
            snapshot, widget.get_width(), widget.get_height())
        nodes.append(snapshot.to_node())
        return nodes[-1] is not None
    run_until(found)
    return nodes[-1]


def grey_levels(player):
    """(background, brightest) grey of the header as drawn, 0 to 255; the
    background is the grey most of its pixels have."""
    node = drawn(player.view)
    bar = header(player)
    ok, point = bar.compute_point(player.view, Graphene.Point())
    assert ok
    area = Graphene.Rect()
    area.init(point.x, point.y, bar.get_width(), bar.get_height())
    texture = player.get_native().get_renderer().render_texture(node, area)
    # Texture.download() fills a copy of the buffer in PyGObject.
    data, _stride = Gdk.TextureDownloader.new(texture).download_bytes()
    data = data.get_data()
    greys = [sum(data[i:i + 3]) // 3 for i in range(0, len(data), 4)]
    return statistics.mode(greys), max(greys)


def foregrounds(player):
    """Grey of the title and of the buttons at both ends, 0 to 1."""
    bar = header(player)
    colours = [w.get_color() for w in (find(bar, Adw.WindowTitle),
                                       find(bar, Gtk.Button),
                                       player.rotate_button)]
    return [(c.red + c.green + c.blue) / 3 for c in colours]


def test_the_header_over_the_video_is_light_on_dark(player):
    run_until(lambda: player.started and player.position() > 0.2, 20)
    player._show_controls()
    run_until(lambda: player.view.get_top_bar_height() > 0)
    background, brightest = grey_levels(player)
    assert background < 40 and brightest > 200
    assert min(foregrounds(player)) > 0.8


def test_the_header_is_readable_on_a_bright_picture(player):
    run_until(lambda: player.started and player.position() > 0.2, 20)
    # The test host has no video sink that draws: a white picture instead.
    white = GLib.Bytes.new(b"\xff" * (36 * 72 * 3))
    player.picture.set_paintable(Gdk.MemoryTexture.new(
        36, 72, Gdk.MemoryFormat.R8G8B8, white, 36 * 3))
    player._show_controls()
    run_until(lambda: player.view.get_top_bar_height() > 0)
    background, brightest = grey_levels(player)
    assert background < 110 and brightest > 200


def test_loading_and_error_pages_keep_the_colours_of_the_window(player, style):
    def readable_on_the_window():
        return all((grey > 0.8) == (style == "dark") for grey in foregrounds(player))

    assert player.stack.get_visible_child_name() == "loading"
    assert readable_on_the_window()
    run_until(lambda: player.started, 20)
    player._fail("Broken")
    assert readable_on_the_window()
    # Converting on the server instead: loading again, then the video.
    player._retry_transcoded()
    assert player.stack.get_visible_child_name() == "loading"
    assert readable_on_the_window()
