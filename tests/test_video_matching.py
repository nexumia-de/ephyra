"""Videos of the video folders that the server has too
(docs/local-videos.md#matched-to-the-server): matching by ids, title and
year, series and number; handing the phone's state over; the Home rows
playing the file of a server item, and searching what is on the
phone."""
from types import SimpleNamespace

import pytest
from phosh_toolkit.http import NETWORK, HttpError

from conftest import run_until
from ephyra.api import Jellyfin
from ephyra.demo import PASSWORD
from ephyra.offline.search import favorites, on_phone
from ephyra.videos import handover, matching
from ephyra.videos.catalog import VideoCatalog
from ephyra.videos.library import LocalVideos
from ephyra.videos.server import look_up
from ephyra.videos.stream import stream_for
from test_local_videos import tree  # noqa: F401

HARBOUR_S01E01 = "7cdc6aaa"
NORTHERN_LIGHTS = "354fafa061573a9062bef00af8d4a9b2"


def film(entry_id, title, year, tmdb="", imdb=""):
    return {"id": entry_id, "kind": "movie", "title": title, "year": year,
            "tmdb": tmdb, "imdb": imdb}


def episode(entry_id, series, season, number, year=0, tmdb=""):
    return {"id": entry_id, "kind": "episode", "series": series, "series_year": year,
            "series_tmdb": tmdb, "season": season, "number": number}


SERVER_FILMS = [
    {"Id": "a", "Name": "Heat", "ProductionYear": 1995, "ProviderIds": {"Tmdb": "949"}},
    {"Id": "b", "Name": "The Matrix", "ProductionYear": 1999, "ProviderIds": {}},
    {"Id": "c", "Name": "Solaris", "ProductionYear": 1972},
    {"Id": "d", "Name": "Solaris", "ProductionYear": 2002},
]


def test_films_match_by_id_then_by_title_and_year():
    found = matching.movies([
        film("l1", "Heat (Director's Cut)", 1996, tmdb="949"),   # the id wins
        film("l2", "the.matrix", 1999),
        film("l3", "Solaris", 2002),
        film("l4", "Solaris", None),          # no year: no guess
        film("l5", "The Matrix", 2003),
    ], SERVER_FILMS)
    assert {k: v["Id"] for k, v in found.items()} == {"l1": "a", "l2": "b", "l3": "d"}


def test_episodes_match_by_series_then_season_and_number():
    shows = [{"Id": "s1", "Name": "Harbour Tales", "ProductionYear": 2022},
             {"Id": "s2", "Name": "Night Market", "ProductionYear": 2024},
             {"Id": "s3", "Name": "Night Market", "ProductionYear": 1999},
             {"Id": "s4", "Name": "Other Name", "ProviderIds": {"Tmdb": "77"}}]
    entries = [episode("e1", "Harbour Tales", 1, 2),
               episode("e2", "Harbour Tales", 3, 1),          # not on the server
               # Two server series of that name: the year of another
               # episode of the same local series decides.
               episode("e3", "Night Market", 1, 1),
               episode("e4", "Night Market", 1, 1, year=2024),
               episode("e5", "Local Name", 1, 1, tmdb="77")]
    matched = matching.series(entries, shows)
    assert {k: v["Id"] for k, v in matched.items()} == {
        "Harbour Tales": "s1", "Night Market": "s2", "Local Name": "s4"}
    server = {"s1": [{"Id": "x12", "ParentIndexNumber": 1, "IndexNumber": 2}],
              "s2": [{"Id": "y11", "ParentIndexNumber": 1, "IndexNumber": 1}],
              "s4": [{"Id": "z11", "ParentIndexNumber": 1, "IndexNumber": 1}]}
    found = matching.episodes(entries, matched, server)
    expected = {"e1": "x12", "e3": "y11", "e4": "y11", "e5": "z11"}
    assert {k: v["Id"] for k, v in found.items()} == expected


@pytest.mark.parametrize("state, server, expected", [
    ({"Played": True, "LastPlayedDate": "2026-12-10T20:00:00.000000Z"}, {},
     [(handover.PLAYED, "2026-12-10T20:00:00.000000Z")]),
    ({"PlaybackPositionTicks": 600, "LastPlayedDate": "2026-12-10T20:00:00.000000Z"},
     {"LastPlayedDate": "2026-12-01T20:00:00.0000000Z"}, [(handover.POSITION, 600)]),
    # The server knows something newer, or has it watched: it wins.
    ({"PlaybackPositionTicks": 600, "LastPlayedDate": "2026-12-01T20:00:00.000000Z"},
     {"LastPlayedDate": "2026-12-10T20:00:00.0000000Z"}, []),
    ({"PlaybackPositionTicks": 600}, {"Played": True}, []),
    ({"IsFavorite": True}, {"IsFavorite": False}, [(handover.FAVOURITE, True)]),
    ({"IsFavorite": False, "Played": False}, {"IsFavorite": True}, []),
])
def test_the_newer_state_is_handed_over(state, server, expected):
    assert handover.actions(state, server) == expected


@pytest.fixture
def jellyfin(demo):
    client = Jellyfin(device_id="test")
    client.base_url = demo.url
    client.authenticate("robin", PASSWORD)
    return client


@pytest.fixture
def videos(tree, tmp_path, main_context):  # noqa: F811
    nordlicht = tree / "Movies" / "Nordlicht (2019)"
    nordlicht.mkdir(parents=True)
    (nordlicht / "Nordlicht (2019).mkv").write_bytes(b"")
    (nordlicht / "movie.nfo").write_text(
        "<movie><title>Nordlicht</title><tmdbid>910001</tmdbid></movie>")
    (tree / "Movies" / "Moth Season (2022).mkv").write_bytes(b"")
    library = LocalVideos(tmp_path / "state")
    done = []
    library.scan([str(tree)], done=done.append)
    run_until(lambda: done)
    return library


def by_title(videos, title):
    return next(i for i, e in videos.entries.items()
                if e["title"] == title or (e["kind"] == "episode"
                                           and f"{e['series']} {e['season']}x{e['number']}" == title))


def test_the_server_is_asked_and_the_state_handed_over(videos, jellyfin, demo):
    moth = by_title(videos, "Moth Season")
    videos.note(moth, {"PlaybackPositionTicks": 6_000_000_000,
                       "LastPlayedDate": "2026-12-16T20:00:00.000000Z"})
    videos.favourite(moth, True)
    heat = by_title(videos, "Heat")
    videos.mark(heat, True)
    matches, handed = look_up(jellyfin, videos.entries.values(), dict(videos.state))
    moth_server = next(i for i in demo.items.values() if i["Name"] == "Moth Season")["Id"]
    assert matches[moth] == moth_server
    assert matches[by_title(videos, "Nordlicht")] == NORTHERN_LIGHTS       # by its TMDb id
    s01e01 = matches[by_title(videos, "Harbour Tales 1x1")]
    assert s01e01.startswith(HARBOUR_S01E01)
    assert by_title(videos, "Harbour Tales 2x1") in matches
    assert heat not in matches and by_title(videos, "Alien") not in matches
    assert handed == [moth]
    data = demo.items[moth_server]["UserData"]
    assert data["PlaybackPositionTicks"] == 6_000_000_000 and data["IsFavorite"]
    videos.set_matches(matches, handed)
    assert moth not in videos.state and heat in videos.state
    # The On This Device row keeps only what the server does not have;
    # Harbour Tales has a season 1 episode 2 the server has too, so the
    # whole series is matched.
    catalog = VideoCatalog(videos)
    names = [i["Name"] for i in catalog.row()]
    assert "Moth Season" not in names and "Nordlicht" not in names
    assert "Harbour Tales" not in names and {"Heat", "Alien", "Loose Show"} <= set(names)
    # The server's episode plays the file; nothing local-only about it.
    item = demo.items[s01e01]
    stream = stream_for(videos, item)
    assert stream.item_id == s01e01 and stream.uri.startswith("file://")
    assert "S01E01" in stream.uri
    # Without the server every video counts on the phone again.
    videos.set_matches({})
    assert "Moth Season" in [i["Name"] for i in catalog.row()]


def test_the_star_of_a_show_goes_to_the_server_with_its_last_episode(videos, jellyfin, demo):
    harbour = next(i for i, s in videos.series_items.items() if s["Name"] == "Harbour Tales")
    loose = next(i for i, s in videos.series_items.items() if s["Name"] == "Loose Show")
    server = next(i for i in demo.items.values()
                  if i["Type"] == "Series" and i["Name"] == "Harbour Tales")
    offline = SimpleNamespace(videos=videos)
    for show in (harbour, loose):
        videos.favourite(show, True)
    # An episode the server does not have: the show stays the phone's.
    extra = {**videos.entries[by_title(videos, "Harbour Tales 2x1")], "id": "local-extra",
             "number": 99}
    videos.entries["local-extra"] = extra
    videos._build()
    matches, handed = look_up(jellyfin, videos.entries.values(), dict(videos.state))
    assert handed == [] and not server["UserData"].get("IsFavorite")
    videos.set_matches(matches, handed)
    assert [i["Id"] for i in favorites(offline)] == [harbour, loose]
    # The server has all of it: it gets the star, the phone forgets it.
    del videos.entries["local-extra"]
    videos._build()
    matches, handed = look_up(jellyfin, videos.entries.values(), dict(videos.state))
    assert handed == [harbour] and harbour not in matches
    assert server["UserData"]["IsFavorite"]
    videos.set_matches(matches, handed)
    assert set(videos.state) == {loose}
    assert [i["Id"] for i in favorites(offline)] == [loose]


def test_home_gets_the_phones_started_videos(videos):
    catalog = VideoCatalog(videos)
    heat, alien = by_title(videos, "Heat"), by_title(videos, "Alien")
    videos.progress(heat, 1200, 7200)
    videos.note(alien, {"PlaybackPositionTicks": 10, "LastPlayedDate": "2020-01-01T00:00:00.000000Z"})
    videos.mark(by_title(videos, "Harbour Tales 1x1"), True)
    server = [{"Id": "s", "UserData": {"LastPlayedDate": "2025-01-01T00:00:00.0000000Z"}}]
    sections = catalog.with_home([("Continue Watching", server, "landscape", None),
                                  ("Next Up", [], "landscape", None),
                                  ("Latest Movies", [{"Id": "m"}], "poster", "v")])
    resume, up, latest = sections
    assert [i["Id"] for i in resume[1]] == [heat, "s", alien]
    assert [i["Name"] for i in up[1]] == ["The Tide"]
    assert latest == ("Latest Movies", [{"Id": "m"}], "poster", "v")
    videos.set_matches({heat: "x"})
    assert heat not in [i["Id"] for i in catalog.with_home(
        [("Continue Watching", [], "landscape", None)])[0][1]]


class Downloads:
    """The downloads' catalog and index as `search.on_phone` reads them."""

    def __init__(self, movies=(), series=None):
        self._movies, self._series = list(movies), dict(series or {})

    def movies(self):
        return self._movies

    def series_ids(self):
        return sorted(self._series)

    def item(self, series_id):
        series = self._series[series_id][0]
        if series is None:
            raise HttpError(NETWORK, "not kept")
        return series

    def episodes(self, series_id):
        return self._series[series_id][1]


def test_search_finds_the_videos_only_on_the_phone_and_offline_the_downloads(videos):
    downloads = Downloads(
        movies=[{"Id": "d1", "Type": "Movie", "Name": "The Heat Wave"}],
        series={"s1": ({"Id": "s1", "Type": "Series", "Name": "Tidewater"},
                       [{"Id": "e1", "Type": "Episode", "Name": "High Tide"}]),
                "s2": (None, [{"Id": "e2", "Type": "Episode", "Name": "Tide Pools"}])})
    offline = SimpleNamespace(videos=videos, catalog=downloads, index=downloads)

    def names(term, **kw):
        return [i["Name"] for i in on_phone(offline, term, **kw)]

    # Letters and digits, case folded; films, then series, then episodes.
    assert names("HEAT") == ["Heat"]
    assert names("harbour.tales") == ["Harbour Tales"]
    assert names("tide") == ["The Tide"]
    assert names("tide", downloads=True) == ["Tidewater", "High Tide", "The Tide", "Tide Pools"]
    assert names("heat", downloads=True) == ["Heat", "The Heat Wave"]
    assert names("  ") == [] and names("zzz", downloads=True) == []
    assert all(i["LocalOnly"] for i in on_phone(offline, "a"))
    # What the server has comes with the server's results.
    videos.set_matches({by_title(videos, "Heat"): "x",
                        by_title(videos, "Harbour Tales 1x2"): "y"})
    assert names("heat") == [] and names("tide") == []
    assert names("harbour") == ["Harbour Tales"]      # not all its episodes
