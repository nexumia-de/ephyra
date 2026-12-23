"""Videos from the video folders through the real widgets
(docs/local-videos.md): the On This Device row, the pages of local films
and series, the preferences, and starting without the server. Needs a
display."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import settings  # noqa: E402
from ephyra.connection import OFFLINE  # noqa: E402
from test_local_videos import tree  # noqa: E402,F401
from test_offline_ui import by_label, labels, walk, window_for  # noqa: E402


def use_folder(root):
    store = settings.Store()
    account = store.load()
    account.video_folders = [str(root)]
    account.video_default_on = False
    store.save(account)


def test_local_videos_are_on_home_and_have_pages_of_their_own(app, demo, monkeypatch, tree):
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.main.stack.get_visible_child_name() == "home")
    home = window.main.content_pages["home"]
    run_until(lambda: "On This Device" in labels(home), 10)
    assert "Heat" in labels(home) and "Alien" in labels(home)
    videos = window.offline.videos
    heat = next(m for m in videos.movies.values() if m["Name"] == "Heat")
    # The film's page: plays, marks and favourites without the server.
    window.show_item(heat)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    assert "Heat" in labels(page) and "Only on this device" in labels(page)
    assert by_label(page, "Download") is None
    toggles = [w for w in walk(page) if isinstance(w, Gtk.ToggleButton)]
    played, favourite = toggles[:2]
    assert played.get_sensitive() and favourite.get_sensitive()
    played.set_active(True)
    favourite.set_active(True)
    state = videos.by_id[heat["Id"]]["UserData"]
    assert state["Played"] and state["IsFavorite"]
    assert not [r for r in demo.user_data_calls if heat["Id"] in r]
    window.nav.pop()
    # A series: its seasons, then a season's episodes.
    series = next(s for s in videos.series_items.values() if s["Name"] == "Harbour Tales")
    window.show_item(series)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    text = labels(page)
    assert "Seasons" in text and "Season 1" in text and "Season 2" in text
    assert "Smart Downloads" not in " ".join(text)
    window.destroy()


def test_without_the_server_the_app_shows_the_videos_on_the_phone(app, demo, monkeypatch, tree):
    use_folder(tree)
    # Videos found by an earlier run are there at once.
    from ephyra.videos.library import LocalVideos
    done = []
    LocalVideos().scan([str(tree)], done=done.append)
    run_until(lambda: done)
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == OFFLINE)
    main = window.main
    run_until(lambda: main.stack.get_visible_child_name() == "home")
    assert main.banner.get_title() == "Offline · Showing videos on this device"
    home = main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    assert "On This Device" in labels(home) and "Continue Watching" not in labels(home)
    window.destroy()


def test_preferences_list_the_video_folders_and_what_was_found(app, demo, monkeypatch, tree):
    from ephyra.preferences import PreferencesDialog
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.offline.videos.has_videos())
    dialog = PreferencesDialog(window)
    dialog.present(window)
    text = labels(dialog)
    assert "Video Folders" in text and "Videos" in " ".join(text)
    assert any("movie" in t and "show" in t and "·" in t for t in text)
    group = next(w for w in walk(dialog) if w.__class__.__name__ == "VideoFolderGroup")
    # Adding a folder saves it with the account and scans it.
    extra = tree.parent / "Card Videos"
    extra.mkdir()
    group.add_paths([str(extra)])
    assert window.connection.account.video_folders == [str(tree), str(extra)]
    dialog.close()
    window.destroy()


def test_playing_a_local_film_asks_nothing_of_the_server_and_keeps_the_position(
        app, demo, monkeypatch, tree):
    import shutil

    from conftest import owning_main_context
    from test_offline_ui import CLIP
    heat_folder = tree / "Movies" / "Heat (1995)"
    shutil.copyfile(CLIP, heat_folder / "Heat (1995).mkv")
    (heat_folder / "movie.nfo").unlink()      # no runtime: the player measures it
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.offline.videos.has_videos())
    heat = next(m for m in window.offline.videos.movies.values() if m["Name"] == "Heat")
    before = len(demo.requests)
    with owning_main_context():
        window.play(heat, 0)
        player = window.nav.get_visible_page()
        run_until(lambda: player.started, 20)
        assert player.is_local and player.local_only
        assert player.stream.uri.startswith("file://") and "Heat" in player.stream.uri
        run_until(lambda: player.media.position_now() >= 3_000_000, 20)
        window.nav.pop()
        run_until(lambda: player.stopped)
    state = window.offline.videos.by_id[heat["Id"]]["UserData"]
    assert state["PlaybackPositionTicks"] >= 3 * 10_000_000
    assert not [r for r in demo.requests[before:] if heat["Id"] in str(r)]
    assert not len(window.offline.downloads.outbox)
    window.destroy()


def test_a_server_episode_with_a_file_on_the_phone_plays_it_and_tells_the_server(
        app, demo, monkeypatch, tree):
    import shutil

    from conftest import owning_main_context
    from test_offline_ui import CLIP
    pilot = tree / "Shows" / "Harbour Tales (2022)" / "Season 01" / "Harbour Tales S01E01 Pilot.mkv"
    shutil.copyfile(CLIP, pilot)
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    videos = window.offline.videos
    run_until(lambda: len(videos.matches) == 3, 10)
    # Matched by the TMDb id of tvshow.nfo: not on the phone's own row.
    home = window.main.content_pages["home"]
    run_until(lambda: "On This Device" in labels(home), 10)
    assert "Harbour Tales" not in [i["Name"] for i in window.offline.video_catalog.row()]
    episode = next(i for i in demo.items.values() if i["Id"].startswith("7cdc6aaa"))
    with owning_main_context():
        window.play(dict(episode), 0)
        player = window.nav.get_visible_page()
        run_until(lambda: player.started, 20)
        assert player.is_local and not player.local_only
        assert player.stream.uri.startswith("file://") and "S01E01" in player.stream.uri
        run_until(lambda: player.media.position_now() >= 2_000_000, 20)
        window.nav.pop()
        run_until(lambda: player.stopped)
    run_until(lambda: any(path.endswith("Stopped") and (body or {}).get("ItemId") == episode["Id"]
                          for path, body in demo.reports), 10)
    assert not demo.playback_requests
    window.destroy()


def cards(page):
    """(title, card) of the cards on screen."""
    from ephyra.widgets import Card
    return [(w.title.get_label(), w) for w in walk(page)
            if isinstance(w, Card) and w.get_mapped()]


def search(window, term):
    window.show_search()
    page = window.nav.get_visible_page()
    page.stack.set_visible_child_name("start")
    page.entry.set_text(term)
    page._on_changed()
    run_until(lambda: page.stack.get_visible_child_name() in ("results", "empty"), 10)
    run_until(lambda: cards(page), 5)
    return page


def found(page):
    """{heading: its items}"""
    return {group.title: group.items for group in page.groups}


def test_search_shows_the_videos_only_on_the_phone_after_the_servers(app, demo, monkeypatch, tree):
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.offline.videos_matched, 10)
    page = search(window, "al")
    names = {title: [i["Name"] for i in items] for title, items in found(page).items()}
    # The server's Harbour Tales once, the phone's Alien last, with its mark.
    assert names["Movies"][-1] == "Alien" and "Salt and Iron" in names["Movies"]
    assert names["Shows"] == ["Harbour Tales"]
    shown = dict(cards(page))
    assert shown["Alien"].phone.get_visible()
    assert shown["Alien"].phone.get_tooltip_text() == "Only on this device"
    assert not shown["Salt and Iron"].phone.get_visible()
    # Before the server said which videos it has, the folder's copy of
    # Harbour Tales would come again: the folders are left out until then.
    window.offline.videos_matched = False
    page = search(window, "al")
    items = [i for group in found(page).values() for i in group]
    assert items and not any(i.get("LocalOnly") for i in items)
    window.destroy()


def test_search_without_an_answer_from_the_server_shows_all_on_the_phone(
        app, demo, monkeypatch, tree):
    from phosh_toolkit.http import NETWORK, HttpError
    from test_offline_ui import MOVIE
    use_folder(tree)
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.offline.videos_matched, 10)
    downloaded = window.offline.index.item(MOVIE)["Name"]

    def fails(**_):
        raise HttpError(NETWORK, "No route to the server")
    monkeypatch.setattr(conn.jellyfin, "items", fails)
    page = search(window, downloaded)
    assert downloaded in dict(cards(page))
    page = search(window, "alien")
    assert [t for t, _ in cards(page)] == ["Alien"]
    window.destroy()


def test_offline_search_turns_on_when_a_scan_finds_videos(app, demo, monkeypatch, tree):
    from ephyra.videos import folders
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == OFFLINE and window.main is not None)
    main = window.main
    assert not main.search.get_sensitive()
    assert main.search.get_tooltip_text() == "Not available offline"
    conn.account.video_folders = [str(tree)]
    conn.account.video_default_on = False
    folders.rescan(window.offline.videos, conn.account)
    run_until(lambda: main.search.get_sensitive(), 10)
    assert main.search.get_tooltip_text() == "Search"
    window.destroy()


def test_offline_search_is_off_when_the_page_opens_offline(app, demo, monkeypatch):
    """GTK sets a button with an action name to the action's state when it
    gets into the window, here after the page knows it is offline (#164)."""
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == OFFLINE and window.main is not None)
    # The new page asks for the libraries, which looks for the server again
    # (connecting, Search on): hold that back, it stays offline.
    monkeypatch.setattr(conn, "resolve", lambda done=None: None)
    window.show_library()
    search = window.main.search
    run_until(search.get_mapped)
    assert conn.state == OFFLINE
    assert not search.get_sensitive()
    assert search.get_tooltip_text() == "Not available offline"
    # Ctrl+F follows the button.
    page = window.nav.get_visible_page()
    app.activate_action("search", None)
    assert window.nav.get_visible_page() is page
    # Back online both are on again.
    conn._set_state(REMOTE)
    assert search.get_sensitive() and search.get_tooltip_text() == "Search"
    assert app.get_action_enabled("search")
    window.destroy()


def test_offline_search_finds_the_downloads_and_the_videos(app, demo, monkeypatch, tree):
    from test_offline_ui import MOVIE
    use_folder(tree)
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: conn.state == OFFLINE)
    run_until(lambda: window.offline.videos.has_videos())
    main = window.main
    run_until(lambda: main.search.get_sensitive())
    assert main.search.get_tooltip_text() == "Search"
    downloaded = window.offline.index.item(MOVIE)["Name"]
    before = len(demo.requests)
    page = search(window, downloaded)
    assert page.entry.get_placeholder_text() == "Search This Device"
    shown = dict(cards(page))
    assert downloaded in shown and not shown[downloaded].phone.get_visible()
    # Offline nothing is matched: the downloaded series and the folder's
    # copy, told apart by the mark.
    page = search(window, "harbour")
    shown = cards(page)
    assert [t for t, _ in shown] == ["Harbour Tales", "Harbour Tales"]
    assert sorted(c.phone.get_visible() for _, c in shown) == [False, True]
    page.entry.set_text("nothing like it")
    page._on_changed()
    assert page.stack.get_visible_child_name() == "empty"
    assert len(demo.requests) == before
    window.destroy()
