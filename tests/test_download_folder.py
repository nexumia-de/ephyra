"""The download folder (docs/downloads.md#a-folder-of-your-own): readable
names, what is kept where, a folder that is gone, changing the folder
and moving downloads."""
import json
import os
import stat

import pytest
from phosh_toolkit import download_fetch as fetching
from phosh_toolkit.downloads import FOLDER

from conftest import run_until
from ephyra.offline import naming, plan
from ephyra.offline.index import Index
from ephyra.offline.manager import FAILED_STATE, READY, UNAVAILABLE
from ephyra.offline.service import Offline

pytestmark = pytest.mark.usefixtures("main_context")

MOVIE = "97ad993bf16905897954eb9e2fcd41cb"        # The Lighthouse Keeper (2021)
EPISODE = "7cdc6aaa219a0375166473e2c4e46d98"       # Harbour Tales S01E01
SUBTITLES = [
    {"Type": "Subtitle", "Index": 3, "Language": "eng", "IsTextSubtitleStream": True},
    {"Type": "Subtitle", "Index": 4, "Language": "ger", "IsForced": True,
     "IsTextSubtitleStream": True},
    {"Type": "Subtitle", "Index": 5, "IsTextSubtitleStream": True},
]


@pytest.fixture
def card(tmp_path):
    folder = tmp_path / "card" / "Home Cinema"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def offline(signed_in, card, demo):
    demo.media_streams = [dict(s) for s in SUBTITLES]
    signed_in.account.download_folder = str(card)
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.downloader.set_allowed(True)
    yield service
    service.close()


def ready(service, item_id, timeout=20):
    run_until(lambda: service.downloads.state(item_id)[0] == READY
              and service.index.get(item_id).complete, timeout)


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


# --- names ------------------------------------------------------------------

def none_taken(_rel):
    return False


def test_a_movie_is_named_as_jellyfin_and_kodi_name_it():
    item = {"Type": "Movie", "Name": "Heat: Director's Cut", "ProductionYear": 1995}
    found = naming.targets(item, "mkv", [], SUBTITLES, none_taken)
    base = "Movies/Heat_ Director's Cut (1995)/Heat_ Director's Cut (1995)"
    assert found.media == base + ".mkv"
    assert found.subtitles == {3: base + ".eng.srt", 4: base + ".ger.forced.srt",
                               5: base + ".und.srt"}


def test_an_episode_is_named_with_series_season_and_number():
    item = {"Type": "Episode", "SeriesName": "Harbour Tales", "ParentIndexNumber": 2,
            "IndexNumber": 3, "Name": "The Tide"}
    parents = [{"Type": "Series", "ProductionYear": 2022}, {"Type": "Season"}]
    found = naming.targets(item, "mp4", parents, [], none_taken)
    assert found.media == ("Shows/Harbour Tales (2022)/Season 02/"
                           "Harbour Tales S02E03 The Tide.mp4")


def test_double_episodes_specials_and_a_missing_year():
    item = {"Type": "Episode", "SeriesName": "Show", "ParentIndexNumber": 0,
            "IndexNumber": 1, "IndexNumberEnd": 2, "Name": ""}
    assert naming.targets(item, "mkv", [], [], none_taken).media == \
        "Shows/Show/Season 00/Show S00E01-E02.mkv"
    assert naming.targets({"Type": "Movie", "Name": "Untitled"}, "mkv", [], [],
                          none_taken).media == "Movies/Untitled/Untitled.mkv"


def test_names_that_are_taken_are_numbered_and_subtitles_follow_the_video():
    item = {"Type": "Movie", "Name": "Heat", "ProductionYear": 1995}
    taken = {"movies/heat (1995)/heat (1995).mkv", "movies/heat (1995)/heat (1995) (2).eng.srt"}
    found = naming.targets(item, "mkv", [], SUBTITLES[:1] * 1, lambda rel: rel.casefold() in taken)
    assert found.media == "Movies/Heat (1995)/Heat (1995) (2).mkv"
    assert found.subtitles == {3: "Movies/Heat (1995)/Heat (1995) (2).eng.3.srt"}


def test_a_title_that_is_too_long_still_fits_the_hidden_part_file():
    item = {"Type": "Movie", "Name": "ä" * 400, "ProductionYear": 2000}
    found = naming.targets(item, "mkv", [], SUBTITLES[:1], none_taken)
    for rel in (found.media, *found.subtitles.values()):
        name = rel.rsplit("/", 1)[1]
        assert len(f".{name}.part.json.tmp".encode()) <= 255


# --- downloading ------------------------------------------------------------

def test_a_download_lands_in_the_folder_with_readable_names(offline, card, demo):
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    base = "Movies/The Lighthouse Keeper (2021)/The Lighthouse Keeper (2021)"
    assert files(card) == sorted([base + ".mkv", base + ".eng.srt",
                                  base + ".ger.forced.srt", base + ".und.srt"])
    record = offline.index.get(MOVIE)
    assert record.home == str(card) and record.media == base + ".mkv"
    assert offline.index.playable(MOVIE).read_bytes() == demo.media
    # The folder holds media files only: the queue and posters are the app's.
    assert not [p for p in card.rglob("*") if p.name in ("queue.json", "index.json")
                or p.suffix == ".jpg"]
    assert offline.index.local_image(MOVIE, "Primary").is_file()
    assert (offline.downloads.root / "queue.json").exists()
    # The player gets the subtitles of the folder.
    from ephyra.offline.local import stream_for
    stream = stream_for(offline.downloads, demo.items[MOVIE])
    assert sorted(stream.subtitle_files) == [3, 4, 5]


def test_an_episode_goes_below_shows(offline, card, demo):
    offline.downloads.add(demo.items[EPISODE])
    ready(offline, EPISODE)
    media = offline.index.get(EPISODE).media
    assert media.startswith("Shows/Harbour Tales (2022)/Season 01/Harbour Tales S01E01 Episode 1.")


def test_two_downloads_never_share_a_name(offline, card, demo):
    other = dict(demo.items[EPISODE], Id="aa" * 16, Name=demo.items[MOVIE]["Name"],
                 Type="Movie", ProductionYear=2021)
    demo.items[other["Id"]] = other
    for found in (MOVIE, other["Id"]):
        offline.downloads.add(demo.items[found])
        run_until(lambda: found in offline.index)
    names = [offline.index.get(i).media for i in (MOVIE, other["Id"])]
    assert names[0] != names[1] and names[1].endswith("(2021) (2).mkv")


@pytest.fixture
def collided(offline, card, demo, monkeypatch):
    """A download that ended `exists`: the user's file is at its name."""
    mine = []
    real = fetching._finish

    def finish(part, state_path, target, *args, **kwargs):
        if not mine and target.suffix == ".mkv":
            mine.append(target)     # the user copies a file there meanwhile
            target.write_bytes(b"mine")
        return real(part, state_path, target, *args, **kwargs)
    monkeypatch.setattr(fetching, "_finish", finish)
    offline.downloads.add(demo.items[MOVIE])
    run_until(lambda: offline.downloads.name_taken(MOVIE))
    assert offline.downloads.state(MOVIE)[0] == FAILED_STATE
    return mine[0]


def test_a_file_that_appears_meanwhile_is_kept_and_the_download_gets_a_new_name(
        offline, collided, demo):
    downloads = offline.downloads
    downloads.save_under_new_name(MOVIE)
    run_until(lambda: MOVIE in offline.index)
    ready(offline, MOVIE)
    assert collided.read_bytes() == b"mine"
    assert offline.index.get(MOVIE).media.endswith("(2021) (2).mkv")
    assert offline.index.playable(MOVIE).read_bytes() == demo.media


def hidden_parts(card):
    return [p for p in card.rglob("*.part")]


def test_cancel_keeps_the_file_of_the_user(offline, collided, card):
    offline.downloads.cancel(MOVIE)
    assert collided.read_bytes() == b"mine" and not hidden_parts(card)


def test_remove_and_commit_keep_the_file_of_the_user(offline, collided, card):
    downloads = offline.downloads
    downloads.commit(downloads.remove(MOVIE))
    assert collided.read_bytes() == b"mine" and not hidden_parts(card)


def test_remove_all_and_commit_keep_the_file_of_the_user(offline, collided, card):
    downloads = offline.downloads
    for removal in downloads.remove_all():
        downloads.commit(removal)
    assert collided.read_bytes() == b"mine" and not hidden_parts(card)


def test_undo_then_cancel_keeps_the_file_of_the_user(offline, collided, card):
    downloads = offline.downloads
    removal = downloads.remove(MOVIE)
    downloads.undo(removal)
    run_until(lambda: downloads.name_taken(MOVIE))
    downloads.cancel(MOVIE)
    assert collided.read_bytes() == b"mine" and not hidden_parts(card)


def test_removing_deletes_only_our_files_and_empty_folders(offline, card, demo):
    other = card / "Movies" / "Family Videos" / "holiday.mp4"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"mine")
    keeper = card / "Movies" / "The Lighthouse Keeper (2021)" / "notes.txt"
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    keeper.write_text("the user's own file")
    offline.downloads.commit(offline.downloads.remove(MOVIE))
    assert files(card) == ["Movies/Family Videos/holiday.mp4",
                           "Movies/The Lighthouse Keeper (2021)/notes.txt"]
    keeper.unlink()
    offline.downloads.add(demo.items[EPISODE])
    ready(offline, EPISODE)
    offline.downloads.commit(offline.downloads.remove(EPISODE))
    assert files(card) == ["Movies/Family Videos/holiday.mp4"]
    assert card.is_dir() and not (card / "Shows").exists()


def test_the_used_space_counts_our_files_not_the_folders_others(offline, card, demo):
    (card / "film-of-the-user.mkv").write_bytes(b"x" * 100_000)
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    assert offline.downloads.downloader.media.used() == offline.index.bytes_in(str(card))
    assert offline.index.bytes_in(str(card)) < 100_000 + len(demo.media) * 4
    assert offline.index.bytes_in(str(card)) >= len(demo.media)


# --- a folder that is gone --------------------------------------------------

def test_a_folder_that_is_gone_makes_the_download_unavailable_and_back_again(offline, card, demo, tmp_path):
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    gone = tmp_path / "card-away"
    os.rename(card.parent, gone)
    downloads = offline.downloads
    assert downloads.state(MOVIE)[0] == UNAVAILABLE
    assert offline.index.playable(MOVIE) is None and not offline.catalog.downloaded(MOVIE)
    assert downloads.unavailable() and downloads.folder_problem()
    # A new download waits: blocked, nothing is created on the phone.
    downloads.add(demo.items[EPISODE])
    run_until(lambda: downloads.downloader.blocked is not None, 10)
    assert downloads.downloader.blocked.kind == FOLDER
    assert not card.exists()
    os.rename(gone, card.parent)
    downloads.downloader.resume()
    ready(offline, EPISODE)
    assert downloads.state(MOVIE)[0] == READY


# --- changing the folder ------------------------------------------------------

def test_a_download_in_the_app_is_still_there_after_choosing_a_folder(signed_in, card, demo):
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.downloader.set_allowed(True)
    service.downloads.add(demo.items[MOVIE])
    ready(service, MOVIE)
    old = service.index.playable(MOVIE)
    assert service.downloads.set_folder(str(card)) == 1
    assert service.index.playable(MOVIE) == old and service.index.get(MOVIE).home == ""
    assert signed_in.account.download_folder == str(card)
    service.downloads.add(demo.items[EPISODE])
    ready(service, EPISODE)
    assert service.index.get(EPISODE).home == str(card)
    service.close()


def test_move_downloads_copies_then_removes_the_old_files(signed_in, card, demo):
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.downloader.set_allowed(True)
    for found in (MOVIE, EPISODE):
        service.downloads.add(demo.items[found])
        ready(service, found)
    old = service.index.playable(MOVIE)
    assert service.downloads.set_folder(str(card)) == 2
    done = []
    service.downloads.move_downloads(lambda moved, error: done.append((moved, error)))
    run_until(lambda: done, 10)
    assert done == [(2, "")]
    assert not old.exists()
    assert all(r.home == str(card) for r in service.index.records.values())
    base = "Movies/The Lighthouse Keeper (2021)/The Lighthouse Keeper (2021)"
    assert service.index.get(MOVIE).media == base + ".mkv"
    assert service.index.playable(MOVIE).read_bytes() == demo.media
    assert service.index.local_image(MOVIE, "Primary").is_file()
    assert not [p for p in card.rglob(".*") if p.is_file()]
    # And back into the app.
    assert service.downloads.set_folder("") == 2
    done.clear()
    service.downloads.move_downloads(lambda moved, error: done.append((moved, error)))
    run_until(lambda: done, 10)
    assert done == [(2, "")] and files(card) == []
    assert service.index.playable(MOVIE).read_bytes() == demo.media
    assert service.index.get(MOVIE).media.startswith("items/")
    service.close()


def test_a_move_stops_when_the_new_folder_has_no_room(signed_in, card, demo, monkeypatch):
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.downloader.set_allowed(True)
    service.downloads.add(demo.items[MOVIE])
    ready(service, MOVIE)
    service.downloads.set_folder(str(card))
    monkeypatch.setattr("phosh_toolkit.download_storage.free", lambda _root: 10)
    done = []
    service.downloads.move_downloads(lambda moved, error: done.append((moved, error)))
    run_until(lambda: done, 10)
    assert done[0][0] == 0 and "Not enough space" in done[0][1]
    assert service.index.get(MOVIE).home == "" and service.index.playable(MOVIE)
    assert files(card) == []
    service.close()


def test_a_download_not_finished_starts_again_in_the_new_folder(signed_in, card, demo):
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.add(demo.items[MOVIE])
    run_until(lambda: MOVIE in service.index)
    assert service.downloads.set_folder(str(card)) == 0
    record = service.index.get(MOVIE)
    assert record.home == str(card) and record.media.startswith("Movies/")
    service.downloads.downloader.set_allowed(True)
    ready(service, MOVIE)
    assert (card / record.media).is_file()
    service.close()


def test_downloads_made_before_the_folder_existed_still_open(signed_in, demo):
    # An index.json from before: no "home", no "streams".
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.start()
    service.downloads.downloader.set_allowed(True)
    service.downloads.add(demo.items[MOVIE])
    ready(service, MOVIE)
    path = service.downloads.root / "index.json"
    data = json.loads(path.read_text())
    for record in data["records"]:
        record.pop("home")
        record.pop("streams")
    path.write_text(json.dumps(data))
    reread = Index(service.downloads.root)
    assert reread.get(MOVIE).home == "" and reread.playable(MOVIE)
    service.close()


# --- never overwrite, clean up ------------------------------------------------

def test_a_file_that_appeared_before_the_copy_is_never_overwritten(tmp_path):
    from ephyra.offline import relocate
    source = tmp_path / "source.mkv"
    source.write_bytes(b"ours")
    root = tmp_path / "root"
    (root / "Movies").mkdir(parents=True)
    (root / "Movies" / "A.mkv").write_bytes(b"theirs")
    with pytest.raises(FileExistsError):
        relocate.copy_file(source, root, "Movies/A.mkv", lambda: False)
    assert (root / "Movies" / "A.mkv").read_bytes() == b"theirs"
    assert not [p for p in root.rglob(".*") if p.is_file()]
    relocate.copy_file(source, root, "Movies/B.mkv", lambda: False)
    assert (root / "Movies" / "B.mkv").read_bytes() == b"ours"
    assert not [p for p in root.rglob(".*") if p.is_file()]


def test_a_moved_copy_is_on_the_disk_before_it_gets_its_name(tmp_path, monkeypatch):
    # The old file is deleted after the copy: without the sync a power cut
    # then could leave a short file. Pins the order only, no real power cut.
    from ephyra.offline import relocate
    source = tmp_path / "source.mkv"
    source.write_bytes(b"ours")
    root = tmp_path / "root"
    root.mkdir()
    target = root / "Movies" / "A.mkv"
    synced, real = [], os.fsync

    def fsync(fd):
        info = os.fstat(fd)
        synced.append((stat.S_ISREG(info.st_mode), info.st_size if
                       stat.S_ISREG(info.st_mode) else None, target.exists()))
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    relocate.copy_file(source, root, "Movies/A.mkv", lambda: False)
    assert synced[0] == (True, 4, False)            # the whole part, no name yet
    assert (False, None, True) in synced[1:]        # then the directory
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_a_card_taken_out_before_the_copy_is_not_made_on_the_phone(tmp_path):
    from ephyra.offline import relocate
    source = tmp_path / "source.mkv"
    source.write_bytes(b"ours")
    root = tmp_path / "card"
    with pytest.raises(FileNotFoundError):
        relocate.copy_file(source, root, "Movies/A.mkv", lambda: False)
    assert not root.exists() and source.read_bytes() == b"ours"


def test_a_cancelled_copy_leaves_nothing_behind(tmp_path):
    from ephyra.offline import relocate
    source = tmp_path / "source.mkv"
    source.write_bytes(b"ours")
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(InterruptedError):
        relocate.copy_file(source, root, "Movies/A.mkv", lambda: True)
    assert not list(root.iterdir()) and source.read_bytes() == b"ours"


def test_a_move_that_meets_a_new_file_keeps_the_old_downloads(offline, card, demo, tmp_path):
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    other = tmp_path / "other"
    other.mkdir()
    downloads = offline.downloads
    downloads.set_folder(str(other))
    # The name was free when planned; a player writes it before the copy.
    from ephyra.offline import relocate
    moves = relocate.plan_moves(offline.index, str(other))
    target = other / moves[0].pairs[0][1]
    real = relocate.copy_file

    def late(source, root, rel, cancelled):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"theirs")
        return real(source, root, rel, cancelled)

    relocate.copy_file = late
    try:
        done = []
        downloads.move_downloads(lambda moved, error: done.append((moved, error)))
        run_until(lambda: done, 10)
    finally:
        relocate.copy_file = real
    assert done[0][0] == 0 and "exists" in done[0][1].lower()
    assert target.read_bytes() == b"theirs"
    assert offline.index.get(MOVIE).home == str(card) and offline.index.playable(MOVIE)


def test_the_copies_of_a_download_removed_during_its_move_are_deleted(offline, card, demo, tmp_path):
    offline.downloads.add(demo.items[MOVIE])
    ready(offline, MOVIE)
    other = tmp_path / "other"
    other.mkdir()
    downloads = offline.downloads
    downloads.set_folder(str(other))
    from ephyra.offline import relocate
    real = relocate.copy_file

    def copy_then_remove(*args):
        real(*args)
        offline.index.records.pop(MOVIE, None)      # the user removed it meanwhile

    relocate.copy_file = copy_then_remove
    try:
        done = []
        downloads.move_downloads(lambda moved, error: done.append((moved, error)))
        run_until(lambda: done, 10)
    finally:
        relocate.copy_file = real
    assert done == [(0, "")]
    assert files(other) == []
