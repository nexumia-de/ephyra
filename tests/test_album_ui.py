"""An album's page and its tracks in the player (issue #49,
docs/player-controls.md#albums): cover, artist and Play, the rest of
the album after a track, Previous / Next Track and the music player's
bar. Needs a display (CI runs pytest under xvfb-run)."""
import io
import os
import wave

import pytest

from conftest import owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

ALBUM = "2a33ffb1b642d37b6a4aedc133886b96"   # Tidal Sketches, 4 tracks


def song(seconds=3, rate=8000):
    """A silent WAV file, short, so a track ends quickly. Sound only, as an
    album's tracks are: of a short file with sound and video GStreamer
    1.24 sometimes drops one stream without its end, and playback never
    ends (#196, docs/playback.md)."""
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(bytes(2 * seconds * rate))
    return out.getvalue()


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


def album_page(app, signed_in, size=(360, 720)):
    from ephyra.detail import DetailPage
    from ephyra.window import Window
    window = Window(app, signed_in)
    window.set_default_size(*size)
    window.present()
    run_until(lambda: window.main is not None)
    window.show_item({"Id": ALBUM, "Type": "MusicAlbum", "Name": "Tidal Sketches"})
    page = window.nav.get_visible_page()
    assert isinstance(page, DetailPage)
    run_until(lambda: page.stack.get_visible_child_name() == "content", 20)
    return window, page


def test_album_page_has_cover_artist_and_play(app, demo, signed_in):
    from ephyra import album_header
    from ephyra.widgets import Artwork
    window, page = album_page(app, signed_in)
    texts = labels(page)
    assert "The Low Tides · 2020" in texts
    assert "Play" in texts and "Resume" not in texts
    assert [t["IndexNumber"] for t in page.tracks] == [1, 2, 3, 4]
    cover, = widgets_of(page, Artwork)   # no backdrop, no thumbnails
    run_until(lambda: cover.get_width() > 0)
    assert cover.get_width() == cover.get_height() == album_header.COVER
    window.destroy()


def test_album_resumes_after_the_track_listened_to_last(app, demo, signed_in):
    second = next(i for i in demo.items.values() if i.get("Name") == "Driftwood")
    second.setdefault("UserData", {})["Played"] = True
    try:
        window, page = album_page(app, signed_in)
        texts = labels(page)
        assert "Resume" in texts and "From 3. Slack Water" in texts
        window.destroy()
    finally:
        second["UserData"]["Played"] = False


def test_a_track_plays_the_rest_of_the_album(app, demo, signed_in):
    from ephyra.player import PlayerPage
    demo.media = song()
    window, page = album_page(app, signed_in)
    with owning_main_context():
        page._play(page.tracks[1], 0)
        player = window.nav.get_visible_page()
        assert isinstance(player, PlayerPage)
        assert player.item["Name"] == "Driftwood"
        assert not player.fullscreen_button.get_visible()
        assert player.previous_button.get_visible()
        assert player.next_track_button.get_sensitive()
        for button in widgets_of(player.transport, Gtk.Button):
            run_until(lambda b=button: b.get_width() > 0)
            assert button.get_width() >= 44 and button.get_height() >= 44
        assert player.ends_label.get_parent() is player.transport.get_parent()

        # At its end the next track follows in its place.
        run_until(lambda: window.nav.get_visible_page() is not player, 30)
        third = window.nav.get_visible_page()
        assert third.item["Name"] == "Slack Water" and third.queue.index == 2
        stack = window.nav.get_navigation_stack()
        assert not any(stack.get_item(i) is player for i in range(stack.get_n_items()))

        # Next Track by hand; the last track has none after it.
        third.play_track(1)
        last = window.nav.get_visible_page()
        assert last.item["Name"] == "Flood"
        assert not last.next_track_button.get_sensitive()
        # Previous Track in the first seconds: the track before.
        last.previous_track()
        before = window.nav.get_visible_page()
        assert before.item["Name"] == "Slack Water"
        window.nav.pop()
        run_until(lambda: before.stopped)
        assert window.nav.get_visible_page() is page
    window.destroy()


def test_music_player_fits_a_landscape_phone(app, demo, signed_in):
    """720×360: the cover goes beside the names and nothing runs under
    the header or the bottom bar."""
    from ephyra import audio_view
    from ephyra.widgets import Artwork
    demo.media = song()
    window, page = album_page(app, signed_in, size=(720, 360))
    with owning_main_context():
        page._play(page.tracks[0], 0)
        player = window.nav.get_visible_page()
        run_until(lambda: widgets_of(player.overlay, Adw.BreakpointBin))
        playing, = widgets_of(player.overlay, Adw.BreakpointBin)
        cover, = widgets_of(playing, Artwork)
        run_until(lambda: cover.get_width() == cover.get_height()
                  == audio_view.SMALL_COVER)
        height = player.overlay.get_height()
        for widget in [cover] + widgets_of(playing, Gtk.Label):
            ok, bounds = widget.compute_bounds(player.overlay)
            assert ok
            assert bounds.get_y() >= 0
            assert bounds.get_y() + bounds.get_height() <= height
        window.nav.pop()
        run_until(lambda: player.stopped)
    window.destroy()
