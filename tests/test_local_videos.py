"""Films and series from the video folders (docs/local-videos.md): what
the names and .nfo files say, the scan, the pages' answers, playing a
file and keeping the watched state on the phone."""
import json
import os
import shutil
from pathlib import Path

import pytest

from conftest import run_until
from ephyra.videos import is_local_id, names, nfo, scanner
from ephyra.videos.catalog import VideoCatalog
from ephyra.videos.library import LocalVideos
from ephyra.videos.stream import stream_for

CLIP = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"

HEAT_NFO = """<?xml version="1.0" encoding="UTF-8"?>
<movie><title>Heat</title><year>1995</year><plot>A thief and a cop.</plot>
<runtime>170</runtime><uniqueid type="tmdb" default="true">949</uniqueid>
<uniqueid type="imdb">tt0113277</uniqueid></movie>
https://www.themoviedb.org/movie/949
"""
SHOW_NFO = """<tvshow><title>Harbour Tales</title><year>2022</year>
<plot>Small stories from a port.</plot><tmdbid>4242</tmdbid></tvshow>"""


def touch(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "Videos"
    heat = root / "Movies" / "Heat (1995)"
    touch(heat / "Heat (1995).mkv")
    touch(heat / "Heat (1995).eng.srt", b"1\n00:00:01,000 --> 00:00:02,000\nHi\n")
    touch(heat / "Heat (1995).ger.forced.srt")
    touch(heat / "poster.jpg", b"jpg")
    touch(heat / "fanart.jpg", b"jpg")
    touch(heat / "movie.nfo", HEAT_NFO.encode())
    touch(heat / "extras" / "behind the scenes.mkv")
    touch(root / "Movies" / "Alien.1979.1080p.BluRay.x264.mkv")
    show = root / "Shows" / "Harbour Tales (2022)"
    touch(show / "tvshow.nfo", SHOW_NFO.encode())
    touch(show / "poster.jpg", b"jpg")
    touch(show / "Season 01" / "Harbour Tales S01E01 Pilot.mkv")
    touch(show / "Season 01" / "Harbour Tales S01E02 The Tide.mkv")
    touch(show / "Season 01" / "Harbour Tales S01E02 The Tide.nfo",
          b"<episodedetails><title>The Tide</title><plot>It turns.</plot></episodedetails>")
    touch(show / "Season 02" / "S02E01.mkv")
    touch(root / "Loose.Show.S03E04.720p.WEB-DL.mkv")
    touch(root / "notes.txt")
    return root


# --- names ------------------------------------------------------------------

@pytest.mark.parametrize("stem, expected", [
    ("Heat (1995)", ("Heat", 1995)),
    ("Heat (1995) [1080p]", ("Heat", 1995)),
    ("Alien.1979.1080p.BluRay.x264", ("Alien", 1979)),
    ("The_Matrix_[1999]", ("The Matrix", 1999)),
    ("Some Home Video", ("Some Home Video", None)),
    ("Holiday 1080p", ("Holiday", None)),
])
def test_a_film_name_gives_title_and_year(stem, expected):
    assert names.movie(stem) == expected


@pytest.mark.parametrize("stem, expected", [
    ("Harbour Tales S01E02 The Tide", ("Harbour Tales", 1, 2, None, "The Tide")),
    ("harbour.tales.s02e10.1080p.web-dl", ("harbour.tales", 2, 10, None, "")),
    ("Show S01E01-E02 Double", ("Show", 1, 1, 2, "Double")),
    ("Show.S01E01E02.720p", ("Show", 1, 1, 2, "")),
    ("Show S01E01-02", ("Show", 1, 1, 2, "")),
    # A quality tag after the number is no last episode.
    ("Loose.Show.S03E05.720p.WEB-DL", ("Loose.Show", 3, 5, None, "")),
    ("Show.S01E01.480p", ("Show", 1, 1, None, "")),
    ("Show 3x07", ("Show", 3, 7, None, "")),
    ("S01E05", ("", 1, 5, None, "")),
])
def test_an_episode_name_gives_season_and_number(stem, expected):
    assert names.episode(stem) == expected


def test_a_film_name_is_not_an_episode_and_folders_name_seasons():
    assert names.episode("Heat (1995)") is None
    assert [names.season_of_folder(n) for n in ("Season 02", "S3", "Staffel 1", "Specials", "Extras")] \
        == [2, 3, 1, 0, None]


def test_nfo_fields_and_a_hostile_file(tmp_path):
    good = touch(tmp_path / "a.nfo", HEAT_NFO.encode())
    assert nfo.read(good) == {"title": "Heat", "plot": "A thief and a cop.", "year": 1995,
                              "runtime": 170, "tmdb": "949", "imdb": "tt0113277"}
    bomb = touch(tmp_path / "b.nfo", b'<!DOCTYPE x [<!ENTITY a "aaaa">]><movie><title>&a;</title></movie>')
    assert nfo.read(bomb) == {}
    # Whatever the encoding, a DOCTYPE is refused by the parser, even one
    # that expands to little.
    payload = '<!DOCTYPE x [<!ENTITY a "aaaa">]><movie><title>&a;</title></movie>'
    for name, encoding in (("u16", "utf-16"), ("u16le", "utf-16-le"), ("u8", "utf-8")):
        body = ('<?xml version="1.0" encoding="%s"?>' % encoding.replace("-le", "")
                + payload).encode(encoding)
        assert nfo.read(touch(tmp_path / f"{name}.nfo", body)) == {}
    plain = b'<!DOCTYPE movie><movie><title>X</title></movie>'
    assert nfo.read(touch(tmp_path / "e.nfo", plain)) == {}
    assert nfo.read(touch(tmp_path / "c.nfo", b"not xml")) == {}
    assert nfo.read(tmp_path / "missing.nfo") == {}
    old = touch(tmp_path / "d.nfo", b"<movie><title>Old</title><id>tt1234567</id></movie>")
    assert nfo.read(old)["imdb"] == "tt1234567"


@pytest.mark.parametrize("encoding", ["Shift_JIS", "Big5", "UTF-16LE", "UTF-16", "ISO-8859-1", "GBK"])
def test_nfo_in_any_declared_encoding_is_read_or_skipped(tmp_path, encoding):
    text = '<?xml version="1.0" encoding="%s"?><movie><title>%s</title></movie>' % (encoding, "Heat")
    path = touch(tmp_path / "a.nfo", text.encode(encoding))
    assert nfo.read(path) == {"title": "Heat"}
    # A DOCTYPE stays refused in every encoding.
    bomb = text.replace("<movie>", '<!DOCTYPE x [<!ENTITY a "aa">]><movie>')
    assert nfo.read(touch(tmp_path / "b.nfo", bomb.encode(encoding))) == {}


def test_nfo_with_text_the_encoding_cannot_hold_or_an_unknown_one_is_skipped(tmp_path):
    bad = b'<?xml version="1.0" encoding="Shift_JIS"?><movie><title>\xff\xff</title></movie>'
    assert nfo.read(touch(tmp_path / "a.nfo", bad)) == {}
    unknown = b'<?xml version="1.0" encoding="x-nope"?><movie><title>A</title></movie>'
    assert nfo.read(touch(tmp_path / "b.nfo", unknown)) == {}
    assert nfo.read(touch(tmp_path / "c.nfo", b"\xff\xfe<\x00")) == {}


def test_the_scan_goes_on_past_a_bad_nfo(tmp_path):
    root = tmp_path / "v"
    touch(root / "A (2001)" / "A (2001).mkv")
    touch(root / "A (2001)" / "A (2001).nfo",
          '<?xml version="1.0" encoding="Shift_JIS"?><movie><title>\u65e5\u672c</title></movie>'.encode("shift_jis"))
    touch(root / "B (2002)" / "B (2002).mkv")
    touch(root / "B (2002)" / "B (2002).nfo",
          b'<?xml version="1.0" encoding="x-nope"?><movie><title>B</title></movie>')
    touch(root / "C (2003)" / "C (2003).mkv")
    found = {e["path"].split("/")[-1]: e for e in scanner.scan([str(root)])}
    assert sorted(found) == ["A (2001).mkv", "B (2002).mkv", "C (2003).mkv"]
    assert found["A (2001).mkv"]["title"] == "\u65e5\u672c"


# --- the scan -----------------------------------------------------------------

def test_the_scan_finds_films_and_episodes_with_their_files(tree):
    found = {e["path"].replace(str(tree) + "/", ""): e for e in scanner.scan([str(tree)])}
    assert sorted(found) == [
        "Loose.Show.S03E04.720p.WEB-DL.mkv", "Movies/Alien.1979.1080p.BluRay.x264.mkv",
        "Movies/Heat (1995)/Heat (1995).mkv",
        "Shows/Harbour Tales (2022)/Season 01/Harbour Tales S01E01 Pilot.mkv",
        "Shows/Harbour Tales (2022)/Season 01/Harbour Tales S01E02 The Tide.mkv",
        "Shows/Harbour Tales (2022)/Season 02/S02E01.mkv"]
    heat = found["Movies/Heat (1995)/Heat (1995).mkv"]
    assert (heat["kind"], heat["title"], heat["year"], heat["plot"], heat["tmdb"], heat["imdb"]) == (
        "movie", "Heat", 1995, "A thief and a cop.", "949", "tt0113277")
    assert heat["poster"].endswith("Heat (1995)/poster.jpg") and heat["backdrop"].endswith("fanart.jpg")
    assert [(s["language"], s["forced"]) for s in heat["subtitles"]] == [("eng", False), ("ger", True)]
    alien = found["Movies/Alien.1979.1080p.BluRay.x264.mkv"]
    assert (alien["title"], alien["year"], alien["poster"]) == ("Alien", 1979, "")
    tide = found["Shows/Harbour Tales (2022)/Season 01/Harbour Tales S01E02 The Tide.mkv"]
    assert (tide["series"], tide["season"], tide["number"], tide["plot"]) == (
        "Harbour Tales", 1, 2, "It turns.")
    assert tide["series_year"] == 2022 and tide["series_tmdb"] == "4242"
    assert tide["series_poster"].endswith("Harbour Tales (2022)/poster.jpg")
    # The series name comes from the folder when the file only has the number.
    assert found["Shows/Harbour Tales (2022)/Season 02/S02E01.mkv"]["series"] == "Harbour Tales"
    # A loose file in the scan root names its series itself.
    loose = found["Loose.Show.S03E04.720p.WEB-DL.mkv"]
    assert (loose["series"], loose["season"], loose["number"]) == ("Loose Show", 3, 4)


def test_the_same_film_in_two_folders_counts_once(tree, tmp_path):
    other = tmp_path / "card"
    touch(other / "Heat (1995).mkv")
    found = scanner.scan([str(tree), str(other)])
    assert len([e for e in found if e["title"] == "Heat"]) == 1


# --- the library --------------------------------------------------------------

@pytest.fixture
def videos(tree, tmp_path, main_context):
    library = LocalVideos(tmp_path / "state")
    done = []
    library.scan([str(tree)], done=done.append)
    run_until(lambda: done)
    return library


def test_the_library_makes_items_like_the_servers_and_keeps_the_index(videos, tree, tmp_path):
    catalog = VideoCatalog(videos)
    assert [m["Name"] for m in catalog.movies()] == ["Alien", "Heat"]
    heat = next(m for m in catalog.movies() if m["Name"] == "Heat")
    assert is_local_id(heat["Id"]) and heat["LocalOnly"]
    assert (heat["ProductionYear"], heat["RunTimeTicks"]) == (1995, 170 * 60 * 10_000_000)
    assert heat["ImageTags"] == {"Primary": "local"} and heat["ProviderIds"]["Tmdb"] == "949"
    assert videos.image(heat["Id"], "Primary").name == "poster.jpg"
    series = {s["Name"]: s for s in catalog.series()}
    assert sorted(series) == ["Harbour Tales", "Loose Show"]
    harbour = series["Harbour Tales"]
    assert [s["Name"] for s in catalog.seasons(harbour["Id"])] == ["Season 1", "Season 2"]
    assert [e["IndexNumber"] for e in catalog.episodes(harbour["Id"])] == [1, 2, 1]
    assert videos.image(harbour["Id"], "Primary").name == "poster.jpg"
    # What the last scan found is there at once at the next start.
    again = LocalVideos(tmp_path / "state")
    assert again.has_videos() and len(again.entries) == len(videos.entries)


def test_next_up_follows_the_last_watched_episode(videos):
    catalog = VideoCatalog(videos)
    harbour = next(s for s in catalog.series() if s["Name"] == "Harbour Tales")
    first, second, third = catalog.episodes(harbour["Id"])
    assert catalog.next_up(1, harbour["Id"])[0]["Id"] == first["Id"]
    videos.mark(first["Id"], True)
    assert catalog.next_up(1, harbour["Id"])[0]["Id"] == second["Id"]
    assert catalog.following(second)["Id"] == third["Id"] and catalog.following(third) is None
    videos.mark(harbour["Id"], True)
    assert catalog.next_up(1, harbour["Id"]) == []
    assert videos.series_items[harbour["Id"]]["UserData"]["Played"] is True


def test_a_show_only_on_this_device_can_be_undone_too(tree, tmp_path):
    videos = LocalVideos(tmp_path / "state")
    videos.scan([str(tree)])
    run_until(lambda: videos.has_videos())
    show = next(i for i, s in videos.series_items.items() if s["Name"] == "Harbour Tales")
    first, second, third = videos.episodes(show)
    videos.mark(first["Id"], True)
    videos.progress(second["Id"], 600, 2400)
    kept = dict(videos.state)
    before = videos.mark(show, True)
    assert set(before) == {first["Id"], second["Id"], third["Id"]}
    videos.favourite(third["Id"], True)
    videos.put_back(before)
    assert videos.state == {**kept, third["Id"]: {"IsFavorite": True}}
    # Also after a restart.
    assert LocalVideos(tmp_path / "state").state == videos.state


def test_watching_keeps_position_and_played_on_the_phone_across_rescans(videos, tree, tmp_path):
    heat = next(m for m in VideoCatalog(videos).movies() if m["Name"] == "Heat")
    played, ticks = videos.progress(heat["Id"], 1200, 10200)
    assert (played, ticks) == (False, 12_000_000_000)
    item = VideoCatalog(videos).item(heat["Id"])
    assert item["UserData"]["PlaybackPositionTicks"] == 12_000_000_000
    assert 11 < item["UserData"]["PlayedPercentage"] < 12
    videos.favourite(heat["Id"], True)
    assert videos.progress(heat["Id"], 10000, 10200)[0] is True
    done = []
    videos.scan([str(tree)], done=done.append)
    run_until(lambda: done)
    kept = LocalVideos(tmp_path / "state").by_id[heat["Id"]]["UserData"]
    assert kept["Played"] and kept["IsFavorite"]


def test_a_show_keeps_its_star_across_rescans_and_restarts(videos, tree, tmp_path):
    harbour = next(s for s in VideoCatalog(videos).series() if s["Name"] == "Harbour Tales")

    def starred(library):
        return [s["Name"] for s in library.series_items.values() if s["UserData"]["IsFavorite"]]
    assert starred(videos) == []
    videos.favourite(harbour["Id"], True)
    assert starred(videos) == ["Harbour Tales"]
    videos.mark(harbour["Id"], True)
    done = []
    videos.scan([str(tree)], done=done.append)
    run_until(lambda: done)
    again = LocalVideos(tmp_path / "state")
    assert starred(videos) == starred(again) == ["Harbour Tales"]
    assert again.series_items[harbour["Id"]]["UserData"]["Played"] is True
    again.favourite(harbour["Id"], False)
    assert starred(LocalVideos(tmp_path / "state")) == []


def test_a_state_file_from_before_the_stars_of_shows_still_opens(videos, tmp_path):
    heat = next(m for m in VideoCatalog(videos).movies() if m["Name"] == "Heat")
    (tmp_path / "state" / "local-state.json").write_text(json.dumps(
        {"version": 1, "items": {heat["Id"]: {"Played": True, "IsFavorite": True}}}))
    old = LocalVideos(tmp_path / "state")
    assert old.by_id[heat["Id"]]["UserData"]["IsFavorite"]
    assert not any(s["UserData"]["IsFavorite"] for s in old.series_items.values())
    show = next(iter(old.series_items))
    old.favourite(show, True)
    kept = LocalVideos(tmp_path / "state")
    assert kept.by_id[show]["UserData"]["IsFavorite"]
    assert kept.by_id[heat["Id"]]["UserData"]["Played"]


def test_a_removed_folder_drops_its_videos_but_a_missing_one_keeps_them(videos, tree, tmp_path):
    done = []
    videos.scan([], keep=[str(tree)], done=done.append)
    run_until(lambda: done)
    assert len(videos.entries) == 6 and videos.has_videos()
    shutil.rmtree(tree)
    videos._build()
    assert not videos.has_videos()          # not there: nothing is listed
    done.clear()
    videos.scan([], keep=[], done=done.append)
    run_until(lambda: done)
    assert videos.entries == {}


def test_the_player_gets_the_file_and_the_subtitles_beside_it(tree, tmp_path, main_context):
    library = LocalVideos(tmp_path / "state")
    done = []
    library.scan([str(tree)], done=done.append)
    run_until(lambda: done)
    heat = next(m for m in VideoCatalog(library).movies() if m["Name"] == "Heat")
    stream = stream_for(library, heat)
    assert stream.local and stream.uri.endswith("Heat%20(1995).mkv")
    assert sorted(stream.subtitle_files.values()) == sorted(
        str(p) for p in (tree / "Movies" / "Heat (1995)").glob("*.srt"))
    stream.subtitle_index = 1
    assert stream.subtitle_file.endswith(".eng.srt")
    assert stream_for(library, {"Id": "local-nothing"}) is None
    os.remove(tree / "Movies" / "Heat (1995)" / "Heat (1995).mkv")
    library._build()
    assert stream_for(library, heat) is None
