"""Downloads against the demo server (docs/downloads.md): the files and
what is asked for, the network condition, quality and the account's
right to download, removal with undo, watching without the server and
the smart rule at work."""
import json

import pytest
from gi.repository import GLib
from phosh_toolkit.route import LOCAL, REMOTE

from conftest import run_until
from ephyra.connection import OFFLINE
from ephyra.demo import TOKEN
from ephyra.offline import outbox, quality
from ephyra.offline.index import Index
from ephyra.offline.manager import READY, NONE
from ephyra.offline.service import Offline

pytestmark = pytest.mark.usefixtures("main_context")

MOVIE = "97ad993bf16905897954eb9e2fcd41cb"        # The Lighthouse Keeper
SERIES = "3005f49a4acf9e2325113a48321293a9"        # Harbour Tales: 2 seasons, 6 + 4
EPISODE = "7cdc6aaa219a0375166473e2c4e46d98"       # S1:E1, watched


@pytest.fixture
def offline(signed_in):
    service = Offline(signed_in)
    service.downloads.update_allowed = lambda: None
    service.downloads.downloader.set_allowed(True)
    service.start()
    service.downloads.downloader.set_allowed(True)
    yield service
    service.close()


def item(demo, item_id):
    return demo.items[item_id]


def wait_ready(service, item_id, timeout=20):
    run_until(lambda: service.downloads.state(item_id)[0] == READY, timeout)


def test_a_movie_downloads_with_the_token_as_header_and_plays_from_disk(offline, demo):
    downloads = offline.downloads
    downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    path = offline.index.playable(MOVIE)
    assert path.read_bytes() == demo.media
    # The original file through the download endpoint, no token in a URL.
    requests = [(p, h) for _m, p, h in demo.requests if p.endswith("/Download")]
    assert requests and f'Token="{TOKEN}"' in requests[0][1]["Authorization"]
    assert all("api_key" not in str(p).lower() for p, _ in requests)
    # The poster and backdrop come too, and the pages know the item.
    run_until(lambda: offline.index.get(MOVIE).complete)
    assert offline.index.local_image(MOVIE, "Primary").read_bytes().startswith(b"\xff\xd8")
    assert offline.catalog.item(MOVIE)["Name"] == "The Lighthouse Keeper"
    # The index is on disk with the same owner-only rules as the account.
    assert json.loads((downloads.root / "index.json").read_text())["records"][0]["id"] == MOVIE


def test_download_changes_arrive_while_frames_are_slow(offline, slow_frames,
                                                       monkeypatch):
    # The engine's worker threads hand over at default priority; as an idle
    # source the change never arrived while a spinner kept redrawing (#21).
    jobs = []
    monkeypatch.setattr(offline.downloads, "_on_job",
                        lambda job: jobs.append(job) or GLib.SOURCE_REMOVE)
    offline.downloads._from_worker("job")
    run_until(lambda: jobs, timeout=3)


def test_nothing_is_fetched_while_the_network_condition_is_not_met(signed_in, demo):
    service = Offline(signed_in)
    downloads = service.downloads
    signed_in.account.download_network = "home"       # only the local address
    service.start()
    assert signed_in.state == REMOTE and not downloads.downloader.allowed
    downloads.add(item(demo, MOVIE))
    run_until(lambda: downloads.index.get(MOVIE) is not None)
    run_until(lambda: len(downloads.downloader.jobs()) > 0)
    GLib.usleep(300_000)
    assert downloads.state(MOVIE)[0] != READY
    assert not [r for r in demo.downloads if r[0].endswith("/Download")]
    # Any Wi-Fi lets it run; so does the home route for "home".
    signed_in.account.download_network = "any"
    downloads.update_allowed()
    wait_ready(service, MOVIE)
    service.close()


def test_a_converted_copy_is_a_stream_and_its_encoder_is_stopped(offline, demo):
    offline.conn.account.download_quality = "720p"
    offline.downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    path, query, _range = next(r for r in demo.downloads if "stream.mp4" in r[0])
    assert query["videocodec"] == "h264" and query["maxheight"] == "720"
    assert offline.index.get(MOVIE).quality == "720p"
    assert offline.index.playable(MOVIE).read_bytes() == demo.converted
    run_until(lambda: demo.stopped_encodings)
    assert demo.stopped_encodings[0][1].startswith("dl-")


def test_without_the_right_to_download_originals_a_converted_copy_is_used_and_said_once(offline, demo):
    demo.can_download = False
    messages = []
    offline.downloads.connect("message", lambda _d, text: messages.append(text))
    offline.downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    assert offline.index.get(MOVIE).quality == quality.FALLBACK
    assert not [r for r in demo.downloads if r[0].endswith("/Download")]
    assert len(messages) == 1 and "720p" in messages[0]
    offline.downloads.add(item(demo, EPISODE))
    wait_ready(offline, EPISODE)
    assert len(messages) == 1


def test_a_manual_download_keeps_what_the_smart_rule_fetched(offline, demo):
    offline.downloads.add(item(demo, EPISODE), smart=True)
    wait_ready(offline, EPISODE)
    assert offline.index.get(EPISODE).smart
    offline.downloads.add(item(demo, EPISODE))
    assert not offline.index.get(EPISODE).smart


def test_removal_is_at_once_and_can_be_taken_back(offline, demo):
    downloads = offline.downloads
    downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    path = offline.index.playable(MOVIE)
    removal = downloads.remove(MOVIE)
    assert downloads.state(MOVIE)[0] == NONE and path.exists()
    downloads.undo(removal)
    assert downloads.state(MOVIE)[0] == READY
    downloads.commit(downloads.remove(MOVIE))
    assert not path.exists() and not downloads.has_downloads()


def test_a_download_again_before_the_removal_is_final_keeps_its_metadata(offline, demo):
    downloads = offline.downloads
    downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    removal = downloads.remove(MOVIE)
    downloads.add(item(demo, MOVIE))
    run_until(lambda: MOVIE in offline.index)
    # The Undo toast goes: the first removal becomes final.
    downloads.commit(removal)
    wait_ready(offline, MOVIE)
    # After a restart the pages still know it.
    assert Index(downloads.root).item(MOVIE)["Name"] == "The Lighthouse Keeper"


def test_a_cancelled_converted_download_stops_its_encoder(offline, demo):
    downloads = offline.downloads
    downloads.downloader.set_allowed(False)
    offline.conn.account.download_quality = "720p"
    downloads.add(item(demo, MOVIE))
    run_until(lambda: MOVIE in downloads.media_jobs())
    downloads.cancel(MOVIE)
    assert downloads.state(MOVIE)[0] == NONE
    run_until(lambda: demo.stopped_encodings)
    assert demo.stopped_encodings[0][1].startswith("dl-")


def test_a_smart_download_cancelled_by_hand_is_not_fetched_again(offline, demo):
    downloads = offline.downloads
    downloads.downloader.set_allowed(False)
    downloads.add(item(demo, EPISODE), smart=True)
    run_until(lambda: EPISODE in downloads.media_jobs())
    downloads.cancel(EPISODE)
    series_id = demo.items[EPISODE]["SeriesId"]
    assert EPISODE in offline.index.series[series_id]["skip"]


def test_each_account_has_its_own_downloads(signed_in):
    from dataclasses import replace

    from ephyra.offline.manager import downloads_root
    account = signed_in.account
    other = replace(account, user_id="someone-else")
    assert downloads_root(account) != downloads_root(other)
    assert downloads_root(account).parent == downloads_root(other).parent


def test_remove_all_with_undo(offline, demo):
    downloads = offline.downloads
    for item_id in (MOVIE, EPISODE):
        downloads.add(item(demo, item_id))
        wait_ready(offline, item_id)
    removals = downloads.remove_all()
    assert len(removals) == 2 and not downloads.has_downloads()
    for removal in removals:
        downloads.undo(removal)
    assert downloads.has_downloads()
    assert downloads.used() > 0


def test_a_restart_goes_on_with_unfinished_downloads(signed_in, demo):
    first = Offline(signed_in)
    first.downloads.add(item(demo, MOVIE))
    run_until(lambda: first.index.get(MOVIE) is not None)
    first.close()
    second = Offline(signed_in)
    second.start()
    second.downloads.downloader.set_allowed(True)
    wait_ready(second, MOVIE)
    second.close()


def test_a_download_writes_each_queue_file_once(offline, demo, queue_writes):
    downloads = offline.downloads
    downloads.downloader.set_allowed(False)
    demo.media_streams = [
        {"Type": "Subtitle", "Index": n, "Language": language, "IsTextSubtitleStream": True}
        for n, language in ((8, "eng"), (9, "ger"))]
    downloads.add(item(demo, MOVIE))
    run_until(lambda: MOVIE in downloads.media_jobs())
    # The video with its subtitles, and its pictures.
    assert len(downloads.downloader.media.jobs()) == 3
    assert len(downloads.downloader.images.jobs()) > 1
    assert sorted(queue_writes) == ["queue-images.json", "queue.json"]


def test_a_season_queued_again_writes_each_queue_file_once(signed_in, demo, queue_writes):
    """After a restart without the queue files: the index says what is
    still to come."""
    season = [i for i in demo.items.values() if i.get("Type") == "Episode"
              and i.get("SeriesId") == SERIES and i.get("ParentIndexNumber") == 1]
    first = Offline(signed_in)      # not started: nothing is fetched
    for episode in season:
        first.downloads.add(episode)
    run_until(lambda: len(first.downloads.media_jobs()) == len(season))
    before = [(j.id, j.target) for j in first.downloads.downloader.jobs()]
    first.close()
    for name in ("queue.json", "queue-images.json"):
        (first.downloads.root / name).unlink()
    queue_writes.clear()
    second = Offline(signed_in)
    assert len(season) == 6
    assert [(j.id, j.target) for j in second.downloads.downloader.jobs()] == before
    assert sorted(queue_writes) == ["queue-images.json", "queue.json"]
    second.close()


def test_watching_offline_is_sent_when_the_route_is_back(offline, demo):
    downloads = offline.downloads
    downloads.add(item(demo, EPISODE))
    wait_ready(offline, EPISODE)
    conn = offline.conn
    # The server cannot be reached: the result waits in the outbox, and
    # the local copy of the user data shows it at once.
    conn.state = OFFLINE
    assert offline.offline
    offline.watching.stopped(EPISODE, 1200, 2580)
    entry = downloads.outbox.entries[EPISODE]
    assert entry["kind"] == outbox.POSITION and entry["ticks"] == 12_000_000_000
    assert offline.index.item(EPISODE)["UserData"]["PlaybackPositionTicks"] == 12_000_000_000
    offline.watching.mark(EPISODE, True)
    assert downloads.outbox.entries[EPISODE]["kind"] == outbox.PLAYED
    when = downloads.outbox.entries[EPISODE]["at"]
    conn.state = LOCAL
    done = []
    offline.watching.send(lambda: done.append(True))
    run_until(lambda: done)
    assert ("POST Played", EPISODE, when) in demo.user_data_calls
    assert len(downloads.outbox) == 0


def test_watching_a_watched_episode_again_offline_keeps_it_watched(offline, demo):
    downloads = offline.downloads
    downloads.add(item(demo, EPISODE))
    wait_ready(offline, EPISODE)
    conn = offline.conn
    conn.state = OFFLINE
    offline.watching.stopped(EPISODE, 1200, 2580)
    shown = offline.index.item(EPISODE)["UserData"]
    assert shown["Played"] is True and shown["PlaybackPositionTicks"] == 12_000_000_000
    # A page loaded before the outbox was sent does not undo it.
    conn.state = LOCAL
    offline.watching.learn([{"Id": EPISODE,
                             "UserData": {"Played": False, "PlaybackPositionTicks": 0}}])
    assert offline.index.item(EPISODE)["UserData"]["PlaybackPositionTicks"] == 12_000_000_000
    done = []
    offline.watching.send(lambda: done.append(True))
    run_until(lambda: done)
    posted = [p for kind, i, p in demo.user_data_calls if kind == "POST UserData" and i == EPISODE]
    assert posted and "Played" not in posted[-1]
    assert demo.items[EPISODE]["UserData"]["Played"] is True


def test_try_again_runs_every_file_of_the_download(offline, demo):
    downloads = offline.downloads
    downloads.downloader.set_allowed(False)
    downloads.add(item(demo, MOVIE))
    run_until(lambda: offline.index.get(MOVIE) is not None)
    record = offline.index.get(MOVIE)
    assert len(record.files) > 1
    assert {j.target for j in downloads.downloader.jobs()
            if j.id in downloads.job_ids(MOVIE)} == set(record.files)


def test_smart_downloads_keep_the_next_episodes_and_delete_the_watched_ones(offline, demo):
    smart = offline.smart
    # Seen up to episode 3 on the server: the next three are wanted.
    smart.set_series(SERIES, on=True, count=3)
    run_until(lambda: len(offline.index.records) == 3, 20)
    ids = [r.id for r in offline.index.episodes(SERIES)]
    assert [offline.index.get(i).number for i in ids] == [4, 5, 6]
    assert all(offline.index.get(i).smart for i in ids)
    for episode_id in ids:
        wait_ready(offline, episode_id)
    run_until(lambda: smart.kept(SERIES) == (3, 3))
    # Watching the first one elsewhere moves the window on, and the
    # watched one goes after the delay (it is not the last one).
    demo.items[ids[0]]["UserData"]["Played"] = True
    offline.conn.account.smart_delete = "now"
    smart.run()
    run_until(lambda: ids[0] not in offline.index.records
              and len(offline.index.records) == 3, 20)
    assert [offline.index.get(i).number for i in
            [r.id for r in offline.index.episodes(SERIES)]] == [5, 6, 1]
    # Deleting an automatic download by hand keeps it away.
    nxt = offline.index.episodes(SERIES)[0].id
    offline.downloads.commit(offline.downloads.remove(nxt))
    smart.run()
    run_until(lambda: len(offline.index.records) == 3, 20)
    assert nxt not in offline.index.records


def test_the_local_files_are_those_the_player_gets(offline, demo):
    from ephyra.offline.local import stream_for
    offline.downloads.add(item(demo, MOVIE))
    wait_ready(offline, MOVIE)
    stream = stream_for(offline.downloads, item(demo, MOVIE))
    assert stream.uri.startswith("file://") and stream.local
    assert stream.method == "DirectPlay" and stream.subtitle_path is None
    assert stream_for(offline.downloads, item(demo, EPISODE)) is None


def test_a_download_request_gets_the_cancellable_of_the_engine(offline, demo):
    from types import SimpleNamespace
    from gi.repository import Gio
    from ephyra.offline import plan
    seen = []
    jellyfin = offline.downloads.conn.jellyfin
    real = jellyfin.http.open
    jellyfin.http.open = lambda *a, **kw: seen.append(kw.get("cancellable")) or real(*a, **kw)
    cancellable = Gio.Cancellable()
    job = SimpleNamespace(id=plan.job_id(plan.MEDIA, MOVIE))
    offline.downloads._open_request(job, {}, cancellable)[2].close()
    assert seen == [cancellable]
