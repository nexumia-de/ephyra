"""What is on the phone, said where a season is downloaded (issue #113,
docs/downloads.md#a-season): the season button, the episode rows, the
finished button of a movie and the series row of the Downloads page.
Needs a display."""
import pytest

from conftest import run_until
from test_offline_ui import by_label, labels, walk, window_for

from gi.repository import Adw, Gtk  # noqa: E402
from phosh_toolkit.http import NETWORK, HttpError  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra.offline import manager  # noqa: E402

SEASON = "56a3efedb71da8708a03fab04616ab8c"   # Season 1, 6 episodes
MOVIE = "97ad993bf16905897954eb9e2fcd41cb"


@pytest.fixture
def window(app, demo, monkeypatch):
    """Signed in, with a network on which nothing may be downloaded."""
    found, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: found.main is not None and conn.state == REMOTE)
    conn.account.download_network = "home"
    found.offline.downloads.update_allowed()
    yield found
    found.destroy()


def open_page(window, item):
    window.show_item(item)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    return page


def season_page(window, demo):
    page = open_page(window, demo.items[SEASON])
    ids = [i["Id"] for i in sorted(
        (i for i in demo.items.values() if i.get("SeasonId") == SEASON),
        key=lambda i: i["IndexNumber"])]
    assert len(ids) == 6
    return page, ids


def tap(page, label):
    by_label(page, label).get_parent().emit("clicked")


def subtitles(page):
    return [w.get_subtitle() for w in walk(page) if isinstance(w, Adw.ActionRow)]


def fake_states(window, monkeypatch, states):
    """The pages see `states` ({id: (state, fraction)}) from now on."""
    downloads = window.offline.downloads
    monkeypatch.setattr(downloads, "state",
                        lambda i, jobs=None: states.get(i, (manager.NONE, None)))
    downloads.emit("changed")


def test_a_season_says_what_is_really_on_the_phone(window, demo):
    page, ids = season_page(window, demo)
    assert not any("phone" in s for s in subtitles(page))
    tap(page, "Download Season")
    # At once, before the server answered, and while everything waits.
    assert by_label(page, "Downloading 0 of 6") is not None
    index = window.offline.index
    run_until(lambda: all(i in index for i in ids))
    assert by_label(page, "Downloading 0 of 6") is not None
    assert by_label(page, "Remove Season Downloads") is None
    assert all(s.endswith("min · Waiting for a network that is allowed")
               for s in subtitles(page))
    # Allowed: only when all are there the button removes them.
    window.connection.account.download_network = "any"
    window.offline.downloads.update_allowed()
    run_until(lambda: by_label(page, "Remove Season Downloads") is not None, 20)
    assert all(index.playable(i) for i in ids)
    assert all(s.endswith("min · On this device") for s in subtitles(page))
    tap(page, "Remove Season Downloads")
    assert by_label(page, "Download Season") is not None
    assert not any("phone" in s for s in subtitles(page))


def test_cancelling_a_season_keeps_the_finished_episodes(window, demo, monkeypatch):
    page, ids = season_page(window, demo)
    downloads = window.offline.downloads
    tap(page, "Download Season")
    run_until(lambda: all(i in window.offline.index for i in ids))
    states = {i: (manager.QUEUED, None) for i in ids}
    states[ids[0]] = states[ids[1]] = (manager.READY, 1.0)
    states[ids[2]] = (manager.DOWNLOADING, 0.4)
    states[ids[3]] = (manager.FAILED_STATE, None)
    with monkeypatch.context() as patch:
        fake_states(window, patch, states)
        assert by_label(page, "Downloading 2 of 6") is not None
        assert subtitles(page)[2].endswith("min · Downloading 40\u00a0%")
        # The row opens the episode, so it promises no "tap to try again".
        assert subtitles(page)[3].endswith("min · Failed")
        toasts = []
        patch.setattr(window.toasts, "add_toast", toasts.append)
        tap(page, "Downloading 2 of 6")
    assert set(window.offline.index.records) == set(ids[:2])
    # A second tap by mistake costs nothing: Undo queues them again.
    toasts[0].emit("button-clicked")
    assert all(downloads.state(i)[0] == manager.QUEUED for i in ids)


def test_cancelling_before_the_server_answered_downloads_nothing(window, demo):
    page, ids = season_page(window, demo)
    answers = []
    call = window.connection.call
    window.connection.call = lambda work, done, *args: call(
        work, lambda *result: (answers.append(1), done(*result)), *args)
    tap(page, "Download Season")
    tap(page, "Downloading 0 of 6")
    assert by_label(page, "Download Season") is not None
    run_until(lambda: len(answers) >= 6)
    assert len(window.offline.index) == 0


def test_undo_brings_back_episodes_the_server_was_still_asked_for(
        window, demo, monkeypatch):
    """A double tap: the second one cancels before all answers are there."""
    page, ids = season_page(window, demo)
    downloads = window.offline.downloads
    held, call, toasts = [], window.connection.call, []
    monkeypatch.setattr(window.connection, "call", lambda work, done, *args: (
        held.append((work, done, *args)) if args and args[0] in ids[answered:]
        else call(work, done, *args)))
    monkeypatch.setattr(window.toasts, "add_toast", toasts.append)
    for answered in (0, 3):
        tap(page, "Download Season")
        run_until(lambda: all(i in window.offline.index for i in ids[:answered]))
        tap(page, "Downloading 0 of 6")
        assert by_label(page, "Download Season") is not None
        toasts.pop().emit("button-clicked")
        assert by_label(page, "Downloading 0 of 6") is not None
        answered = 6
        while held:
            call(*held.pop())
        run_until(lambda: all(i in window.offline.index for i in ids))
        assert all(downloads.state(i)[0] == manager.QUEUED for i in ids)
        downloads.remove_all()


def test_a_season_that_stopped_can_be_tried_again(window, demo, monkeypatch):
    from ephyra import download_actions
    page, ids = season_page(window, demo)
    states = {i: (manager.READY, 1.0) for i in ids}
    states[ids[4]] = (manager.FAILED_STATE, None)
    states[ids[5]] = (manager.PAUSED_STATE, 0.5)
    fake_states(window, monkeypatch, states)
    retried = []
    monkeypatch.setattr(download_actions, "retry", lambda _w, i: retried.append(i))
    tap(page, "Download Stopped · Try Again")
    assert retried == ids[4:]


def test_a_season_that_cannot_be_downloaded_says_so_once(window, demo, monkeypatch):
    page, _ids = season_page(window, demo)
    said = []
    monkeypatch.setattr(window, "toast", said.append)

    def refused(_item_id):
        raise HttpError(NETWORK, "Could not connect to 127.0.0.1: Connection refused")
    monkeypatch.setattr(window.offline.downloads, "fetch_details", refused)
    tap(page, "Download Season")
    run_until(lambda: by_label(page, "Download Season") is not None)
    assert said == ["Can’t download: the server can’t be reached"]


def test_the_finished_button_of_a_movie_names_what_it_does(window, demo):
    window.connection.account.download_network = "any"
    window.offline.downloads.update_allowed()
    page = open_page(window, demo.items[MOVIE])
    tap(page, "Download")
    run_until(lambda: by_label(page, "Remove Download") is not None, 20)
    assert by_label(page, "Remove Download").get_icon_name() == "user-trash-symbolic"
    line = next(w for w in walk(page) if isinstance(w, Gtk.Label)
                and w.get_label().startswith("On this device · "))
    assert line.get_visible() and line.has_css_class("dimmed")
    tap(page, "Remove Download")
    assert by_label(page, "Download") is not None and not line.get_visible()


def test_the_series_row_sums_up_what_is_running(window, demo, monkeypatch):
    page, ids = season_page(window, demo)
    tap(page, "Download Season")
    run_until(lambda: all(i in window.offline.index for i in ids))
    window.nav.pop()
    window.main.show("downloads")
    downloads = window.main.content_pages["downloads"]
    downloads.load()

    def line():
        return next(w for w in walk(downloads)
                    if isinstance(w, Adw.ExpanderRow)).get_subtitle()
    assert line() == "6 episodes · 0 of 6 done"
    # It follows the downloads without being built again.
    states = {i: (manager.QUEUED, None) for i in ids}
    states[ids[0]] = (manager.READY, 1.0)
    states[ids[1]] = (manager.FAILED_STATE, None)
    fake_states(window, monkeypatch, states)
    assert line() == "6 episodes · 1 of 6 done · 1 stopped"
    fake_states(window, monkeypatch, {i: (manager.READY, 1.0) for i in ids})
    assert "done" not in line() and line().startswith("6 episodes")
    assert "Harbour Tales" in labels(downloads)
