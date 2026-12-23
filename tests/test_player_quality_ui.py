"""The streaming quality in the player's Playback Settings (#125): for
the video that plays and the episodes after it, not for the preferences.
The demo server records what was asked for; it converts nothing."""
import os
from pathlib import Path

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from phosh_toolkit import router  # noqa: E402

from ephyra import settings  # noqa: E402

TRACKS = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"   # 30 s
EPISODE = "770b908b6aad4ce9da249cbe6fd219cd"     # S1:E6, one follows
AWAY = 4_000_000    # the preference's default for the route of the tests


@pytest.fixture
def window(app, demo, signed_in, monkeypatch):
    from ephyra.window import Window
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)
    demo.media = TRACKS.read_bytes()
    window = Window(app, signed_in)
    window.set_default_size(360, 720)
    window.present()
    with owning_main_context():
        yield window
        page = window.nav.get_visible_page()
        if hasattr(page, "stopped"):
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


def play(window, item):
    window.play(item, 0)
    player = window.nav.get_visible_page()
    run_until(lambda: player.started, 20)
    return player


def movie(demo):
    return next(i for i in demo.library["items"] if i["Type"] == "Movie")


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def groups(player):
    """{title: [(row title, its check button)]} of the sheet, in order."""
    return {group.get_title(): [
                (row.get_title(), row.get_activatable_widget())
                for row in walk(group) if isinstance(row, Adw.ActionRow)]
            for group in walk(player.sheet.list)
            if isinstance(group, Adw.PreferencesGroup)}


def checked(player):
    return [title for title, check in groups(player)["Quality"]
            if check.get_active()]


def choose(player, title):
    """Tap a quality; returns once the new stream runs."""
    before = player.stream.play_session_id
    player.open_settings()
    dict(groups(player)["Quality"])[title].activate()
    run_until(lambda: player.started and player.stream is not None
              and player.stream.play_session_id != before, 20)


def asked(demo):
    request = demo.playback_requests[-1]
    assert request["DeviceProfile"]["MaxStreamingBitrate"] == \
        request["MaxStreamingBitrate"]
    return request["MaxStreamingBitrate"]


def test_a_film_without_tracks_to_choose_offers_the_quality(window, demo):
    player = play(window, movie(demo))
    assert player.settings_button.get_visible()
    player.open_settings()
    assert [title for title, _ in groups(player)["Quality"]] == \
        [name for _, name in settings.QUALITIES]
    assert asked(demo) == AWAY and checked(player) == ["4 Mbit/s"]


def test_a_choice_goes_on_from_the_position_and_keeps_the_rest(window, demo):
    demo.media_streams = [
        {"Index": 0, "Type": "Video", "Codec": "vp8"},
        {"Index": 1, "Type": "Audio", "DisplayTitle": "English"},
        {"Index": 2, "Type": "Audio", "DisplayTitle": "German"}]
    player = play(window, movie(demo))
    first = player.stream.play_session_id
    player.choose_audio(2)
    player.toggle_play()
    player.seek_to(12)
    choose(player, "1.5 Mbit/s")
    assert asked(demo) == 1_500_000
    assert demo.playback_requests[-1]["AudioStreamIndex"] == 2
    assert player.position() == pytest.approx(12, abs=1)
    assert not player.media.get_playing()
    assert not player.sheet.is_open
    assert first in [p["PlaySessionId"] for path, p in demo.reports
                     if path.endswith("/Stopped")]
    player.open_settings()
    assert checked(player) == ["1.5 Mbit/s"]
    # Original: no limit, which is asked for as a very high one.
    player.close_settings()
    choose(player, "Original")
    assert asked(demo) == 140_000_000
    player.open_settings()
    assert checked(player) == ["Original"]


def test_the_choice_is_for_the_next_episodes_not_for_later_videos(window, demo):
    account = window.connection.account
    player = play(window, demo.items[EPISODE])
    run_until(lambda: player.skipper.next_episode is not None, 20)
    choose(player, "1.5 Mbit/s")
    run_until(lambda: player.skipper.next_episode is not None, 20)
    player.play_next()
    following = window.nav.get_visible_page()
    assert following is not player
    run_until(lambda: following.started, 20)
    assert asked(demo) == 1_500_000
    following.open_settings()
    assert checked(following) == ["1.5 Mbit/s"]
    window.nav.pop()
    run_until(lambda: following.stopped)
    assert (account.quality_home, account.quality_away) == (0, AWAY)
    play(window, movie(demo))
    assert asked(demo) == AWAY


def test_what_is_used_most_comes_first(window, demo):
    demo.media_streams = [
        {"Index": 0, "Type": "Video", "Codec": "vp8"},
        {"Index": 1, "Type": "Audio", "DisplayTitle": "English"},
        {"Index": 2, "Type": "Audio", "DisplayTitle": "German"},
        {"Index": 3, "Type": "Subtitle", "DisplayTitle": "English"}]
    player = play(window, movie(demo))
    player.open_settings()
    assert list(groups(player)) == ["Subtitles", "Audio", "Quality"]


@pytest.mark.parametrize("told_by", ["policy", "source"])
def test_an_account_that_may_not_convert_is_told_so(window, demo, told_by):
    """The server sends the video as it is then, whatever the limit.
    PlaybackInfo says so only for an account that may not even have it
    repackaged; otherwise only the user's policy does."""
    demo.may_convert = told_by != "policy"
    player = play(window, movie(demo))
    run_until(lambda: player.may_convert is not None)
    player.stream.source["SupportsTranscoding"] = told_by != "source"
    player.open_settings()
    assert player.settings_button.get_visible()
    [group] = [g for g in walk(player.sheet.list)
               if isinstance(g, Adw.PreferencesGroup)]
    assert "may not have videos converted" in group.get_description()
    assert not any(check.is_sensitive() for _, check in groups(player)["Quality"])


def test_a_file_on_this_device_has_no_quality(window, demo):
    player = play(window, movie(demo))
    player.is_local = True
    player._update_settings_button()
    assert not player.settings_button.get_visible()
    player.open_settings()
    assert groups(player) == {}


@pytest.mark.parametrize("width, height", [(360, 720), (720, 360), (1000, 700)])
def test_the_sheet_fits(window, demo, width, height):
    demo.media_streams = [
        {"Index": 0, "Type": "Video", "Codec": "vp8"},
        {"Index": 1, "Type": "Audio", "DisplayTitle": "English - AC3 - 5.1 - Default"},
        {"Index": 2, "Type": "Audio", "DisplayTitle": "German - TrueHD - 7.1"},
        {"Index": 3, "Type": "Subtitle", "DisplayTitle": "English - SUBRIP"}]
    window.set_default_size(width, height)
    player = play(window, movie(demo))
    # Laid out: the width decides whether the groups are side by side.
    run_until(lambda: player.overlay.get_width() > 0)
    player.open_settings()
    wide = width >= 600
    assert player.sheet.list.get_orientation() == (
        Gtk.Orientation.HORIZONTAL if wide else Gtk.Orientation.VERTICAL)
    minimum = player.sheet.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    assert minimum <= (600 if wide else 360)
