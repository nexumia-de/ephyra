"""Home through the real widgets (issue #115): the order of its sections,
two lines of cards each, and what Show All opens. Needs a display."""
import pytest

from conftest import run_until
from test_offline_ui import labels, walk, window_for  # skips without a display

from gi.repository import GLib, Gtk  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

FIRST = ["Continue Watching", "Next Up", "Downloaded"]


def ids(demo, kind):
    return [i["Id"] for i in demo.library["items"] if i["Type"] == kind]


@pytest.fixture
def full(demo):
    """The demo library with 14 started and 14 next episodes and 20 new
    movies, more than Home shows."""
    episodes = ids(demo, "Episode")
    demo.library["resume"] = (episodes * 14)[:14]
    demo.library["next_up"] = (episodes * 14)[:14]
    movie = next(i for i in demo.library["items"] if i["Type"] == "Movie")
    for n in range(20):
        added = dict(movie, Id=f"new{n:02}", Name=f"New {n:02}",
                     DateCreated=f"2026-12-{n + 1:02}T00:00:00Z")
        demo.library["items"].append(added)
        demo.items[added["Id"]] = added
    return demo


def home_of(app, demo, monkeypatch, width=360, seed=True):
    window, conn = window_for(app, demo, monkeypatch, seed=seed)
    window.set_default_size(width, 720)
    run_until(lambda: conn.state == REMOTE and window.main is not None)
    run_until(lambda: "home" in window.main.content_pages)
    home = window.main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    return window, home


def flows(home):
    """{section title: its FlowBox}, in the order on the page."""
    found, title = {}, None
    for widget in walk(home):
        if isinstance(widget, Gtk.Label) and widget.has_css_class("title-4"):
            title = widget.get_label()
        elif isinstance(widget, Gtk.FlowBox):
            found[title] = widget
    return found


def cards(flow):
    return [w for w in walk(flow) if isinstance(w, Gtk.FlowBoxChild)]


def lines(flow):
    """How many cards are on each line, from their places on screen."""
    tops = {}
    for card in cards(flow):
        top = round(card.compute_bounds(flow)[1].get_y())
        tops[top] = tops.get(top, 0) + 1
    return [tops[y] for y in sorted(tops)]


def show_all(home, title):
    """The Show All button of a section, None when it has none."""
    section = flows(home)[title].get_parent()
    return next((w for w in walk(section) if isinstance(w, Gtk.Button)
                 and w.get_label() == "Show All" and w.get_visible()), None)


def names(view):
    return [view.store.get_item(i).data["Name"]
            for i in range(view.store.get_n_items())]


def test_what_to_go_on_with_comes_before_the_downloads(app, demo, monkeypatch):
    _window, home = home_of(app, demo, monkeypatch)
    titles = list(flows(home))
    assert titles[:3] == FIRST
    assert titles[3].startswith("Latest ")


def test_the_phone_shows_two_lines_and_three_to_continue(app, full, monkeypatch):
    window, home = home_of(app, full, monkeypatch)
    found = flows(home)
    run_until(lambda: found["Latest Movies"].get_width() > 0)
    assert window.get_width() <= 360
    assert lines(found["Continue Watching"]) == [2, 2, 2]
    assert lines(found["Next Up"]) == [2, 2]
    assert lines(found["Latest Movies"]) == [2, 2]


@pytest.mark.parametrize("width", [1000, 1700])
def test_a_wide_window_shows_two_full_lines(app, full, monkeypatch, width):
    _window, home = home_of(app, full, monkeypatch, width)
    found = flows(home)
    for title in ("Continue Watching", "Next Up", "Latest Movies"):
        flow = found[title]
        run_until(lambda: len(cards(flow)) > 4 and len(lines(flow)) == 2)
        first, second = lines(flow)
        assert first == second > 2, title
        assert show_all(home, title) is not None


def test_show_all_only_where_more_is_left_out(app, demo, monkeypatch):
    # One started film and one next episode in the demo library.
    _window, home = home_of(app, demo, monkeypatch)
    assert show_all(home, "Continue Watching") is None
    assert show_all(home, "Next Up") is None
    assert show_all(home, "Latest Movies") is not None


def test_show_all_of_the_newest_opens_the_library_by_date_added(app, full, monkeypatch):
    window, home = home_of(app, full, monkeypatch)
    main, account = window.main, window.connection.account
    movies_id = main.views[0]["Id"]
    kept = {"sort": "SortName", "order": "Descending", "filters": ["IsUnplayed"]}
    account.library_options[movies_id] = dict(kept)
    show_all(home, "Latest Movies").emit("clicked")
    movies = main.content_pages[movies_id]
    assert main.stack.get_visible_child() is movies
    run_until(lambda: movies.store.get_n_items() == 28)
    assert names(movies)[:2] == ["New 19", "New 18"]
    assert main.sort_actions.get_action_state("sort").get_string() == "DateCreated"
    assert not main.sort_button.has_css_class("accent")
    # For this visit only: the library's own order is still there.
    assert account.library_options[movies_id] == kept
    main.show(movies_id)
    run_until(lambda: names(movies)[:1] and names(movies)[0] != "New 19")
    assert main.sort_actions.get_action_state("sort").get_string() == "SortName"
    assert main.sort_button.has_css_class("accent")
    # A choice made during such a visit is kept as the menu shows it.
    main.show(movies_id, latest=True)
    main.sort_actions.activate_action("order", GLib.Variant("s", "Ascending"))
    assert account.library_options[movies_id] == {
        "sort": "DateCreated", "order": "Ascending", "filters": [],
        "genre": ""}


def test_show_all_of_the_downloads_opens_their_page(app, demo, monkeypatch):
    window, home = home_of(app, demo, monkeypatch)
    catalog = window.offline.catalog
    items = catalog.row()
    monkeypatch.setattr(catalog, "row", lambda limit=24: (items * 9)[:9])
    home.load()
    run_until(lambda: "Downloaded" in flows(home)
              and len(cards(flows(home)["Downloaded"])) == 4)
    show_all(home, "Downloaded").emit("clicked")
    assert window.main.stack.get_visible_child_name() == "downloads"
    assert window.main.content.get_title() == "Downloads"


@pytest.mark.parametrize("title, key", [("Continue Watching", "resume"),
                                        ("Next Up", "next_up")])
def test_show_all_to_go_on_with_is_a_page_that_follows(app, full, monkeypatch,
                                                       title, key):
    window, home = home_of(app, full, monkeypatch)
    show_all(home, title).emit("clicked")
    page = window.nav.get_visible_page()
    assert page.get_title() == title
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    assert page.store.get_n_items() == 14
    # One watched to the end: gone after playback, here too.
    full.library[key] = full.library[key][1:]
    window.marks_changed()
    run_until(lambda: page.store.get_n_items() == 13)
    # Without an answer the cards stay.
    monkeypatch.setattr(window.connection.jellyfin, key, broken)
    page.refresh()
    settled = []
    GLib.timeout_add(300, lambda: settled.append(1))
    run_until(lambda: settled)
    assert page.store.get_n_items() == 13
    assert page.stack.get_visible_child_name() == "content"
    window.nav.pop()
    assert window.nav.get_visible_page() is window.main


def broken(*_args, **_kwargs):
    from phosh_toolkit.http import NETWORK, HttpError
    raise HttpError(NETWORK, "No answer")


def test_show_all_says_why_it_has_no_cards(app, full, monkeypatch):
    window, home = home_of(app, full, monkeypatch)
    monkeypatch.setattr(window.connection.jellyfin, "resume", broken)
    show_all(home, "Continue Watching").emit("clicked")
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "error")
    assert "Can\u2019t Load Continue Watching" in labels(page)


def test_show_all_of_the_videos_on_this_phone(app, demo, monkeypatch, tmp_path):
    from ephyra import settings
    for n in range(30):
        (tmp_path / f"Film {n:02} (2001).mkv").write_bytes(b"x" * 100)
    store = settings.Store()
    account = store.load()
    account.video_folders = [str(tmp_path)]
    account.video_default_on = False
    store.save(account)
    window, home = home_of(app, demo, monkeypatch, seed=False)
    run_until(lambda: "On This Device" in flows(home), 10)
    assert list(flows(home))[:3] == ["Continue Watching", "Next Up", "On This Device"]
    run_until(lambda: len(cards(flows(home)["On This Device"])) == 4)
    show_all(home, "On This Device").emit("clicked")
    page = window.nav.get_visible_page()
    # All of them, more than the 24 Home asks for.
    assert page.store.get_n_items() == 30
