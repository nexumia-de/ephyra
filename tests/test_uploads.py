"""Uploading videos of the video folders (docs/uploads.md) without
widgets: the names on the server, the queue against a WebDAV server, the
scan and the hand-over of the phone's state against the demo server."""
import json
import threading
from types import SimpleNamespace

import pytest
from gi.repository import GLib
from phosh_toolkit import upload_channel
from phosh_toolkit.http import basic_auth
from phosh_toolkit.webdav import UploadError

from conftest import run_until
from ephyra import keyring, upload_actions
from ephyra.offline.service import Offline
from ephyra.videos import after_upload, matching, scanner, upload_plan, uploads
from test_local_videos import tree  # noqa: F401

LIBRARIES = {"movies": {"id": "m", "name": "Movies", "folder": "movies"},
             "tvshows": {"id": "s", "name": "Shows", "folder": "shows"}}


def entries(root):
    return {(e["title"], e.get("number")): e for e in scanner.scan([str(root)])}


def targets(entry, folder, **kwargs):
    return {f.role: f.target for f in upload_plan.files(entry, folder, **kwargs)}


@pytest.fixture
def offline(signed_in, webdav, tree, monkeypatch):  # noqa: F811
    """Everything of the signed-in account with the videos of `tree`,
    uploads set up and allowed, no waiting between looks."""
    monkeypatch.setattr(uploads.download_network, "metered", lambda: False)
    monkeypatch.setattr(after_upload, "LOOKS", (0, 1, 1, 1))
    account = signed_in.account
    account.video_folders, account.video_default_on = [str(tree)], False
    account.upload_url, account.upload_libraries = webdav.url, dict(LIBRARIES)
    found = Offline(signed_in)
    found.start()
    run_until(lambda: found.videos_matched and found.videos.has_videos())
    yield found
    found.close()


def film(offline, name):
    return next(i for i, m in offline.videos.movies.items() if m["Name"] == name)


def add(offline, ids):
    answers = []
    offline.uploads.add(ids, answers.append)
    run_until(lambda: answers)
    return answers[0]


# --- names on the server -----------------------------------------------------


def test_a_film_is_named_as_jellyfin_expects_with_its_nfo_and_subtitles(tree):  # noqa: F811
    heat = entries(tree)["Heat", None]
    assert targets(heat, "media/films") == {
        "nfo": "media/films/Heat (1995)/Heat (1995).nfo",
        "sub0": "media/films/Heat (1995)/Heat (1995).eng.srt",
        "sub1": "media/films/Heat (1995)/Heat (1995).ger.forced.srt",
        "video": "media/films/Heat (1995)/Heat (1995).mkv"}
    # The video goes last: a scan that sees it sees its .nfo.
    assert upload_plan.files(heat, "x")[-1].role == upload_plan.VIDEO
    # A scene style name becomes a readable one; "" is the upload folder.
    assert targets(entries(tree)["Alien", None], "") == {
        "video": "Alien (1979)/Alien (1979).mkv"}


def test_a_subtitle_without_a_language_keeps_the_name_of_the_video(tree):  # noqa: F811
    (tree / "Movies/Alien.1979.1080p.BluRay.x264.srt").write_bytes(b"1")
    assert targets(entries(tree)["Alien", None], "m") == {
        "sub0": "m/Alien (1979)/Alien (1979).srt",
        "video": "m/Alien (1979)/Alien (1979).mkv"}


def test_an_episode_goes_into_its_season_and_the_folder_the_server_has(tree):  # noqa: F811
    tide = entries(tree)["The Tide", 2]
    stem = "Season 01/Harbour Tales S01E02 The Tide"
    assert targets(tide, "shows") == {
        "series-nfo": "shows/Harbour Tales (2022)/tvshow.nfo",
        "nfo": f"shows/Harbour Tales (2022)/{stem}.nfo",
        "video": f"shows/Harbour Tales (2022)/{stem}.mkv"}
    there = targets(tide, "shows", series_folder="Harbour.Tales")
    assert there["video"] == f"shows/Harbour.Tales/{stem}.mkv"
    assert there["series-nfo"] == "shows/Harbour.Tales/tvshow.nfo"
    # Without a title the name ends with the number.
    untitled = next(e for e in entries(tree).values() if e.get("season") == 2)
    assert targets(untitled, "shows")["video"].endswith("Harbour Tales S02E01.mkv")


def test_an_entry_of_an_older_index_has_no_nfo_yet(tree):  # noqa: F811
    old = {k: v for k, v in entries(tree)["The Tide", 2].items()
           if k not in ("nfo", "series_nfo")}
    assert set(targets(old, "shows")) == {"video"}


@pytest.mark.parametrize("text, folder", [
    ("movies", "movies"), (" /media/films/ ", "media/films"), ("", ""), ("/", "")])
def test_the_library_folder_as_typed(text, folder):
    assert upload_plan.clean_folder(text) == folder


@pytest.mark.parametrize("text", ["..", "a/../../b", "a//b", "./a"])
def test_a_folder_outside_the_upload_folder_is_refused(text):
    with pytest.raises(UploadError):
        upload_plan.clean_folder(text)


# --- matching what was uploaded -------------------------------------------------


def test_an_uploaded_video_matches_by_its_path_when_the_names_differ():
    entry = {"id": "l", "kind": "movie", "title": "Der Pate", "year": 0}
    server = [{"Id": "a", "Name": "The Godfather", "ProductionYear": 1972,
               "Path": "/srv/media/movies/Der Pate/Der Pate.mkv"},
              {"Id": "b", "Name": "Other", "Path": "/srv/media/movies/Other/Other.mkv"}]
    path = {"l": "Der Pate/Der Pate.mkv"}
    assert matching.movies([entry], server) == {}
    assert matching.movies([entry], server, path)["l"]["Id"] == "a"
    windows = [{**server[0], "Path": "D:\\Films\\Der Pate\\Der Pate.mkv"}]
    assert matching.movies([entry], windows, path)["l"]["Id"] == "a"
    # Two libraries with such a file: no guess.
    twice = [server[0], {**server[0], "Id": "c", "Path": "/srv/4k/Der Pate/Der Pate.mkv"}]
    assert matching.movies([entry], twice, path) == {}


def test_an_uploaded_series_matches_by_its_folder():
    entry = {"id": "l", "kind": "episode", "series": "Hafen", "season": 1, "number": 1}
    server = [{"Id": "s", "Name": "Harbour Tales", "Path": "/srv/shows/Hafen (2022)"}]
    path = {"l": "Hafen (2022)/Season 01/Hafen S01E01.mkv"}
    assert matching.series([entry], server) == {}
    assert matching.series([entry], server, path)["Hafen"]["Id"] == "s"
    assert matching.folder_name(server[0]) == "Hafen (2022)"
    assert matching.folder_name({"Id": "x"}) == ""


# --- the queue ----------------------------------------------------------------


def test_a_film_is_uploaded_and_its_state_handed_over(offline, demo, webdav):
    heat = film(offline, "Heat")
    offline.videos.note(heat, {"PlaybackPositionTicks": 600_000_0000, "IsFavorite": True,
                               "LastPlayedDate": "2026-12-20T20:00:00.000000Z"})
    names = []
    offline.uploads.connect("finished", lambda _u, found: names.append(found))
    assert offline.uploads.state(heat) == (uploads.NONE, 0)
    assert add(offline, [heat]) is None
    run_until(lambda: names)
    assert names == [["Heat"]]
    assert sorted(p.name for p in (webdav.root / "movies/Heat (1995)").iterdir()) == [
        "Heat (1995).eng.srt", "Heat (1995).ger.forced.srt", "Heat (1995).mkv",
        "Heat (1995).nfo"]
    assert offline.uploads.state(heat)[0] == uploads.UPLOADED
    run_until(lambda: demo.scans == 1)
    # The scan has found it: the state goes to the server.
    library = next(i for i in demo.library["items"] if i.get("CollectionType") == "movies")
    item = {"Id": "abc123", "Type": "Movie", "Name": "Heat", "ProductionYear": 1995,
            "ParentId": library["Id"], "UserData": {}, "MediaType": "Video",
            "Path": "/srv/media/movies/Heat (1995)/Heat (1995).mkv"}
    demo.library["items"].append(item)
    demo.items["abc123"] = item
    run_until(lambda: offline.videos.matched(heat))
    assert offline.uploads.state(heat)[0] == uploads.ON_SERVER
    assert item["UserData"]["PlaybackPositionTicks"] == 600_000_0000
    assert item["UserData"]["IsFavorite"]
    assert heat not in offline.videos.state
    # The file on the phone stays and plays for the server's film.
    assert offline.videos.path("abc123").name == "Heat (1995).mkv"


def test_a_series_is_one_batch_with_one_scan(offline, demo, webdav):
    series = next(s for s in offline.videos.series_items.values() if s["Name"] == "Loose Show")
    harbour = next(s for s in offline.videos.series_items.values()
                   if s["Name"] == "Harbour Tales")
    batches = []
    offline.uploads.connect("finished", lambda _u, found: batches.append(found))
    ids = [i for s in (series, harbour) for i in offline.uploads.ids(s["Id"])
           if offline.uploads.state(i)[0] == uploads.NONE]
    offline.uploads.uploader.set_allowed(False)
    assert add(offline, ids) is None
    assert offline.uploads.summary(ids)[0] == uploads.WAITING
    offline.uploads.uploader.set_allowed(True)
    run_until(lambda: batches)
    assert len(batches) == 1 and len(batches[0]) == len(ids)
    run_until(lambda: demo.scans)
    assert demo.scans == 1
    assert (webdav.root / "shows/Loose Show/Season 03/Loose Show S03E04.mkv").is_file()


@pytest.fixture
def quiet_hill(tree):  # noqa: F811
    """A series the server does not have: three episodes, one .nfo of
    the series. Named before `offline`, which scans."""
    show = tree / "Shows/Quiet Hill (2020)"
    (show / "Season 01").mkdir(parents=True)
    (show / "tvshow.nfo").write_text(
        "<tvshow><title>Quiet Hill</title><year>2020</year></tvshow>")
    for n in (1, 2, 3):
        (show / f"Season 01/Quiet Hill S01E0{n}.mkv").write_bytes(b"video")


def test_a_series_is_queued_with_one_write(quiet_hill, offline, queue_writes):
    series = next(s for s in offline.videos.series_items.values() if s["Name"] == "Quiet Hill")
    ids = offline.uploads.ids(series["Id"])
    offline.uploads.uploader.set_allowed(False)
    saves, save = [], offline.uploads._save
    offline.uploads._save = lambda: saves.append(1) or save()
    assert add(offline, ids) is None
    # The series' own .nfo belongs to all of them and is sent once.
    folder = "shows/Quiet Hill (2020)"
    assert [job.target for job in offline.uploads.uploader.jobs()] == [
        f"{folder}/tvshow.nfo",
        *(f"{folder}/Season 01/Quiet Hill S01E0{n}.mkv" for n in (1, 2, 3))]
    assert set(offline.uploads.jobs()) == set(ids)
    assert len(queue_writes) == 1 and len(saves) == 1


def test_a_missing_library_folder_uploads_nothing(offline, webdav):
    offline.conn.account.upload_libraries["movies"] = {
        "id": "m", "name": "Movies", "folder": "filme"}
    error = add(offline, [film(offline, "Heat")])
    assert isinstance(error, uploads.FolderMissing) and "“filme”" in str(error)
    assert not offline.uploads.jobs() and not (webdav.root / "filme").exists()
    assert offline.uploads.state(film(offline, "Heat")) == (uploads.NONE, 0)


def test_choosing_a_library_keeps_only_a_folder_that_is_there(offline):
    answers = []
    library = {"Id": "x", "Name": "Filme"}
    offline.uploads.set_library("movies", library, "nowhere", answers.append)
    run_until(lambda: len(answers) == 1)
    assert isinstance(answers[0], uploads.FolderMissing)
    assert offline.uploads.library("movies") == LIBRARIES["movies"]
    offline.uploads.set_library("movies", library, "shows", answers.append)
    run_until(lambda: len(answers) == 2)
    assert answers[1] is None
    assert offline.uploads.library("movies") == {"id": "x", "name": "Filme", "folder": "shows"}


def test_another_file_on_the_server_is_never_replaced(offline, webdav):
    heat = film(offline, "Heat")
    folder = webdav.root / "movies/Heat (1995)"
    folder.mkdir()
    (folder / "Heat (1995).mkv").write_bytes(b"another cut")
    (folder / "Heat (1995).nfo").write_bytes(b"the server's own")
    assert add(offline, [heat]) is None
    # The server's own .nfo is no reason to complain: only the video is.
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.STOPPED)
    assert offline.uploads.problem(heat) == "Heat (1995).mkv is on the server already"
    run_until(lambda: [j.id for j in offline.uploads.uploader.jobs()] == [f"{heat}|video"])
    assert (folder / "Heat (1995).mkv").read_bytes() == b"another cut"
    assert (folder / "Heat (1995).nfo").read_bytes() == b"the server's own"
    # Out of the way, Try Again sends it.
    (folder / "Heat (1995).mkv").unlink()
    offline.uploads.retry([heat])
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.UPLOADED)


def test_a_stopped_upload_stays_stopped_after_a_restart(offline, webdav):
    """The login read at the start is no change of the upload folder (#181)."""
    heat = film(offline, "Heat")
    folder = webdav.root / "movies/Heat (1995)"
    folder.mkdir()
    (folder / "Heat (1995).mkv").write_bytes(b"another cut")
    assert add(offline, [heat]) is None
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.STOPPED)
    offline.uploads.close()
    sent = len(webdav.requests)
    again = uploads.Uploads(offline.conn, offline.videos)
    again.start()
    try:
        run_until(lambda: again.uploader.allowed)   # the login is read
        GLib.usleep(200_000)
        while GLib.MainContext.default().iteration(False):
            pass
        assert again.state(heat)[0] == uploads.STOPPED
        assert len(webdav.requests) == sent
        # A change in the preferences tries it again.
        (folder / "Heat (1995).mkv").unlink()
        again.configure()
        run_until(lambda: again.state(heat)[0] == uploads.UPLOADED)
    finally:
        again.close()


def test_a_kept_nfo_never_shows_the_upload_as_stopped(offline, webdav):
    """Between the worker's failure and the main loop dropping the job:
    Try Again there found no failed video, and the upload then stopped."""
    heat = film(offline, "Heat")
    folder = webdav.root / "movies/Heat (1995)"
    folder.mkdir()
    (folder / "Heat (1995).nfo").write_bytes(b"the server's own")
    failed, go_on = threading.Event(), threading.Event()
    uploader = offline.uploads.uploader
    tell = uploader.notify

    def hold(job):
        if job is not None and job.state == "failed":
            failed.set()
            go_on.wait(10)
        tell(job)
    uploader.notify = hold
    try:
        assert add(offline, [heat]) is None
        assert failed.wait(10)
        assert uploader.get(f"{heat}|nfo").state == "failed"
        assert offline.uploads.state(heat) == (uploads.WAITING, 0)
        assert offline.uploads.problem(heat) == ""
    finally:
        go_on.set()
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.UPLOADED)
    assert (folder / "Heat (1995).nfo").read_bytes() == b"the server's own"


def test_a_kept_nfo_is_dropped_after_a_restart(offline, webdav):
    """The app was closed before the main loop dropped the job."""
    heat = film(offline, "Heat")
    folder = webdav.root / "movies/Heat (1995)"
    folder.mkdir()
    (folder / "Heat (1995).nfo").write_bytes(b"the server's own")
    done = threading.Event()
    # The main loop never hears of what the worker did.
    offline.uploads.uploader.notify = lambda job: (
        job is not None and job.id == f"{heat}|video" and job.state == "done" and done.set())
    assert add(offline, [heat]) is None
    assert done.wait(10)
    offline.uploads.close()
    again = uploads.Uploads(offline.conn, offline.videos)
    assert [j.id for j in again.uploader.jobs()] == [f"{heat}|nfo"]
    again.start()
    try:
        assert not again.uploader.jobs() and not again.jobs()
    finally:
        again.close()


def test_a_refused_login_waits_and_does_not_sign_out(offline, webdav):
    signed_out = []
    offline.conn.connect("signed-out", lambda *_: signed_out.append(True))
    heat = film(offline, "Heat")
    webdav.auth = basic_auth("me", "secret")
    error = add(offline, [heat])
    assert "refused the user name or password" in uploads.describe(error)
    webdav.auth = None
    offline.uploads.uploader.set_allowed(False)
    assert add(offline, [heat]) is None
    webdav.auth = basic_auth("me", "secret")
    offline.uploads.uploader.set_allowed(True)
    run_until(lambda: "refused the user name" in offline.uploads.blocked())
    # The login entered in the preferences lets the queue go on.
    upload_channel.Credentials(keyring.KEYRING).set("me", "secret")
    offline.uploads.configure()
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.UPLOADED)
    assert not signed_out and offline.conn.signed_in


def test_only_allowed_networks_and_cancel(offline, webdav, monkeypatch):
    heat = film(offline, "Heat")
    monkeypatch.setattr(uploads.download_network, "metered", lambda: True)
    offline.uploads.update_allowed()
    assert not offline.uploads.uploader.allowed
    assert add(offline, [heat]) is None
    assert offline.uploads.state(heat)[0] == uploads.WAITING
    assert list(offline.uploads.jobs()) == [heat]
    offline.uploads.cancel([heat])
    assert offline.uploads.state(heat)[0] == uploads.NONE and not offline.uploads.jobs()
    offline.conn.account.upload_network = "any"
    offline.uploads.update_allowed()
    assert offline.uploads.uploader.allowed
    # No address: uploads are off whatever the network.
    offline.conn.account.upload_url = ""
    offline.uploads.configure()
    assert not offline.uploads.uploader.allowed


def test_looking_for_the_route_again_does_not_restart_an_upload(offline, webdav):
    """A film would start from the first byte with every change of the
    network and every request to the server that timed out."""
    heat = film(offline, "Heat")
    offline.videos.path(heat).write_bytes(b"x" * 300_000)
    webdav.rate = 200_000
    assert add(offline, [heat]) is None

    def sent():
        return [p for method, p, _h in webdav.requests if method == "PUT" and ".mkv" in p]
    run_until(sent)     # the server reads it for more than a second
    answers = []
    offline.conn.resolve(answers.append)
    assert offline.conn.state == "connecting" and offline.uploads.uploader.allowed
    run_until(lambda: answers)
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.UPLOADED)
    assert len(sent()) == 1
    # Without a route in the end, nothing is sent.
    offline.conn._set_state("offline")
    assert not offline.uploads.uploader.allowed


def test_cancel_counts_while_the_server_is_still_asked(offline, webdav):
    heat = film(offline, "Heat")
    offline.uploads.uploader.set_allowed(False)
    answers = []
    offline.uploads.add([heat], answers.append)
    assert offline.uploads.state(heat)[0] == uploads.WAITING
    offline.uploads.cancel([heat])
    assert offline.uploads.state(heat)[0] == uploads.NONE
    run_until(lambda: answers)
    assert answers == [None] and not offline.uploads.jobs()
    assert add(offline, [heat]) is None and list(offline.uploads.jobs()) == [heat]


def test_the_state_of_a_long_series_reads_the_queue_once(offline, monkeypatch):
    """Every read copies the whole queue, and a page asks four times a
    second."""
    reads, jobs = [], offline.uploads.uploader.jobs
    monkeypatch.setattr(offline.uploads.uploader, "jobs", lambda: reads.append(1) or jobs())
    offline.uploads.summary([f"local-{n}" for n in range(100)])
    assert len(reads) == 1


def test_another_server_does_not_get_the_upload_folder_of_the_last(offline, webdav):
    conn = offline.conn
    login = upload_channel.Credentials(keyring.KEYRING)
    login.set("me", "secret")
    answer = {"AccessToken": conn.jellyfin.token,
              "User": {"Id": conn.account.user_id, "Name": "robin"}}
    same = {"Id": conn.account.server_id}

    def sign_in(info):
        done = []
        conn.signed_in_as(answer, info, done.append)
        run_until(lambda: done)
        assert done == [None]
    conn.sign_out(tell_server=False)
    sign_in(same)
    assert conn.account.upload_url == webdav.url and login.get() == ("me", "secret")
    assert conn.account.upload_libraries == LIBRARIES
    conn.sign_out(tell_server=False)
    sign_in({"Id": "another"})
    assert conn.account.upload_url == "" and conn.account.upload_libraries == {}
    assert login.get() == ("", "")


def test_no_administrator_and_what_a_restart_remembers(offline, demo):
    demo.administrator = False
    assert offline.conn.jellyfin.refresh_library() is False
    heat = film(offline, "Heat")
    assert add(offline, [heat]) is None
    run_until(lambda: offline.uploads.state(heat)[0] == uploads.UPLOADED)
    again = uploads.Uploads(offline.conn, offline.videos)
    assert again.state(heat)[0] == uploads.UPLOADED
    assert again.paths() == {heat: "Heat (1995)/Heat (1995).mkv"}
    # A day later it can be sent again, and still matches by its path.
    again.uploaded[heat]["at"] -= uploads.EXPECTED
    assert again.state(heat)[0] == uploads.NONE and heat in again.paths()


@pytest.mark.parametrize("text", ["{", "[]", '{"videos": {"a": 1}}', '{"videos": 3}'])
def test_a_broken_list_of_uploads_starts_empty(offline, text):
    path = offline.uploads.root / "uploaded.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    assert uploads.Uploads(offline.conn, offline.videos).uploaded == {}
    path.write_text(json.dumps({"videos": {"a": {"path": "x/y.mkv", "at": 1}}}))
    assert uploads.Uploads(offline.conn, offline.videos).paths() == {"a": "x/y.mkv"}


# --- the login, which the keyring may keep behind its prompt (#181) -----------


@pytest.fixture
def waiting(signed_in, webdav, tree, prompt, monkeypatch):  # noqa: F811
    """`offline` as the app starts while the keyring prompts, with a login
    the upload folder wants."""
    upload_channel.Credentials(keyring.KEYRING).set("me", "secret")
    webdav.auth = basic_auth("me", "secret")
    monkeypatch.setattr(uploads.download_network, "metered", lambda: False)
    account = signed_in.account
    account.video_folders, account.video_default_on = [str(tree)], False
    account.upload_url, account.upload_libraries = webdav.url, dict(LIBRARIES)
    prompt.ask()
    found = Offline(signed_in)
    found.start()
    run_until(lambda: found.videos_matched and found.videos.has_videos())
    yield found
    found.close()


def test_nothing_is_sent_before_the_keyring_has_answered(waiting, webdav, prompt):
    heat, answers = film(waiting, "Heat"), []
    waiting.uploads.add([heat], answers.append)
    waiting.uploads.set_library("movies", {"Id": "m", "Name": "Movies"}, "movies",
                                answers.append)
    run_until(lambda: prompt.calls)
    GLib.usleep(100_000)
    while GLib.MainContext.default().iteration(False):
        pass
    assert waiting.uploads.state(heat)[0] == uploads.WAITING
    assert upload_actions.status(SimpleNamespace(offline=waiting), heat) == \
        "Waiting for the keyring"
    assert not waiting.uploads.uploader.allowed
    assert not answers and not webdav.requests
    prompt.answered.set()
    run_until(lambda: waiting.uploads.state(heat)[0] == uploads.UPLOADED)
    assert answers == [None, None] and waiting.uploads.blocked() == ""


def test_a_late_login_does_nothing_after_sign_out(waiting, webdav, prompt):
    answers = []
    waiting.uploads.add([film(waiting, "Heat")], answers.append)
    run_until(lambda: prompt.calls)
    waiting.uploads.close()
    prompt.answered.set()
    run_until(lambda: waiting.uploads._login.known)
    GLib.usleep(100_000)
    while GLib.MainContext.default().iteration(False):
        pass
    assert not webdav.requests and not answers
    assert not waiting.uploads.uploader.allowed


def test_the_login_read_last_counts(waiting, webdav, prompt):
    """The preferences save a new one while the first is still read."""
    run_until(lambda: prompt.calls)
    waiting.uploads.configure()
    assert not waiting.uploads.uploader.allowed
    prompt.strict = False       # the preferences' worker is through
    upload_channel.Credentials(keyring.KEYRING).set("you", "new")
    webdav.auth = basic_auth("you", "new")
    prompt.answered.set()
    assert add(waiting, [film(waiting, "Heat")]) is None
    run_until(lambda: waiting.uploads.uploader.allowed)
