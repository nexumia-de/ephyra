"""Pages stay right while the app is open (issue #123), through the real
widgets: played marks, new media, the connection back, the Refresh
command. Needs a display."""
import threading

import pytest

from conftest import DEMO, run_until
from test_home_ui import broken, flows, names
from test_offline_ui import MOVIE, by_label, labels, walk, window_for  # skips without a display

from gi.repository import Gio, GLib, Gtk  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import favorites, refresh, widgets  # noqa: E402
from ephyra.connection import OFFLINE  # noqa: E402
from ephyra.demo import DemoServer  # noqa: E402
from ephyra.offline import outbox  # noqa: E402
from ephyra.offline.demo_seed import SERIES  # noqa: E402

LATER = refresh.STALE + 1


def opened(app, demo, monkeypatch, seed=False):
    """The window with Home and the film library loaded, Home on screen."""
    window, conn = window_for(app, demo, monkeypatch, seed=seed)
    run_until(lambda: conn.state == REMOTE and window.main.views
              and "home" in window.main.content_pages)
    main = window.main
    home = main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    movies = library(main, 0)
    run_until(lambda: movies.store.get_n_items() == 8)
    main.show("home")
    return window, home, movies


def library(main, number):
    main.show(main.views[number]["Id"])
    return main.content_pages[main.views[number]["Id"]]


def add_film(demo, name, **values):
    film = next(i for i in demo.library["items"] if i["Type"] == "Movie")
    film = dict(film, Id=name.lower().replace(" ", ""), Name=name, **values)
    demo.library["items"].append(film)
    demo.items[film["Id"]] = film


def wait(milliseconds=300):
    over = []
    GLib.timeout_add(milliseconds, lambda: over.append(1))
    run_until(lambda: over)


def time_passes(monkeypatch, seconds=LATER):
    now = refresh.clock()
    monkeypatch.setattr(refresh, "clock", lambda: now + seconds)


def lose_server(conn):
    """Kept-alive connections would still reach a stopped demo server."""
    conn.account.remote_url = conn.base_url = conn.jellyfin.base_url = "http://127.0.0.1:9"
    conn.resolve()
    run_until(lambda: conn.state == OFFLINE)


def card(view, name):
    return next((w for w in walk(view) if isinstance(w, widgets.Card)
                 and w.title.get_label() == name), None)


def asked(demo, path):
    return sum(1 for _method, seen, _headers in demo.requests if seen == path)


def test_a_film_marked_as_played_shows_it_on_every_page(app, demo, monkeypatch):
    window, home, movies = opened(app, demo, monkeypatch)
    film = demo.items[MOVIE]
    started = dict(film, UserData=dict(film["UserData"], Played=False,
                                       PlayedPercentage=40,
                                       PlaybackPositionTicks=film["RunTimeTicks"] * 4 // 10))
    demo.items[MOVIE] = started
    items = demo.library["items"]
    items[items.index(film)] = started
    demo.library["resume"] = [MOVIE]
    window.main.show(movies.view["Id"])
    window.marks_changed()
    run_until(lambda: card(movies, film["Name"]).art.progress is not None
              and card(movies, film["Name"]).art.progress.get_visible())
    run_until(lambda: "Continue Watching" in flows(home))

    window.show_item(started)
    page = window.nav.get_visible_page()
    run_until(lambda: any(t.startswith("Resume ") for t in labels(page)))
    demo.library["resume"] = []         # as the server does
    started["UserData"]["PlayedPercentage"] = 0
    next(w for w in walk(page) if isinstance(w, Gtk.ToggleButton)
         and w.get_tooltip_text() == "Mark as Played").set_active(True)
    run_until(lambda: by_label(page, "Play") is not None)
    assert not any(t.startswith("Resume ") for t in labels(page))
    window.nav.pop()
    run_until(lambda: card(movies, film["Name"]).check.get_visible())
    assert not card(movies, film["Name"]).art.progress.get_visible()
    run_until(lambda: "Continue Watching" not in flows(home))
    window.destroy()


def test_a_library_behind_another_page_loads_when_it_is_opened(app, demo, monkeypatch):
    window, _home, _movies = opened(app, demo, monkeypatch)
    main = window.main
    shows = library(main, 1)
    run_until(lambda: shows.store.get_n_items())
    main.show("home")
    demo.items[SERIES]["UserData"]["UnplayedItemCount"] = 3
    window.marks_changed()
    wait()
    main.show(shows.view["Id"])
    run_until(lambda: any(w.badge.get_label() == "3" and w.badge.get_visible()
                          for w in walk(shows) if isinstance(w, widgets.Card)))
    window.destroy()


def test_new_media_comes_after_a_while_and_the_place_is_kept(app, demo, monkeypatch):
    for n in range(100):
        add_film(demo, f"Film {n:03}")
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == REMOTE and window.main.views
              and "home" in window.main.content_pages)
    main = window.main
    movies = library(main, 0)
    run_until(lambda: movies.store.get_n_items() == 60)
    movies.load_more()
    run_until(lambda: movies.store.get_n_items() == 108)
    place = movies.scrolled.get_vadjustment()
    run_until(lambda: place.get_upper() > 5000)
    place.set_value(4000)
    wait(100)
    kept = place.get_value()
    assert kept == pytest.approx(4000, abs=1)
    first = movies.store.get_item(50)

    add_film(demo, "Zebra")
    main.show("home")
    main.show(movies.view["Id"])
    window.refresher.look()
    wait()
    assert "Zebra" not in names(movies)     # Asked for just now.

    time_passes(monkeypatch)
    window.refresher.look()                 # As when the window becomes active.
    run_until(lambda: "Zebra" in names(movies))
    assert movies.get_visible_child_name() == "content"
    wait(100)
    assert place.get_value() == pytest.approx(kept, abs=1)
    assert movies.store.get_item(50) is first
    window.destroy()


def test_home_shows_new_media_when_it_is_opened_and_keeps_its_place(app, demo, monkeypatch):
    window, home, _movies = opened(app, demo, monkeypatch)
    place = home.get_child_by_name("content").get_vadjustment()
    run_until(lambda: place.get_upper() - place.get_page_size() > 300)
    place.set_value(300)
    shows = flows(home)["Latest Shows"]
    demo.library["items"].insert(0, dict(demo.items[MOVIE], Id="new", Name="Brand New"))
    demo.items["new"] = demo.library["items"][0]
    window.main.show("downloads")
    time_passes(monkeypatch)
    window.main.show("home")
    assert home.get_visible_child_name() == "content"
    run_until(lambda: card(flows(home)["Latest Movies"], "Brand New"))
    wait(100)
    assert place.get_value() == pytest.approx(300, abs=1)
    assert flows(home)["Latest Shows"] is shows     # Nothing new there.
    window.destroy()


def test_the_tapped_card_going_away_does_not_scroll_home(app, demo, monkeypatch):
    """The card tapped last has the focus, and its section is new after a
    mark; GTK would focus the first card of the page and scroll there."""
    window, home, _movies = opened(app, demo, monkeypatch)
    place = home.get_child_by_name("content").get_vadjustment()
    run_until(lambda: place.get_upper() - place.get_page_size() > 900)
    wait(100)
    place.set_value(900)
    shows = flows(home)["Latest Shows"]
    tapped = card(shows, demo.items[SERIES]["Name"]).get_parent()
    tapped.grab_focus()
    wait(500)                               # GTK scrolls to it, animated.
    assert window.get_focus() is tapped
    kept = place.get_value()
    demo.items[SERIES]["UserData"]["UnplayedItemCount"] = 1
    window.marks_changed()
    run_until(lambda: flows(home)["Latest Shows"] is not shows)
    wait(500)
    assert place.get_value() == pytest.approx(kept, abs=1)
    window.destroy()


def test_a_star_answered_after_going_back_changes_the_page_below(app, demo, monkeypatch):
    window, _home, _movies = opened(app, demo, monkeypatch)
    film = demo.items[MOVIE]
    film["UserData"]["IsFavorite"] = True
    answer, set_favorite = threading.Event(), window.connection.jellyfin.set_favorite

    def slow(*args):
        answer.wait(10)
        return set_favorite(*args)
    monkeypatch.setattr(window.connection.jellyfin, "set_favorite", slow)
    window.show_favorites(favorites.GROUPS[0])
    shelf = window.nav.get_visible_page()
    run_until(lambda: film["Name"] in names(shelf))
    window.show_item(film)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    next(w for w in walk(page) if isinstance(w, Gtk.ToggleButton)
         and w.get_tooltip_text() == "Remove from Favorites").set_active(False)
    window.nav.pop()
    assert window.nav.get_visible_page() is shelf
    answer.set()
    run_until(lambda: film["Name"] not in names(shelf))
    window.destroy()


def test_error_pages_load_when_the_connection_is_back(app, demo, monkeypatch):
    window, home, movies = opened(app, demo, monkeypatch)
    main, conn = window.main, window.connection
    lose_server(conn)
    shows = library(main, 1)
    run_until(lambda: shows.get_visible_child_name() == "error")
    music = library(main, 2)
    run_until(lambda: music.get_visible_child_name() == "error")
    # What was there stays without the server.
    home.refresh()
    movies.refresh()
    run_until(lambda: home.wanting and conn.state == OFFLINE)
    assert home.get_visible_child_name() == "content"
    assert movies.store.get_n_items() == 8

    back = DemoServer(DEMO).start()
    try:
        conn.account.remote_url = back.url
        conn.resolve()
        run_until(lambda: shows.get_visible_child_name() == "content"
                  and music.get_visible_child_name() == "content")
        run_until(lambda: not (home.wanting or movies.wanting))
    finally:
        window.destroy()
        back.stop()


def test_a_request_that_keeps_failing_is_not_sent_without_end(app, demo, monkeypatch):
    """The server answers the search for a route but not the request: each
    failure finds the route again, which must not load the page again."""
    window, _home, movies = opened(app, demo, monkeypatch)
    calls = []

    def failing(*_args, **_kwargs):
        calls.append(1)
        broken()
    monkeypatch.setattr(window.connection.jellyfin, "items", failing)
    movies.refresh()
    run_until(lambda: movies.wanting)
    wait(500)
    assert len(calls) == 2                  # And the router's own retry.
    window.destroy()


def test_what_was_watched_offline_shows_once_the_server_knows(app, demo, monkeypatch):
    window, _home, movies = opened(app, demo, monkeypatch, seed=True)
    main, conn = window.main, window.connection
    main.show(movies.view["Id"])
    film = movies.store.get_item(0).data
    assert not film["UserData"].get("Played")
    lose_server(conn)
    run_until(lambda: main.offline_mode)
    window.offline.downloads.outbox.record(film["Id"], outbox.PLAYED)
    back = DemoServer(DEMO).start()
    try:
        conn.account.remote_url = back.url
        conn.resolve()
        run_until(lambda: movies.store.get_item(0).data["UserData"]["Played"])
        assert back.items[film["Id"]]["UserData"]["Played"]
    finally:
        window.destroy()
        back.stop()


def test_the_refresh_command(app, demo, monkeypatch):
    window, home, movies = opened(app, demo, monkeypatch)
    main, toasts = window.main, []
    monkeypatch.setattr(window, "toast", toasts.append)
    main.show(movies.view["Id"])
    add_film(demo, "Zebra")
    demo.library["items"].append(
        {"Id": "beef", "Name": "Home Videos", "Type": "CollectionFolder",
         "CollectionType": "movies", "IsFolder": True, "UserData": {}})
    window.refresh()
    run_until(lambda: toasts)
    assert toasts == ["Refreshed"] and "Zebra" in names(movies)
    # The new library is in the sidebar; the page stays the same one.
    assert "Home Videos" in labels(main.sidebar_list)
    assert main.sidebar_list.get_selected_row().key == movies.view["Id"]
    assert main.stack.get_visible_child() is movies
    # Home, not on screen, loads when it is opened.
    before = asked(demo, "/UserItems/Resume")
    main.show("home")
    run_until(lambda: asked(demo, "/UserItems/Resume") == before + 1)

    # A detail page alone.
    window.show_item(demo.items[MOVIE])
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    demo.items[MOVIE]["Overview"] = "Told anew."
    views = asked(demo, "/UserViews")
    window.refresh()
    run_until(lambda: len(toasts) == 2)
    assert "Told anew." in labels(page) and asked(demo, "/UserViews") == views

    # Without the server it is looked for, and the reason said.
    lose_server(window.connection)
    window.refresh()
    run_until(lambda: len(toasts) == 3)
    assert toasts[2] != "Refreshed"
    back = DemoServer(DEMO).start()
    try:
        back.items[MOVIE]["Overview"] = "Back again."
        window.connection.account.remote_url = back.url
        window.refresh()
        run_until(lambda: "Back again." in labels(page))
    finally:
        window.destroy()
        back.stop()


def test_a_library_that_is_gone_leads_home(app, demo, monkeypatch):
    window, _home, movies = opened(app, demo, monkeypatch)
    main = window.main
    main.show(movies.view["Id"])
    items = demo.library["items"]
    items[:] = [i for i in items if i["Id"] != movies.view["Id"]]
    window.refresh()
    run_until(lambda: main.stack.get_visible_child_name() == "home")
    assert "Movies" not in labels(main.sidebar_list)
    window.destroy()


def test_search_results_follow_a_played_mark(app, demo, monkeypatch):
    window, _home, _movies = opened(app, demo, monkeypatch)
    film = demo.items[MOVIE]
    film["UserData"]["Played"] = False
    window.show_search()
    page = window.nav.get_visible_page()
    page.entry.set_text(film["Name"])
    run_until(lambda: card(page, film["Name"]))
    assert not card(page, film["Name"]).check.get_visible()
    film["UserData"]["Played"] = True
    window.marks_changed()
    run_until(lambda: card(page, film["Name"]).check.get_visible())
    assert page.stack.get_visible_child_name() == "results"
    window.destroy()


def test_all_hits_of_a_kind_load_again(app, demo, monkeypatch):
    from ephyra.search_group_page import SearchGroupPage
    for n in range(130):
        add_film(demo, f"Film {n:03}", UserData={})
    window, _conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main and "home" in window.main.content_pages)
    window.show_search()
    search = window.nav.get_visible_page()
    search.entry.set_text("Film")
    run_until(lambda: search.groups)
    page = SearchGroupPage(window, "Film", search.groups[0])
    window.nav.push(page)
    run_until(lambda: page.store.get_n_items() == 124)
    page.load_more()
    run_until(lambda: page.store.get_n_items() == 130)
    demo.items["film129"]["UserData"] = {"Played": True}
    add_film(demo, "Film 130")
    page.refresh()
    run_until(lambda: page.store.get_item(129).data["UserData"].get("Played"))
    assert page.store.get_n_items() == 130
    page.load_more()
    run_until(lambda: page.store.get_n_items() == 131)
    window.destroy()


def test_a_store_changes_only_where_the_items_do():
    store = Gio.ListStore.new(widgets.Item)
    widgets.update_store(store, [{"Id": i} for i in "abcde"])
    before = [store.get_item(i) for i in range(5)]
    seen = []
    store.connect("items-changed", lambda *a: seen.append(a[1:]))
    widgets.update_store(store, [{"Id": "a"}, {"Id": "x"}, {"Id": "b"},
                                 {"Id": "c", "new": True}, {"Id": "e"}])
    after = [store.get_item(i) for i in range(5)]
    assert [i.data["Id"] for i in after] == list("axbce")
    assert after[0] is before[0] and after[3] is before[2] and after[4] is before[4]
    assert after[3].data["new"]
    assert sorted(seen) == [(1, 0, 1), (3, 1, 0)]


def test_refresh_has_its_keys_and_its_place_in_the_menu():
    from ephyra.main_menu import main_menu_button

    def items(button):
        menu = button.get_menu_model()
        return [menu.get_item_attribute_value(i, "action").get_string()
                for i in range(menu.get_n_items())]
    assert items(main_menu_button())[0] == "app.refresh"
    assert "app.refresh" not in items(main_menu_button(preferences=False))
