"""Finding something to watch (issue #118) through the real widgets: the
genre in a library's Sort and Filter menu, the genre buttons of a detail
page and the Favorites page. Needs a display."""
import pytest

from conftest import run_until
from test_home_ui import cards, flows, names, show_all
from test_local_videos import tree  # noqa: F401
from test_local_videos_ui import use_folder
from test_offline_ui import (EPISODE, MOVIE, labels, walk,  # skips without a display
                             window_for)

from gi.repository import Gio, GLib, Gtk  # noqa: E402
from phosh_toolkit.http import NETWORK, HttpError  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import settings  # noqa: E402
from ephyra.connection import OFFLINE  # noqa: E402
from ephyra.offline import search  # noqa: E402
from ephyra.offline.demo_seed import SERIES  # noqa: E402
from ephyra.offline.index import Index  # noqa: E402

COMEDIES = ["Glass Garden", "Moth Season"]


@pytest.fixture
def mixed(demo):
    """The demo library with two comedies and genres on a show."""
    for item in demo.library["items"]:
        if item["Name"] in COMEDIES:
            item["Genres"] = ["Comedy", "Drama"]
        elif item["Name"] == "Harbour Tales":
            item["Genres"] = ["Sci-Fi & Fantasy", "Crime"]
    return demo


def opened(app, demo, monkeypatch, seed=False):
    window, conn = window_for(app, demo, monkeypatch, seed=seed)
    run_until(lambda: conn.state == REMOTE and window.main.views
              and "home" in window.main.content_pages)
    return window, window.main


def menu_genres(section):
    """The labels of the Genre submenu, [] without one."""
    if not section.get_n_items():
        return []
    submenu = section.get_item_link(0, Gio.MENU_LINK_SUBMENU)
    found = []
    for i in range(submenu.get_n_items()):
        part = submenu.get_item_link(i, Gio.MENU_LINK_SECTION)
        found += [part.get_item_attribute_value(n, "label").get_string()
                  for n in range(part.get_n_items())]
    return found


def detail(window, item):
    window.show_item(item)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    return page


def button(widget, label):
    return next((w for w in walk(widget) if isinstance(w, Gtk.Button)
                 and w.get_label() == label), None)


def star(page):
    return next(w for w in walk(page) if isinstance(w, Gtk.ToggleButton)
                and "Favorites" in (w.get_tooltip_text() or ""))


def favorites(main):
    main.show("favorites")
    view = main.content_pages["favorites"]
    run_until(lambda: view.get_visible_child_name() != "loading")
    return view


def test_a_library_is_filtered_by_genre_and_keeps_it(app, mixed, monkeypatch):
    window, main = opened(app, mixed, monkeypatch)
    movies_id, shows_id = main.views[0]["Id"], main.views[1]["Id"]
    main.show(movies_id)
    movies = main.content_pages[movies_id]
    run_until(lambda: menu_genres(main.genres) and movies.store.get_n_items() == 8)
    assert menu_genres(main.genres) == ["All Genres", "Comedy", "Drama"]
    assert main.content_title.get_subtitle() == ""

    main.sort_actions.activate_action("genre", GLib.Variant("s", "Comedy"))
    run_until(lambda: names(movies) == COMEDIES)
    assert main.content_title.get_title() == "Movies"
    assert main.content_title.get_subtitle() == "Comedy"
    assert main.sort_button.has_css_class("accent")
    assert settings.Store().load().library_options[movies_id]["genre"] == "Comedy"

    # Another library has its own genres and no filter.
    main.show(shows_id)
    run_until(lambda: menu_genres(main.genres)
              == ["All Genres", "Crime", "Sci-Fi & Fantasy"])
    assert main.content_title.get_subtitle() == ""
    assert not main.sort_button.has_css_class("accent")
    main.show("home")
    assert main.content_title.get_title() == "Home"

    # Kept, also when nothing has the genre any more; Show All Items
    # leads out of it.
    main.show(movies_id)
    assert main.content_title.get_subtitle() == "Comedy"
    saved = window.connection.account.library_options
    saved[movies_id] = dict(saved[movies_id], genre="Western")
    main.show(movies_id)
    run_until(lambda: movies.get_visible_child_name() == "empty")
    assert menu_genres(main.genres) == ["All Genres", "Comedy", "Drama", "Western"]
    button(movies, "Show All Items").activate()
    run_until(lambda: movies.store.get_n_items() == 8)
    assert main.content_title.get_subtitle() == ""
    assert main.sort_actions.get_action_state("genre").get_string() == ""
    window.destroy()


def test_a_genre_without_an_answer_is_asked_for_again(app, mixed, monkeypatch):
    window, main = opened(app, mixed, monkeypatch)
    jellyfin, asked = window.connection.jellyfin, []

    def broken(*_args):
        asked.append(1)
        raise HttpError(NETWORK, "No answer")
    monkeypatch.setattr(jellyfin, "genres", broken)
    movies_id = main.views[0]["Id"]
    main.show(movies_id)
    run_until(lambda: asked)
    monkeypatch.undo()
    main.show(movies_id)
    run_until(lambda: menu_genres(main.genres))
    window.destroy()


def test_a_genre_on_a_detail_page_opens_it_without_touching_the_filter(
        app, mixed, monkeypatch):
    window, main = opened(app, mixed, monkeypatch)
    movies_id = main.views[0]["Id"]
    kept = {"sort": "SortName", "order": "Descending", "filters": ["IsUnplayed"],
            "genre": "Drama"}
    window.connection.account.library_options[movies_id] = dict(kept)
    movie = next(i for i in mixed.library["items"] if i["Name"] == "Moth Season")
    page = detail(window, movie)
    comedy = button(page, "Comedy")
    run_until(lambda: comedy.get_height() > 0)
    assert comedy.compute_bounds(page)[1].get_height() >= 44 and window.get_width() <= 360
    comedy.emit("clicked")
    genre = window.nav.get_visible_page()
    assert genre.get_title() == "Comedy"
    assert "Movies" in labels(genre)
    run_until(lambda: names(genre.library) == COMEDIES)
    assert window.connection.account.library_options[movies_id] == kept
    # From there on to another film and its other genre.
    button(detail(window, genre.library.store.get_item(0).data), "Drama").emit("clicked")
    drama = window.nav.get_visible_page()
    run_until(lambda: drama.library.store.get_n_items() == 8)
    window.nav.pop_to_page(page)

    # An episode's genre finds shows.
    window.show_genre("tvshows", "Sci-Fi & Fantasy")
    genre = window.nav.get_visible_page()
    run_until(lambda: names(genre.library) == ["Harbour Tales"])
    window.destroy()


def test_genre_buttons_wrap_like_words(app, mixed, monkeypatch):
    window, _main = opened(app, mixed, monkeypatch)
    movie = next(i for i in mixed.library["items"] if i["Name"] == "Moth Season")
    movie["Genres"] = ["Drama", "Comedy", "War", "Science Fiction", "Romance",
                       "A Genre With a Name Much Longer Than the Phone Is Wide"]
    page = detail(window, movie)
    found = [button(page, name) for name in movie["Genres"]]
    run_until(lambda: found[-1].get_width() > 0)
    places = [b.compute_bounds(page)[1] for b in found]
    lines = [round(p.get_y()) for p in places]
    assert lines[0] == lines[1] == lines[2] < lines[3] < lines[5]
    assert all(p.get_x() + p.get_width() <= 360 for p in places)
    window.destroy()


def test_favorites_are_found_again_and_go_with_their_star(app, demo, monkeypatch):
    window, main = opened(app, demo, monkeypatch)
    view = favorites(main)
    assert view.get_visible_child_name() == "empty"
    assert "star" in view.empty.get_description()
    assert main.content.get_title() == "Favorites"
    assert not main.sort_button.get_visible()

    # A star on a movie's page: on the page when going back.
    page = detail(window, demo.items[MOVIE])
    star(page).set_active(True)
    run_until(lambda: view.get_visible_child_name() == "content")
    window.nav.pop()
    for item in demo.library["items"]:
        if item["Type"] in ("Series", "Episode"):
            item["UserData"]["IsFavorite"] = True
    main.show("favorites")
    run_until(lambda: len(flows(view)) == 3)
    assert list(flows(view)) == ["Movies", "Shows", "Episodes"]
    assert show_all(view, "Movies") is None
    assert len(cards(flows(view)["Episodes"])) == 4

    # Show All has every one, and follows the star too.
    show_all(view, "Episodes").emit("clicked")
    shelf = window.nav.get_visible_page()
    assert shelf.get_title() == "Favorite Episodes"
    run_until(lambda: shelf.store.get_n_items() == 18)
    page = detail(window, shelf.store.get_item(0).data)
    star(page).set_active(False)
    run_until(lambda: shelf.store.get_n_items() == 17)
    window.nav.pop_to_page(main)

    page = detail(window, demo.items[MOVIE])
    star(page).set_active(False)
    run_until(lambda: "Movies" not in flows(view))
    window.destroy()


def test_favorites_say_why_they_cannot_be_loaded(app, demo, monkeypatch):
    window, main = opened(app, demo, monkeypatch)

    def broken(*_args, **_kwargs):
        raise HttpError(NETWORK, "No answer")
    monkeypatch.setattr(window.connection.jellyfin, "favorites", broken)
    view = favorites(main)
    assert view.get_visible_child_name() == "error"
    assert "Can\u2019t Load Favorites" in labels(view)
    monkeypatch.undo()
    page = view.get_child_by_name("error")
    next(w for w in walk(page) if isinstance(w, Gtk.Button)).emit("clicked")
    run_until(lambda: view.get_visible_child_name() == "empty")
    window.destroy()


def test_a_star_on_a_video_only_on_the_phone_counts(app, demo, monkeypatch, tree):  # noqa: F811
    use_folder(tree)
    window, main = opened(app, demo, monkeypatch)
    videos = window.offline.videos
    run_until(lambda: any(m["Name"] == "Heat" for m in videos.movies.values()), 10)
    heat = next(m for m in videos.movies.values() if m["Name"] == "Heat")
    view = favorites(main)
    page = detail(window, heat)
    star(page).set_active(True)
    run_until(lambda: "Heat" in labels(view))
    window.destroy()


def test_a_star_on_a_show_only_on_the_phone_counts(app, demo, monkeypatch, tree):  # noqa: F811
    use_folder(tree)
    window, main = opened(app, demo, monkeypatch)
    videos = window.offline.videos

    def loose():
        return next((s for s in videos.series_items.values() if s["Name"] == "Loose Show"), None)
    run_until(loose, 10)
    view = favorites(main)
    star(detail(window, loose())).set_active(True)
    run_until(lambda: "Loose Show" in labels(view))
    window.nav.pop()
    # Still on when the page is opened again, and off again with a tap.
    again = star(detail(window, loose()))
    assert again.get_active()
    again.set_active(False)
    run_until(lambda: "Loose Show" not in labels(view))
    window.destroy()


def test_without_the_server_favorites_are_those_on_the_phone(app, demo, monkeypatch):
    next(i for i in demo.library["items"]
         if i["Id"] == EPISODE)["UserData"]["IsFavorite"] = True
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: conn.state == OFFLINE and window.main.offline_mode)
    view = favorites(window.main)
    assert view.get_visible_child_name() == "content"
    assert list(flows(view)) == ["Episodes"]
    # No genre buttons there: nothing could be shown.
    movie = next(i for i in window.offline.catalog.movies() if i.get("Genres"))
    page = detail(window, movie)
    assert button(page, movie["Genres"][0]) is None
    assert ", ".join(movie["Genres"]) in labels(page)
    window.destroy()


def test_the_star_of_a_downloaded_show_is_known_without_the_server(app, demo, monkeypatch):
    """The show's own item is only a snapshot from the download."""
    window, main = opened(app, demo, monkeypatch, seed=True)
    offline = window.offline

    def starred():
        return [i["Name"] for i in search.favorites(offline, downloads=True)]
    assert starred() == []
    # Home names the show too; its answer from before the star must not
    # arrive after it.
    home = main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    show = demo.items[SERIES]
    page = detail(window, show)
    star(page).set_active(True)
    run_until(lambda: starred() == ["Harbour Tales"])
    assert Index(offline.index.root).parents[SERIES]["UserData"]["IsFavorite"]
    window.nav.pop()

    # Taken away in another app: heard of when its page loads again.
    show["UserData"]["IsFavorite"] = False
    detail(window, show)
    run_until(lambda: starred() == [])
    window.destroy()
