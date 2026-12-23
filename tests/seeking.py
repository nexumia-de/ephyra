"""Dragging the player's seek bar under a real pointer: fixtures and
helpers of the UI tests of the bar and of its picture."""
from pathlib import Path

import pytest
from gi.repository import GLib, Graphene
from phosh_toolkit import router

from conftest import owning_main_context, run_until
from pointer import Pointer

TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"   # 30 s
# A press that happens to land on the thumb of the playing film keeps its
# distance to the thumb's middle for the whole drag (GtkRange), up to about
# 13 px of 290 (#173). So a drag ends within GRAB seconds of its share, and
# only these shares, past the bar's ends, surely take the thumb there.
GRAB = 1.5
START, END = -0.07, 1.07


@pytest.fixture
def pointer():
    try:
        pointer = Pointer()
    except OSError as e:
        pytest.skip(f"no pointer to move: {e}")
    yield pointer
    pointer.release()
    pointer.close()


@pytest.fixture
def player(app, demo, signed_in, monkeypatch):
    """A film of 30 s that plays, with its jumps noted in `jumps`."""
    from ephyra.window import Window
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)
    demo.media = TRACKS.read_bytes()
    window = Window(app, signed_in)
    window.set_default_size(360, 720)
    window.present()
    movie = next(i for i in demo.library["items"] if i["Type"] == "Movie")
    with owning_main_context():
        window.play(movie, 0)
        page = window.nav.get_visible_page()
        run_until(lambda: page.started and page.media.is_seekable()
                  and page.position() > 0.2 and page.scale.get_width() > 200, 20)
        page._show_controls()
        page.jumps = []
        seek = page.media.seek

        def noted(timestamp):
            page.jumps.append(timestamp / 1_000_000)
            seek(timestamp)
        page.media.seek = noted
        yield page
        if not page.stopped:
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


def wait(ms):
    """Let the main loop run for a while."""
    over = []
    GLib.timeout_add(ms, lambda: over.append(True) and False)
    run_until(lambda: over)


def at(player, share):
    """The point of the bar's trough that stands for `share` of the film."""
    trough = player.scale.get_range_rect()
    return trough.x + share * trough.width, player.scale.get_height() / 2


def drag(player, pointer, shares):
    """Press at the first share and move on through the others, held."""
    pointer.move(player.scale, *at(player, shares[0]))
    wait(50)
    pointer.press()
    wait(50)
    for share in shares[1:]:
        pointer.move(player.scale, *at(player, share))
        wait(20)


def release(pointer):
    pointer.release()
    wait(100)


def bounds(widget, player):
    ok, rect = widget.compute_bounds(player.overlay)
    assert ok
    return rect


def thumb(player):
    """The middle of the thumb as drawn, in the overlay's coordinates."""
    start, end = player.scale.get_slider_range()
    ok, point = player.scale.compute_point(
        player.overlay, Graphene.Point().init((start + end) / 2, 0))
    assert ok
    return point.x
