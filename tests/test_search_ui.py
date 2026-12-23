"""Search results under a heading per kind (issue #116): two lines of
each, episodes with their whole picture, and Show All. Needs a display."""
import pytest

from conftest import run_until
from test_offline_ui import window_for  # skips without a display
from test_home_ui import broken, cards, flows, lines, names, show_all

from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import search_groups  # noqa: E402
from ephyra.widgets import Card  # noqa: E402


@pytest.fixture
def full(demo):
    """The demo library with a film, 130 episodes and an album more, all
    with "Tide" in their names."""
    def add(kind, count, **changes):
        first = next(i for i in demo.library["items"] if i["Type"] == kind)
        for n in range(count):
            added = dict(first, Id=f"{kind.lower()}{n:03}", Name=f"Tide {n:03}", **changes)
            demo.library["items"].append(added)
            demo.items[added["Id"]] = added
    add("Episode", 130)
    add("Movie", 1)
    add("MusicAlbum", 1)
    return demo


def results(app, demo, monkeypatch, term, width=360):
    window, conn = window_for(app, demo, monkeypatch)
    window.set_default_size(width, 720)
    run_until(lambda: conn.state == REMOTE and window.main is not None)
    window.show_search()
    page = window.nav.get_visible_page()
    page.entry.set_text(term)
    page._on_changed()
    run_until(lambda: page.stack.get_visible_child_name() == "results", 10)
    run_until(lambda: all(f.get_width() > 0 for f in flows(page).values()))
    return window, page


@pytest.mark.parametrize("width", [360, 1000])
def test_two_lines_of_each_kind_under_its_heading(app, full, monkeypatch, width):
    window, page = results(app, full, monkeypatch, "tide", width)
    found = flows(page)
    assert list(found) == ["Movies", "Episodes", "Albums"]
    run_until(lambda: len(lines(found["Episodes"])) == 2
              and len(set(lines(found["Episodes"]))) == 1)
    if width == 360:
        assert lines(found["Episodes"]) == [2, 2]
        # Home's side margins, 12 px and the cards' own 3 px.
        card = cards(found["Movies"])[0].get_child()
        assert card.compute_bounds(page)[1].get_x() == 15
    assert show_all(page, "Episodes") is not None
    assert show_all(page, "Movies") is None and show_all(page, "Albums") is None
    window.destroy()


def test_an_episode_shows_its_whole_picture(app, demo, monkeypatch):
    window, page = results(app, demo, monkeypatch, "episode 1")
    found = flows(page)
    assert list(found) == ["Episodes"]
    card = cards(found["Episodes"])[0].get_child()
    assert isinstance(card, Card) and card.shape == "landscape"
    frame = card.art.frame
    run_until(lambda: frame.get_height() > 0)
    assert frame.get_width() / frame.get_height() == pytest.approx(16 / 9, abs=0.05)
    window.destroy()


def test_show_all_has_every_hit_of_its_kind(app, full, monkeypatch):
    window, page = results(app, full, monkeypatch, "tide")
    group = next(g for g in page.groups if g.title == "Episodes")
    group.phone.append({"Id": "phone", "Type": "Episode", "Name": "Tide Pools"})
    show_all(page, "Episodes").emit("clicked")
    everything = window.nav.get_visible_page()
    assert everything.get_title() == "Episodes"
    # The first hits at once, then a page more; the rest at the end.
    assert everything.store.get_n_items() == search_groups.FIRST
    run_until(lambda: everything.store.get_n_items() > search_groups.FIRST)
    run_until(lambda: not everything.loading)
    everything.load_more()
    run_until(lambda: everything.store.get_n_items() == 131)
    found = names(everything)
    assert found == [f"Tide {n:03}" for n in range(130)] + ["Tide Pools"]
    everything.load_more()
    assert not everything.loading
    window.nav.pop()
    assert window.nav.get_visible_page() is page
    assert page.stack.get_visible_child_name() == "results"
    window.destroy()


def test_show_all_keeps_its_cards_without_an_answer(app, full, monkeypatch):
    window, page = results(app, full, monkeypatch, "tide")
    told = []
    monkeypatch.setattr(window, "toast", told.append)
    monkeypatch.setattr(window.connection.jellyfin, "items", broken)
    show_all(page, "Episodes").emit("clicked")
    everything = window.nav.get_visible_page()
    run_until(lambda: told)
    assert everything.store.get_n_items() == search_groups.FIRST
    assert not everything.loading
    window.destroy()
