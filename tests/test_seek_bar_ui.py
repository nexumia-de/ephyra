"""The seek bar under a real pointer (#126): a drag jumps once, when it
is let go, shows the time it stands for and is not disturbed by the
video; taps, keys and the wheel jump at once."""
import os
from pathlib import Path

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib, Graphene, Gtk  # noqa: E402

from phosh_toolkit import router  # noqa: E402

from ephyra import text  # noqa: E402
from pointer import Pointer  # noqa: E402

TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"   # 30 s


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


def test_a_drag_jumps_once_when_it_is_let_go(player, pointer):
    drag(player, pointer, [0.2 + i * 0.025 for i in range(21)])
    assert player.jumps == []
    release(pointer)
    assert player.jumps == [pytest.approx(0.7 * 30, abs=1)]
    run_until(lambda: player.position() > 20, 10)


def test_the_video_does_not_move_a_held_thumb(player, pointer):
    drag(player, pointer, [0.3, 0.5, 0.8])
    before = player.position()
    run_until(lambda: player.position() > before + 0.6, 10)
    assert player.scale.get_value() == pytest.approx(24, abs=1)
    # The time under the bar is still the video's.
    assert player.position_label.get_label() == text.clock(player.position())
    assert player.jumps == []
    release(pointer)
    assert player.jumps == [pytest.approx(24, abs=1)]


def test_the_target_time_is_above_the_thumb(player, pointer):
    bubble = player.seek_bar.bubble
    assert not bubble.get_visible()
    drag(player, pointer, [0.3, 0.5])
    run_until(lambda: bubble.get_width() > 0)
    assert bubble.get_label() in ("0:14", "0:15", "0:16")
    box, bar = bounds(bubble, player), bounds(player.scale, player)
    assert box.get_center().x == pytest.approx(thumb(player), abs=2)
    assert box.get_y() + box.get_height() < bar.get_y()
    # At both ends it stays inside the window.
    for share, label in ((0, "0:00"), (1, "0:30")):
        pointer.move(player.scale, *at(player, share))
        wait(100)
        assert bubble.get_label() == label
        box = bounds(bubble, player)
        assert box.get_x() >= 0
        assert box.get_x() + box.get_width() <= player.overlay.get_width()
    pointer.move(player.scale, *at(player, 0.4))
    wait(50)
    release(pointer)
    assert not bubble.get_visible()


def test_the_controls_stay_while_the_bar_is_held(player, pointer, monkeypatch):
    monkeypatch.setattr("ephyra.player.HIDE_AFTER", 1)
    drag(player, pointer, [0.3, 0.4])
    wait(2300)
    assert player.view.get_reveal_bottom_bars()
    player._toggle_controls()      # a second finger on the video
    assert player.view.get_reveal_bottom_bars()
    release(pointer)
    run_until(lambda: not player.view.get_reveal_bottom_bars(), 5)


def test_a_tap_a_key_and_the_wheel_jump_at_once(player, pointer):
    drag(player, pointer, [0.5])
    release(pointer)
    assert player.jumps == [pytest.approx(15, abs=1)]
    player.media.pause()
    wait(300)
    before = player.scale.get_value()      # the key frame it landed on
    player.scale.emit("move-slider", Gtk.ScrollType.STEP_LEFT)
    assert len(player.jumps) == 2
    assert player.jumps[1] == pytest.approx(before - 10, abs=0.5)
    pointer.press(5)      # the wheel
    pointer.release(5)
    wait(100)
    assert len(player.jumps) == 3


def test_touching_the_thumb_without_moving_it_does_not_jump(player, pointer):
    player.media.pause()
    wait(300)
    start, end = player.scale.get_slider_range()
    pointer.move(player.scale, (start + end) / 2, player.scale.get_height() / 2)
    wait(50)
    pointer.press()
    wait(50)
    assert player.seek_bar.held
    release(pointer)
    assert not player.seek_bar.held and player.jumps == []


def test_a_drag_that_is_taken_away_puts_the_thumb_back(player, pointer):
    """As a cancelled touch, which a mouse can't make: the bar goes away
    under the pointer. Paused, the video itself does not move the thumb."""
    player.media.pause()
    wait(300)
    drag(player, pointer, [0.3, 0.8])
    assert player.scale.get_value() == pytest.approx(24, abs=1)
    player.scale.set_visible(False)
    wait(100)
    assert not player.seek_bar.held and player.jumps == []
    assert player.scale.get_value() == pytest.approx(player.position(), abs=0.1)


def test_a_stream_that_cannot_jump_keeps_its_thumb(player, pointer):
    player.media.seekable = False
    drag(player, pointer, [0.5, 0.8])
    assert player.scale.get_value() < 10
    assert not player.seek_bar.bubble.get_visible()
    release(pointer)
    assert player.jumps == []


def test_the_film_ending_during_a_drag_waits_for_the_release(player, pointer):
    player.seek_to(27)
    player.jumps.clear()
    drag(player, pointer, [0.9, 0.5, 0.4])
    run_until(lambda: player.media.get_ended(), 20)
    wait(200)
    assert not player.stopped
    release(pointer)
    assert player.jumps == [pytest.approx(12, abs=1)]
    run_until(lambda: player.media.get_playing() and player.position() > 12.5, 10)
    assert not player.stopped


def test_letting_go_at_the_end_of_an_ended_film_closes_the_player(player, pointer):
    player.seek_to(27)
    drag(player, pointer, [0.9, 0.95, 1])
    run_until(lambda: player.media.get_ended(), 20)
    assert not player.stopped
    release(pointer)
    run_until(lambda: player.stopped, 10)
    assert player.finished


def test_the_time_follows_the_thumb_in_the_turned_player(player, pointer):
    player.rotator.props.rotated = True
    run_until(lambda: player.overlay.get_width() > player.overlay.get_height())
    wait(200)
    drag(player, pointer, [0.3, 0.6])
    bubble = player.seek_bar.bubble
    run_until(lambda: bubble.get_width() > 0)
    box, bar = bounds(bubble, player), bounds(player.scale, player)
    assert box.get_center().x == pytest.approx(thumb(player), abs=2)
    assert box.get_y() + box.get_height() < bar.get_y()
    # Clear of the round buttons in the middle.
    ok, buttons = player.transport.compute_bounds(player.overlay)
    assert ok and buttons.get_y() + buttons.get_height() <= box.get_y()
    release(pointer)
    assert player.jumps == [pytest.approx(18, abs=1)]
