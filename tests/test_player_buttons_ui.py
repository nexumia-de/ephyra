"""The player's buttons on a phone and in a wide window (issue #127):
44 px, Next Episode below the seek bar, Fullscreen only with room,
seconds on the skip buttons, Play Now in the accent. Needs a display."""
import pytest

from conftest import owning_main_context, run_until
from test_offline_ui import labels, walk  # skips without a display
from test_ui import _episode_window, visible

from gi.repository import Adw, Gdk, Graphene, Gtk  # noqa: E402


@pytest.fixture
def player(request, app, demo, monkeypatch):
    """An episode with a next one, playing in a window of this size."""
    width, height = request.param
    # No fades: a colour is final as soon as it is set.
    monkeypatch.setattr(Gtk.Settings.get_default().props,
                        "gtk_enable_animations", False)
    window, episode = _episode_window(app, demo, monkeypatch)
    window.set_default_size(width, height)
    with owning_main_context():
        window.play(episode, 0)
        page = visible(window)
        run_until(lambda: page.started and page.next_button.get_visible(), 20)
        page.media.pause()
        page._show_controls()
        run_until(lambda: page.next_button.get_width() > 0
                  and page.rotator.props.narrow == (width < 600))
        yield page
        if not page.stopped:
            window.nav.pop()
            run_until(lambda: page.stopped)
        window.destroy()


def header_buttons(player):
    bar = next(w for w in walk(player.view) if isinstance(w, Adw.HeaderBar))
    return [w for w in walk(bar) if isinstance(w, Gtk.Button) and w.get_mapped()
            and w.get_ancestor(Gtk.WindowControls) is None]


def place(widget, player):
    ok, bounds = widget.compute_bounds(player.view)
    assert ok
    return bounds


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_a_narrow_player(player):
    found = header_buttons(player)
    assert player.settings_button in found and player.rotate_button in found
    assert player.fullscreen_button not in found and player.next_button not in found
    assert len(found) == 3      # and Back
    for button in [*found, player.next_button]:
        assert (button.get_width(), button.get_height()) == (44, 44)
    # Next Episode: right end of the row under the seek bar.
    after, bar = place(player.next_button, player), place(player.scale, player)
    assert after.get_y() >= bar.get_y() + bar.get_height() - 9
    # All of it takes the tap, also where it reaches out of its row.
    x = after.get_x() + 22
    for y in (after.get_y() + 1, after.get_y() + 43):
        hit = player.view.pick(x, y, Gtk.PickFlags.DEFAULT)
        assert hit is player.next_button or hit.is_ancestor(player.next_button)
    assert after.get_x() + after.get_width() >= 360 - 30
    # Fullscreen all the same (F, or from the sideways phone): a way out.
    player.window.is_fullscreen = lambda: True
    player._on_fullscreened()
    assert player.fullscreen_button.get_visible()
    assert player.fullscreen_button.get_tooltip_text() == "Leave Fullscreen"


@pytest.mark.parametrize("player", [(1000, 700)], indirect=True)
def test_a_wide_player_keeps_fullscreen(player):
    run_until(player.fullscreen_button.get_mapped)
    assert player.rotate_button not in header_buttons(player)
    assert player.next_button not in header_buttons(player)
    assert player.next_button.get_mapped()


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_the_seek_bar_stays_where_it_is_when_the_next_episode_is_known(player):
    def height():
        return player.scale.get_parent().measure(Gtk.Orientation.VERTICAL, 360)[0]
    known = height()
    player.next_button.set_visible(False)
    assert height() == known


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_subtitles_and_the_card_stay_above_the_controls(player):
    player.subtitle_label.set_label("Hello")
    player.subtitle_label.set_visible(True)
    player.skipper.card.offer(player.skipper.next_episode)
    top = place(player.bottom_bar, player).get_y()
    for widget in (player.subtitle_label, player.skipper.card):
        run_until(lambda w=widget: w.get_height() > 1)
        bounds = place(widget, player)
        assert 0 < top - (bounds.get_y() + bounds.get_height()) < 30


@pytest.mark.parametrize("player", [(720, 360)], indirect=True)
def test_a_subtitle_fits_between_the_buttons_and_the_bar_of_a_turned_phone(player):
    player.subtitle_label.set_label("Hello")
    player.subtitle_label.set_visible(True)
    run_until(lambda: player.subtitle_label.get_height() > 1
              and player.play_button.get_height() > 1)
    buttons = place(player.play_button, player)
    line = place(player.subtitle_label, player)
    assert line.get_y() >= buttons.get_y() + buttons.get_height()


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_a_video_that_cannot_be_played_still_offers_the_next_episode(player):
    """The bar with the button is hidden then."""
    following = player.skipper.next_episode
    player._fail("Broken", "details")
    page = player.stack.get_visible_child()
    button = next(w for w in walk(page) if isinstance(w, Gtk.Button)
                  and w.get_label() == "Next Episode")
    assert button.get_visible() and not player.view.get_reveal_bottom_bars()
    player.next_button.set_visible(False)       # as for the last episode
    assert not button.get_visible()
    player.next_button.set_visible(True)
    window = player.window
    button.emit("clicked")
    after = visible(window)
    assert after is not player and after.item["Id"] == following["Id"]
    window.nav.pop()
    run_until(lambda: after.stopped)


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_the_skip_buttons_show_their_seconds(player):
    back, forward = (player.transport.get_first_child(), player.transport.get_last_child())
    assert labels(back) == ["10"] and labels(forward) == ["30"]
    assert back.get_tooltip_text() == "Back 10 Seconds"
    assert forward.get_tooltip_text() == "Forward 30 Seconds"
    for button in (back, forward):
        assert button.get_width() == button.get_height() >= 56


@pytest.mark.parametrize("player", [(360, 720)], indirect=True)
def test_play_now_has_the_accent(player):
    """Proves something only from libadwaita 1.6 on, where .osd makes the
    accent white; 1.5, the test host's, passes without the rule too."""
    card = player.skipper.card
    card.offer(player.skipper.next_episode)
    play = next(w for w in walk(card) if isinstance(w, Gtk.Button)
                and w.get_label() == "Play Now")
    run_until(lambda: play.get_mapped() and play.get_width() > 0)
    picture = Gtk.WidgetPaintable.new(play)

    def drawn():
        snapshot = Gtk.Snapshot()
        picture.snapshot(snapshot, play.get_width(), play.get_height())
        return snapshot.to_node()
    run_until(lambda: drawn() is not None)
    area = Graphene.Rect()
    # Beside the text, inside the pill.
    area.init(6, play.get_height() / 2, 1, 1)
    texture = play.get_native().get_renderer().render_texture(drawn(), area)
    data, _stride = Gdk.TextureDownloader.new(texture).download_bytes()
    blue, green, red, _alpha = data.get_data()[:4]
    assert (red, green, blue) == (0x00, 0xa4, 0xdc)
