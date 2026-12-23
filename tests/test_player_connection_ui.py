"""The player on a bad network: a lost connection is named as such and
gone on from, a stalled stream shows the spinner (#122). The demo server
stops answering (`down`) or stops sending (`stall_after`, `flow`)."""
import os
from pathlib import Path

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from phosh_toolkit import router  # noqa: E402

TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"   # 30 s


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def error_page(player):
    """(title, description, button labels) of the error page, or None."""
    if player.stack.get_visible_child_name() != "error":
        return None
    page = player.stack.get_child_by_name("error")
    assert isinstance(page, Adw.StatusPage)
    return (page.get_title(), page.get_description(),
            [w.get_label() for w in walk(page.get_child())
             if isinstance(w, Gtk.Button) and w.get_label()])


@pytest.fixture
def player(app, demo, signed_in, monkeypatch):
    """A film of 30 s that plays; the server sends all of it."""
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
        yield page
        demo.down = False
        demo.flow.set()
        if not page.stopped:
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


def runs_after(player, seconds):
    return lambda: (player.media is not None and player.started
                    and player.media.is_seekable()
                    and player.position() > seconds)


def lose_connection(player, demo):
    """The server is gone, and the person jumps forward."""
    run_until(runs_after(player, 0.5), 20)
    demo.down = True
    player.seek_to(12)
    run_until(lambda: error_page(player), 20)


LOST = ("Connection Lost",
        "The video stopped because the server can’t be reached", ["Try Again"])


def test_a_lost_connection_is_not_blamed_on_the_file(player, demo):
    demo.stall_after = 40_000
    lose_connection(player, demo)
    assert error_page(player) == LOST
    run_until(lambda: player.conn.state == "offline")

    # Still gone: the page comes back, also without a stream.
    player.lost.stop()
    player._try_again()
    assert error_page(player) is None
    run_until(lambda: error_page(player), 20)
    assert error_page(player) == ("Connection Lost",
                                  "The server can’t be reached", ["Try Again"])

    # Back: Try Again goes on where the person had jumped to.
    demo.down = False
    demo.flow.set()
    player.lost.stop()
    player._try_again()
    run_until(runs_after(player, 9), 20)
    assert player.position() < 16
    assert demo.playback_requests[-1]["EnableDirectPlay"]


def test_playing_goes_on_by_itself_when_the_server_is_back(player, demo):
    demo.stall_after = 40_000
    run_until(lambda: player.stream is not None)
    first = player.stream.play_session_id
    lose_connection(player, demo)
    run_until(lambda: player.conn.state == "offline")
    demo.down = False
    demo.flow.set()
    player.lost._look()
    run_until(runs_after(player, 9), 20)
    assert player.media.get_playing() and not player.lost.waiting
    # The server hears now that the first stream ended, and where.
    stopped = [p for path, p in demo.reports if path.endswith("/Stopped")]
    assert [p["PlaySessionId"] for p in stopped] == [first]
    assert stopped[0]["PositionTicks"] >= 9 * 10_000_000


def test_leaving_the_page_ends_the_lost_stream(player, demo):
    run_until(lambda: player.stream is not None)
    first = player.stream.play_session_id
    demo.stall_after = 40_000
    lose_connection(player, demo)
    run_until(lambda: player.conn.state == "offline")
    demo.down = False
    demo.flow.set()
    player.window.nav.pop()
    run_until(lambda: any(path.endswith("/Stopped") and p["PlaySessionId"] == first
                          for path, p in demo.reports))
    # The player may find the server again by itself and report the stop
    # before the page has slid away.
    run_until(lambda: player.stopped)
    assert not player.lost.waiting


def test_a_paused_video_stays_paused_when_the_server_is_back(player, demo):
    demo.stall_after = 40_000
    lose_connection(player, demo)
    run_until(lambda: player.conn.state == "offline")
    player._pause_for_screen_off()
    demo.down = False
    demo.flow.set()
    player.lost._look()
    run_until(lambda: player.started, 20)
    assert not player.media.get_playing()
    player.toggle_play()
    run_until(runs_after(player, 9), 20)


def test_a_stream_that_keeps_failing_is_asked_for_once(player, demo, monkeypatch):
    """The server answers, only its stream does not: no endless loop."""
    run_until(runs_after(player, 0.5), 20)
    client = player.conn.jellyfin.http
    monkeypatch.setattr(client, "open", lambda *a, **k: (_ for _ in ()).throw(
        router.HttpError(router.NETWORK, "refused")))
    before = len(demo.playback_requests)
    player.seek_to(12)
    run_until(lambda: len(demo.playback_requests) == before + 1, 20)
    run_until(lambda: error_page(player), 20)
    with pytest.raises(TimeoutError):
        run_until(lambda: len(demo.playback_requests) > before + 1, 2)
    assert error_page(player)[0] == "Connection Lost"


def test_a_stream_that_only_started_has_not_played(player, monkeypatch):
    """Prepared but not running yet: a failure now is still the same one,
    so it must not earn another try by itself."""
    run_until(runs_after(player, 0.5), 20)
    player.lost._tried = True
    with monkeypatch.context() as standing:
        standing.setattr(player.media, "position_now", lambda: 0)
        player.stall.start(GLib.get_monotonic_time())
        player._check_stall()
        assert player.lost._tried
    run_until(lambda: not player.lost._tried, 5)


def test_a_choice_made_while_the_connection_is_gone_is_kept(player, demo):
    """Another audio track in a converted stream asks the server again:
    when that fails, going on still knows the stream left behind."""
    run_until(runs_after(player, 0.5), 20)
    first = player.stream.play_session_id
    source = player.stream.media_source_id
    demo.down = True
    player.audio_index = 2
    player._reload()
    run_until(lambda: error_page(player), 20)
    demo.down = False
    player.lost.stop()
    player._try_again()
    run_until(lambda: player.stream is not None, 20)
    # The index counts only with its media source.
    assert demo.playback_requests[-1]["AudioStreamIndex"] == 2
    assert demo.playback_requests[-1]["MediaSourceId"] == source
    assert first in [p["PlaySessionId"] for path, p in demo.reports
                     if path.endswith("/Stopped")]


def test_the_screen_turning_off_while_the_server_is_asked_again(player, demo):
    demo.stall_after = 40_000
    lose_connection(player, demo)
    run_until(lambda: player.conn.state == "offline")
    demo.down = False
    demo.flow.set()
    player.lost.stop()
    player._try_again()
    player._pause_for_screen_off()
    run_until(lambda: player.started, 20)
    assert not player.media.get_playing()


def test_convert_on_the_server_plays_also_what_was_paused(player, demo):
    run_until(runs_after(player, 0.5), 20)
    player.toggle_play()
    player._retry_transcoded()
    run_until(lambda: player.media is not None, 20)
    assert player.media.get_playing()


def test_a_file_the_phone_cant_play_still_offers_to_convert(player, demo):
    run_until(runs_after(player, 0.5), 20)
    player.window.nav.pop()
    run_until(lambda: player.stopped)
    demo.media = bytes(range(256)) * 4096
    player.window.play(player.item, 0)
    page = player.window.nav.get_visible_page()
    run_until(lambda: error_page(page), 20)
    title, _, buttons = error_page(page)
    assert title == "Can’t Play This" and "Convert on the Server" in buttons


def test_a_stalled_stream_shows_the_spinner(player, demo):
    run_until(runs_after(player, 0.5), 20)
    assert not player.waiting.get_visible()
    # The jump asks for a part the server is slow to send.
    demo.stall_after = 0
    player.seek_to(12)
    run_until(player.waiting.get_visible, 5)
    assert not player.converting.get_visible()
    player._show_controls()
    assert not player.center.get_reveal_child()
    assert player.media.get_playing() and error_page(player) is None
    demo.flow.set()
    run_until(lambda: not player.waiting.get_visible(), 10)
    assert player.center.get_reveal_child()


def test_a_stream_that_dries_up_shows_the_spinner(player, demo):
    """Without a jump: the server stops sending in the middle."""
    player.window.nav.pop()
    run_until(lambda: player.stopped)
    demo.stall_after = 40_000
    player.window.play(player.item, 0)
    page = player.window.nav.get_visible_page()
    run_until(runs_after(page, 0.5), 20)
    run_until(page.waiting.get_visible, 25)
    demo.flow.set()
    run_until(lambda: not page.waiting.get_visible(), 10)
