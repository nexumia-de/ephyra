"""The picture above the seek bar's time while it is dragged (#153),
from tiles of plain colours: the right one, where it belongs, and only
the requests it needs."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gdk, GdkPixbuf, Gtk  # noqa: E402

from seeking import (END, START, at, bounds, drag, player, pointer,  # noqa: E402,F401
                     release, thumb, wait)

# One picture a second, two rows of three in a tile: five tiles for 30 s.
COLUMNS, ROWS, WIDTH, HEIGHT = 3, 2, 320, 180


def colour(number):
    """A colour of its own for each picture, far from its neighbours'."""
    return (number % 6 * 50, number // 6 * 60, 250 - number % 2 * 200)


def tile(index):
    whole = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8,
                                 COLUMNS * WIDTH, ROWS * HEIGHT)
    for place in range(COLUMNS * ROWS):
        red, green, blue = colour(index * COLUMNS * ROWS + place)
        whole.new_subpixbuf(place % COLUMNS * WIDTH, place // COLUMNS * HEIGHT,
                            WIDTH, HEIGHT).fill(
            red << 24 | green << 16 | blue << 8 | 255)
    return whole.save_to_bufferv("jpeg", ["quality"], ["95"])[1]


@pytest.fixture
def pictures(demo):
    """The film of `player` has trickplay images."""
    movie = next(i for i in demo.library["items"] if i["Type"] == "Movie")["Id"]
    demo.trickplay[movie] = {movie: {str(WIDTH): {
        "Width": WIDTH, "Height": HEIGHT, "TileWidth": COLUMNS,
        "TileHeight": ROWS, "ThumbnailCount": 30, "Interval": 1000}}}
    for index in range(5):
        demo.trickplay_tiles[movie, WIDTH, index] = tile(index)


def ready(player):
    run_until(lambda: player.preview._tiles is not None)


def asked(demo):
    """The indexes of the tiles the server was asked for."""
    return [int(path.rsplit("/", 1)[1][:-4]) for _, path, _ in demo.requests
            if "/Trickplay/" in path]


def shown(player, across=0.5, down=0.5):
    """The colour in the middle of the picture as drawn, or elsewhere on
    it (0 to 1); None without a picture."""
    picture = player.preview.picture
    if not picture.get_visible():
        return None
    width, height = player.preview.size
    snapshot = Gtk.Snapshot()
    picture.get_paintable().snapshot(snapshot, width, height)
    node = snapshot.to_node()
    if node is None:
        return None       # still the empty frame
    texture = player.get_native().get_renderer().render_texture(node, None)
    loader = Gdk.TextureDownloader.new(texture)
    loader.set_format(Gdk.MemoryFormat.R8G8B8)
    data, stride = loader.download_bytes()
    start = int(down * (height - 1)) * stride + int(across * (width - 1)) * 3
    return tuple(data.get_data()[start:start + 3])


def shows(player, second, *where):
    found = shown(player, *where)
    return found is not None and all(
        abs(a - b) < 12 for a, b in zip(found, colour(second)))


def test_the_picture_of_the_target_is_above_the_time(pictures, player, pointer, demo):
    ready(player)
    picture = player.preview.picture
    assert not picture.get_visible() and asked(demo) == []
    drag(player, pointer, [0.3, 0.55])
    wait(200)
    second = int(player.scale.get_value())
    run_until(lambda: shows(player, second))
    # Nothing of its neighbours in the tile, up to the corners.
    assert all(shows(player, second, *corner)
               for corner in ((0, 0), (1, 0), (0, 1), (1, 1)))
    run_until(lambda: picture.get_width() == 160)
    box, time = bounds(picture, player), bounds(player.seek_bar.bubble, player)
    assert (box.get_width(), box.get_height()) == (160, 90)
    assert box.get_center().x == pytest.approx(thumb(player), abs=2)
    assert box.get_y() + box.get_height() < time.get_y()
    # Upright the round buttons have room beside it.
    assert player.center.get_reveal_child()
    ok, buttons = player.transport.compute_bounds(player.overlay)
    assert ok and buttons.get_y() + buttons.get_height() <= box.get_y()
    # At both ends it stays inside the window.
    for share, second in ((START, 0), (END, 29)):
        pointer.move(player.scale, *at(player, share))
        run_until(lambda: shows(player, second))
        wait(50)
        box = bounds(picture, player)
        assert box.get_x() >= 0
        assert box.get_x() + box.get_width() <= player.overlay.get_width()
    release(pointer)
    assert not picture.get_visible()
    assert len(player.jumps) == 1


def test_only_the_tiles_needed_are_asked_for(pictures, player, pointer, demo):
    """An answer that comes when the thumb has moved on shows nothing of
    its own, and the tiles passed meanwhile are never asked for."""
    ready(player)
    answers, call = [], player.preview._call
    player.preview._call = lambda work, done: call(
        work, lambda *answer: answers.append(lambda: done(*answer)))
    drag(player, pointer, [0.05, 0.3, 0.5, 0.7, 0.9])
    run_until(lambda: answers and player.scale.get_value() > 25)
    assert asked(demo) == [1]
    assert player.preview.picture.get_visible() and shown(player) is None
    answers.pop(0)()
    assert shown(player) is None
    run_until(lambda: answers)
    assert asked(demo) == [1, 4]
    answers.pop(0)()
    assert shows(player, int(player.scale.get_value()))
    # Back on a tile that is here already: no request.
    pointer.move(player.scale, *at(player, 0.3))
    wait(50)
    assert shows(player, int(player.scale.get_value()))
    assert asked(demo) == [1, 4]
    release(pointer)


def test_an_answer_after_the_release_shows_nothing(pictures, player, pointer, demo):
    ready(player)
    answers, call = [], player.preview._call
    player.preview._call = lambda work, done: call(
        work, lambda *answer: answers.append(lambda: done(*answer)))
    drag(player, pointer, [0.5, 0.6])
    run_until(lambda: answers)
    release(pointer)
    answers.pop(0)()
    assert not player.preview.picture.get_visible()


def test_without_trickplay_only_the_time_shows(player, pointer, demo):
    run_until(lambda: any(path.startswith("/Items/") and path.count("/") == 2
                          for _, path, _ in demo.requests))
    wait(200)
    drag(player, pointer, [0.3, 0.5])
    assert player.seek_bar.bubble.get_visible()
    assert not player.preview.picture.get_visible()
    assert player.seek_bar.reach == 0 and asked(demo) == []
    release(pointer)


def test_a_missing_tile_leaves_the_time_and_is_asked_for_once(
        pictures, player, pointer, demo):
    ready(player)
    demo.trickplay_tiles.clear()
    drag(player, pointer, [0.5, 0.51])
    run_until(lambda: not player.preview.picture.get_visible())
    for share in (0.52, 0.53, 0.54):
        pointer.move(player.scale, *at(player, share))
        wait(50)
    assert player.seek_bar.bubble.get_visible()
    assert not player.preview.picture.get_visible()
    assert asked(demo) == [2]
    release(pointer)


def test_the_turned_player_makes_room_for_the_picture(pictures, player, pointer):
    player.rotator.props.rotated = True
    run_until(lambda: player.overlay.get_width() > player.overlay.get_height())
    ready(player)
    wait(200)
    drag(player, pointer, [0.3, 0.5])
    run_until(lambda: shows(player, int(player.scale.get_value())))
    wait(400)
    box = bounds(player.preview.picture, player)
    assert box.get_y() >= player.top_bar.get_height()
    assert not player.center.get_child_revealed()
    release(pointer)
    assert player.center.get_reveal_child()


def test_a_missing_tile_brings_the_round_buttons_back(
        pictures, player, pointer, demo):
    """Turned, with the thumb held still: they made room for a picture
    that does not come."""
    player.rotator.props.rotated = True
    run_until(lambda: player.overlay.get_width() > player.overlay.get_height())
    ready(player)
    wait(200)
    demo.trickplay_tiles.clear()
    answers, call = [], player.preview._call
    player.preview._call = lambda work, done: call(
        work, lambda *answer: answers.append(lambda: done(*answer)))
    drag(player, pointer, [0.5, 0.6])
    run_until(lambda: answers)
    assert not player.center.get_reveal_child()
    answers.pop(0)()
    assert not player.preview.picture.get_visible()
    assert player.center.get_reveal_child()
    release(pointer)


def test_a_failure_after_the_release_does_not_count_for_the_next_drag(
        pictures, player, pointer, demo):
    ready(player)
    tiles = dict(demo.trickplay_tiles)
    demo.trickplay_tiles.clear()
    answers, call = [], player.preview._call
    player.preview._call = lambda work, done: call(
        work, lambda *answer: answers.append(lambda: done(*answer)))
    drag(player, pointer, [0.5, 0.55])
    run_until(lambda: answers)
    release(pointer)
    answers.pop(0)()
    player.preview._call = call
    demo.trickplay_tiles.update(tiles)
    player.media.pause()
    drag(player, pointer, [0.5, 0.55])
    run_until(lambda: shows(player, int(player.scale.get_value())))
    release(pointer)


def test_a_closed_player_keeps_no_pictures(pictures, player, pointer):
    ready(player)
    drag(player, pointer, [0.5, 0.6])
    run_until(lambda: shows(player, int(player.scale.get_value())))
    release(pointer)
    player.window.nav.pop()
    run_until(lambda: player.stopped)
    assert not player.preview._textures
    assert player.preview.picture.get_paintable() is None


def test_the_round_buttons_do_not_wait_for_the_first_layout(player, monkeypatch):
    """A stream can start before the video's page was given its size."""
    monkeypatch.setattr(player.overlay, "get_height", lambda: 0)
    player._reveal_center()
    assert player.center.get_reveal_child()


def test_a_tap_on_the_bar_loads_no_picture(pictures, player, pointer, demo):
    ready(player)
    pointer.move(player.scale, *at(player, 0.6))
    wait(50)
    pointer.press()
    wait(200)
    assert player.seek_bar.bubble.get_visible()
    assert not player.preview.picture.get_visible() and asked(demo) == []
    release(pointer)
    assert len(player.jumps) == 1


def test_touching_the_thumb_loads_no_picture(pictures, player, pointer, demo):
    ready(player)
    player.media.pause()
    wait(300)
    start, end = player.scale.get_slider_range()
    pointer.move(player.scale, (start + end) / 2, player.scale.get_height() / 2)
    wait(50)
    pointer.press()
    wait(200)
    assert player.seek_bar.bubble.get_visible()
    assert not player.preview.picture.get_visible() and asked(demo) == []
    release(pointer)
