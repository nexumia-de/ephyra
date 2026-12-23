from datetime import datetime

from ephyra import text


def test_duration():
    assert text.duration(6720 * 10_000_000) == "1 h 52 min"
    assert text.duration(3600 * 10_000_000) == "1 h"
    assert text.duration(2700 * 10_000_000) == "45 min"
    assert text.duration(200 * 10_000_000) == "3:20"
    assert text.duration(0) == ""


def test_clock():
    assert text.clock(5) == "0:05"
    assert text.clock(3723) == "1:02:03"


EPISODE = {"Type": "Episode", "Name": "Pilot", "SeriesName": "Harbour Tales",
           "ParentIndexNumber": 1, "IndexNumber": 4,
           "RunTimeTicks": 2700 * 10_000_000}


def test_episode_card():
    assert text.title(EPISODE) == "Harbour Tales"
    assert text.subtitle(EPISODE) == "S1:E4 · Pilot"
    assert text.facts(EPISODE) == "S1:E4 · 45 min"


def test_movie_facts():
    movie = {"Type": "Movie", "ProductionYear": 2021,
             "RunTimeTicks": 6720 * 10_000_000, "OfficialRating": "12",
             "CommunityRating": 7.14}
    assert text.facts(movie) == "2021 · 1 h 52 min · 12 · ★ 7.1"


def test_album_facts_start_with_the_artist():
    album = {"Type": "MusicAlbum", "AlbumArtist": "The Low Tides",
             "ProductionYear": 2020}
    assert text.facts(album) == "The Low Tides · 2020"


def test_season_facts_start_with_the_season():
    season = {"Type": "Season", "Name": "Season 1", "SeriesName": "Harbour Tales",
              "ChildCount": 6}
    assert text.facts(season) == "Season 1 · 6 episodes"
    assert text.facts({**season, "ChildCount": 1}) == "Season 1 · 1 episode"


def test_resume_and_ends_at():
    item = {"RunTimeTicks": 3600 * 10_000_000,
            "UserData": {"PlaybackPositionTicks": 1200 * 10_000_000}}
    assert text.resume_seconds(item) == 1200
    assert round(text.played_fraction(item), 2) == 0.33
    assert text.ends_at(item, datetime(2026, 11, 3, 20, 0), 1200) == "Ends at 20:40"
    item["UserData"]["Played"] = True
    assert text.resume_seconds(item) == 0


def test_row_length_says_what_is_left_of_a_started_item():
    def episode(minutes, **data):
        return {**EPISODE, "UserData": {
            "PlaybackPositionTicks": minutes * 60 * 10_000_000, **data}}
    assert text.length(EPISODE) == "45 min"
    assert text.length(episode(18)) == "27 min left"
    assert text.length(episode(44.8)) == "1 min left"
    # Played, or a position past the end: the whole length.
    assert text.length(episode(18, Played=True)) == "45 min"
    assert text.length(episode(46)) == "45 min"
    long = {**episode(5), "RunTimeTicks": 6900 * 10_000_000}
    assert text.length(long) == "1 h 50 min left"
    assert text.length({"UserData": {"PlaybackPositionTicks": 5}}) == ""
