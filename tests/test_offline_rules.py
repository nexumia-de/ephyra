"""The parts of the offline mode that need no server: what to request
for a download, the quality presets, the smart downloads rule, the
outbox and its conflict rule, the index on disk and the local
catalog (docs/downloads.md)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from phosh_toolkit import download_fetch
from phosh_toolkit.http import NETWORK, SERVER, HttpError

from ephyra.offline import outbox, plan, quality, smart
from ephyra.offline.catalog import Catalog
from ephyra.offline.index import Index, Record

SERIES, SEASON = "5e" * 16, "5a" * 16


def episode(n, season=1, played=False, **extra):
    return {"Id": f"{season}{n:02d}".ljust(32, "e"), "Type": "Episode",
            "SeriesId": SERIES, "SeasonId": SEASON + str(season),
            "ParentIndexNumber": season, "IndexNumber": n, "Name": f"E{n}",
            "UserData": {"Played": played}, **extra}


# --- what to request --------------------------------------------------------

def item(**extra):
    return {"Id": "a" * 32, "Type": "Movie", "RunTimeTicks": 36_000_000_000,
            "ImageTags": {"Primary": "p1"}, "BackdropImageTags": ["b1"],
            "MediaSources": [{"Id": "a" * 32, "Container": "mkv,webm", "Size": 1234,
                              "MediaStreams": [
                                  {"Index": 0, "Type": "Video"},
                                  {"Index": 2, "Type": "Subtitle", "Codec": "subrip",
                                   "IsTextSubtitleStream": True},
                                  {"Index": 3, "Type": "Subtitle", "Codec": "PGSSUB",
                                   "IsTextSubtitleStream": False}]}], **extra}


def test_the_original_is_the_download_endpoint_with_its_size():
    media, *rest = plan.files(item(), quality.ORIGINAL)
    job, target, size, estimate, resumable, kind = media
    assert plan.path(job) == f"/Items/{'a' * 32}/Download"
    assert size == 1234 and estimate is None and resumable
    assert target.endswith(".mkv") and target.startswith("items/")
    # A text subtitle and the images; picture subtitles can't be had as SRT.
    kinds = [k for *_, k in rest]
    assert kinds.count(plan.SUBTITLE) == 1 and kinds.count(plan.IMAGE) == 2
    sub = next(r for r in rest if r[-1] == plan.SUBTITLE)
    assert plan.path(sub[0]) == f"/Videos/{'a' * 32}/{'a' * 32}/Subtitles/2/0/Stream.srt"


def test_a_converted_download_is_a_live_stream_without_size():
    job, target, size, estimate, resumable, _ = plan.files(item(), "720p")[0]
    assert size is None and not resumable and target.endswith(".mp4")
    assert estimate == quality.estimate("720p", 36_000_000_000) > 1_000_000_000
    path = plan.path(job, "dev")
    assert path.startswith(f"/Videos/{'a' * 32}/stream.mp4?")
    for part in ("videoBitRate=4000000", "maxHeight=720", "deviceId=dev",
                 "videoCodec=h264", "audioCodec=aac"):
        assert part in path
    # The server's encoder can be stopped by this session id.
    assert plan.play_session(job) in path
    assert plan.is_converted(job) and not plan.is_converted(
        plan.files(item(), quality.ORIGINAL)[0][0])


def test_episodes_also_get_the_series_images():
    found = plan.images(episode(1, ImageTags={"Primary": "e1"},
                                SeriesPrimaryImageTag="s1",
                                ParentBackdropItemId=SERIES,
                                ParentBackdropImageTags=["sb"]))
    owners = {(plan.parse(j)[1], plan.parse(j)[2][0]) for j, *_ in found}
    assert (SERIES, "Primary") in owners and (SERIES, "Backdrop") in owners
    # The same image of two episodes is one file.
    again = plan.images(episode(2, ImageTags={"Primary": "e2"},
                                SeriesPrimaryImageTag="s1"))
    assert {t for _, t, *_ in found} & {t for _, t, *_ in again}


def test_quality_presets_and_the_fallback():
    assert quality.effective("original", True) == "original"
    assert quality.effective("original", False) == quality.FALLBACK == "720p"
    assert quality.effective("1080p", False) == "1080p"
    assert quality.effective("nonsense", True) == quality.ORIGINAL
    assert quality.label("720p") == "720p · 4 Mbit/s"
    assert quality.size_per_hour("720p") == "about 1.9 GB per hour"
    assert quality.per_hour("original") is None


def test_server_names_never_choose_a_path():
    assert plan.item_dir("../../x").startswith("items/")
    assert ".." not in plan.media_target("../../x", "mkv")
    assert ".." not in plan.media_target("x", "../evil")


# --- the smart rule ---------------------------------------------------------

def series(played_up_to=0, seasons=(3, 3)):
    out = []
    for season, count in enumerate(seasons, 1):
        out += [episode(n, season, played=(season, n) <= (1, played_up_to))
                for n in range(1, count + 1)]
    return out


def ids(*numbers, season=1):
    return [episode(n, season)["Id"] for n in numbers]


def test_the_wanted_set_crosses_the_season_boundary():
    episodes = series(played_up_to=2)
    assert smart.wanted(episodes, None, 3) == ids(3) + ids(1, 2, season=2)
    # The server's Next Up wins when it is in the list.
    assert smart.wanted(episodes, ids(2)[0], 2) == ids(2, 3)
    # A series seen to its end wants nothing.
    assert smart.wanted(series(played_up_to=3)[:3], None, 3) == []


def test_specials_are_not_wanted():
    special = episode(1, season=0)
    assert smart.wanted([special] + series(), None, 2) == ids(1, 2)


def have(**kw):
    return smart.Downloaded(**{"smart": True, "complete": True, "played": False,
                               "watched_at": 0, **kw})


def test_download_what_is_wanted_and_missing_and_nothing_else():
    episodes = series(played_up_to=1)
    got = {ids(2)[0]: have()}
    decision = smart.decide(episodes, got, None, 3, "1d", now=1000)
    assert decision.download == ids(3) + ids(1, season=2)
    assert decision.delete == []


def test_skipped_episodes_are_not_downloaded_again_and_the_window_goes_on():
    decision = smart.decide(series(), {}, None, 2, "1d", 1000, skip=ids(1))
    assert decision.download == ids(2, 3)


def test_no_room_downloads_nothing_but_still_deletes():
    got = {ids(1)[0]: have(played=True, watched_at=0.5), ids(2)[0]: have()}
    decision = smart.decide(series(played_up_to=1), got, None, 3, "now", 1000,
                            room=False)
    assert decision.download == [] and decision.delete == ids(1)


@pytest.mark.parametrize("delete_after, hours, deleted", [
    ("never", 1000, False), ("now", 0, True), ("1d", 23, False),
    ("1d", 25, True), ("7d", 24 * 6, False), ("7d", 24 * 8, True)])
def test_watched_smart_downloads_go_after_the_delay(delete_after, hours, deleted):
    episodes = series(played_up_to=2)
    # Episode 3 stays so that 1 and 2 are not the last finished download.
    got = {ids(1)[0]: have(played=True, watched_at=1000),
           ids(3)[0]: have()}
    decision = smart.decide(episodes, got, None, 3, delete_after,
                            now=1000 + hours * 3600)
    assert (ids(1)[0] in decision.delete) is deleted


def test_the_last_downloaded_episode_stays_and_manual_ones_never_go():
    episodes = series(played_up_to=3)
    only = {ids(3)[0]: have(played=True, watched_at=1)}
    assert smart.decide(episodes, only, None, 3, "now", 10**9).delete == []
    # Once a newer one is finished it may go.
    newer = dict(only, **{ids(1, season=2)[0]: have()})
    assert smart.decide(episodes, newer, None, 3, "now", 10**9).delete == ids(3)
    # An unfinished newer one does not count yet.
    waiting = dict(only, **{ids(1, season=2)[0]: have(complete=False)})
    assert smart.decide(episodes, waiting, None, 3, "now", 10**9).delete == []
    manual = {ids(1)[0]: have(smart=False, played=True, watched_at=1),
              ids(2)[0]: have()}
    assert smart.decide(series(played_up_to=1), manual, None, 3, "now",
                        10**9).delete == []


def test_skipping_ahead_removes_what_is_no_longer_wanted():
    # The user watched on elsewhere to episode 4 of 6: the unwatched
    # smart downloads before it are no longer wanted.
    episodes = series(played_up_to=3) 
    episodes[3]["UserData"]["Played"] = True
    got = {ids(1)[0]: have(), ids(2)[0]: have(played=True, watched_at=1),
           ids(2, season=2)[0]: have()}
    decision = smart.decide(episodes, got, None, 3, "never", 10**9)
    assert ids(1)[0] in decision.delete and ids(2, season=2)[0] not in decision.delete
    assert ids(2)[0] not in decision.delete        # never: watched ones stay


# --- the outbox -------------------------------------------------------------

def test_watching_counts_as_played_from_90_percent_or_at_the_end():
    assert outbox.outcome(95, 100) == (True, 0)
    assert outbox.outcome(10, 100, ended=True) == (True, 0)
    assert outbox.outcome(50, 100) == (False, 500_000_000)
    assert outbox.outcome(2, 100) == (False, 0)      # the first 5 %


def test_server_dates_with_seven_digits_parse():
    parsed = outbox.parse_date("2026-11-30T12:00:00.1234567Z")
    assert parsed == datetime(2026, 11, 30, 12, 0, 0, 123456, timezone.utc)
    assert outbox.parse_date("2026-11-30T12:00:00.1234567+02:00") == \
        datetime(2026, 11, 30, 10, 0, 0, 123456, timezone.utc)
    assert outbox.parse_date("") is None and outbox.parse_date("nonsense") is None


class FakeJellyfin:
    def __init__(self, data=None, fail=None):
        self.data, self.calls, self.fail = data or {}, [], fail or {}

    def user_data(self, item_id):
        self.calls.append(("get", item_id))
        error = self.fail.get(("get", item_id))
        if error:
            raise error
        return self.data.get(item_id, {})

    def set_played(self, item_id, played, date=None):
        self.calls.append(("played" if played else "unplayed", item_id, date))
        return {"Played": played}

    def set_position(self, item_id, ticks, date):
        self.calls.append(("position", item_id, ticks, date))
        return {"PlaybackPositionTicks": ticks}


def test_the_outbox_keeps_the_newest_entry_per_item_and_sends_oldest_first(tmp_path):
    box = outbox.Outbox(tmp_path / "o.json")
    t0 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    box.record("b", outbox.POSITION, 100, t0 + timedelta(minutes=5))
    box.record("a", outbox.POSITION, 50, t0)
    box.record("b", outbox.PLAYED, 0, t0 + timedelta(minutes=9))
    assert len(box) == 2
    # It survives a restart.
    box = outbox.Outbox(tmp_path / "o.json")
    server, told = FakeJellyfin(), []
    assert outbox.send_all(box, server, lambda i, d: told.append(i)) == 2
    assert [c[:2] for c in server.calls if c[0] != "get"] == [("position", "a"), ("played", "b")]
    # The watched date is when it happened, not now.
    assert ("played", "b", "2026-12-01T20:09:00.000000Z") in server.calls
    assert len(box) == 0 and told == ["a", "b"]
    assert not (tmp_path / "o.json").read_text().count('"a"')


def test_newer_on_the_server_wins(tmp_path):
    box = outbox.Outbox(tmp_path / "o.json")
    t0 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    box.record("a", outbox.POSITION, 50, t0)
    box.record("b", outbox.POSITION, 50, t0 + timedelta(seconds=1))
    server = FakeJellyfin({"a": {"LastPlayedDate": "2026-12-01T21:00:00.0000000Z"},
                           "b": {"LastPlayedDate": "2026-12-01T19:00:00.0000000Z"}})
    outbox.send_all(box, server)
    sent = [c[1] for c in server.calls if c[0] == "position"]
    assert sent == ["b"] and len(box) == 0


def test_a_failed_send_keeps_the_entry_and_stops_the_run(tmp_path):
    box = outbox.Outbox(tmp_path / "o.json")
    t0 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    for n, name in enumerate("abc"):
        box.record(name, outbox.PLAYED, 0, t0 + timedelta(minutes=n))
    server = FakeJellyfin(fail={("get", "b"): HttpError(NETWORK, "gone")})
    assert outbox.send_all(box, server) == 1
    assert sorted(box.entries) == ["b", "c"]
    # An item the server no longer has, or refuses, is dropped.
    server = FakeJellyfin(fail={("get", "b"): HttpError(SERVER, "no", 404),
                                ("get", "c"): HttpError(SERVER, "no", 403)})
    outbox.send_all(box, server)
    assert len(box) == 0
    # A busy server is tried again later.
    box.record("d", outbox.PLAYED)
    busy = FakeJellyfin(fail={("get", "d"): HttpError(SERVER, "busy", 503)})
    assert outbox.send_all(box, busy) == 0 and len(box) == 1


# --- the index and the local pages ------------------------------------------

def record(item_id, files=None, **kw):
    return Record(id=item_id, files=files or {}, **kw)


def downloaded(index, data, **kw):
    """A finished download of `data` with its media file on disk."""
    rel = plan.media_target(data["Id"], "mkv")
    index.path(rel).parent.mkdir(parents=True, exist_ok=True)
    index.path(rel).write_bytes(b"x" * 10)
    rec = Record(id=data["Id"], type=data["Type"], series_id=data.get("SeriesId", ""),
                 season=data.get("ParentIndexNumber") or 0,
                 number=data.get("IndexNumber") or 0, files={rel: plan.MEDIA},
                 done=[rel], user_data=dict(data.get("UserData") or {}), **kw)
    index.add(rec, data, [{"Id": data.get("SeasonId"), "Type": "Season",
                           "Name": f"Season {data.get('ParentIndexNumber')}",
                           "IndexNumber": data.get("ParentIndexNumber"),
                           "SeriesId": SERIES}] if data.get("SeasonId") else [])
    return rec


def test_the_index_survives_a_restart_and_keeps_user_data_apart(tmp_path):
    index = Index(tmp_path)
    data = episode(1, played=True, Overview="text")
    downloaded(index, data)
    again = Index(tmp_path)
    shown = again.item(data["Id"])
    assert shown["Overview"] == "text" and shown["UserData"]["Played"] is True
    again.set_user_data(data["Id"], {"Played": False})
    again.save()
    assert Index(tmp_path).item(data["Id"])["UserData"]["Played"] is False
    assert oct((tmp_path / "index.json").stat().st_mode & 0o777) == "0o600"


def test_a_broken_index_starts_empty_and_is_kept(tmp_path):
    (tmp_path / "index.json").write_text("{nonsense")
    assert len(Index(tmp_path)) == 0 and (tmp_path / "index.bad").exists()
    (tmp_path / "index.json").write_text("[]")
    assert len(Index(tmp_path)) == 0


def test_the_files_of_a_lost_index_are_not_orphans(tmp_path):
    media = downloaded(Index(tmp_path), episode(1)).media
    (tmp_path / "index.json").write_text("{nonsense")
    index = Index(tmp_path)
    index.forget_orphans()
    index.save()
    Index(tmp_path).forget_orphans()       # also at the next start
    assert index.path(media).exists()
    # Remove All Downloads lets the next start clean up.
    index.forget_damage()
    Index(tmp_path).forget_orphans()
    assert not index.path(media).exists()


def test_shared_files_stay_while_another_download_uses_them(tmp_path):
    index = Index(tmp_path)
    one, two = downloaded(index, episode(1)), downloaded(index, episode(2))
    shared = plan.image_target(SERIES, "Primary", "t")
    for rec in (one, two):
        rec.files[shared] = plan.IMAGE
        rec.done.append(shared)
    index.path(shared).parent.mkdir(parents=True, exist_ok=True)
    index.path(shared).write_bytes(b"jpg")
    assert shared not in index.unreferenced(one)
    index.remove(one.id)
    index.delete(one)
    assert index.path(shared).exists() and not index.path(one.media).exists()
    index.remove(two.id)
    index.delete(two)
    assert not index.path(shared).exists()
    assert not (tmp_path / plan.item_dir(one.id)).exists()


def test_orphans_are_removed_at_start(tmp_path):
    index = Index(tmp_path)
    keep = downloaded(index, episode(1))
    stray = index.path(plan.media_target("f" * 32, "mkv"))
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"x")
    media = index.path(keep.media)
    part = download_fetch.part_path(media)
    state = Path(f"{part}.json")
    old = media.with_name(media.name + ".part")
    for path in (part, state, old):
        path.write_bytes(b"y")
    index.forget_orphans()
    assert not stray.exists() and not stray.parent.exists()
    assert media.exists() and part.exists() and state.exists()
    # The visible part of toolkit v0.10.0 is leftover.
    assert not old.exists()
    index.delete_files([keep.media])
    assert not part.exists() and not state.exists()


def test_the_catalog_answers_like_the_server_from_what_is_downloaded(tmp_path):
    index = Index(tmp_path)
    for n in (1, 3):
        downloaded(index, episode(n, played=(n == 1)))
    downloaded(index, episode(1, season=2))
    index.parents[SERIES] = {"Id": SERIES, "Type": "Series", "Name": "Show"}
    catalog = Catalog(index)
    assert [s["IndexNumber"] for s in catalog.seasons(SERIES)] == [1, 2]
    assert catalog.seasons(SERIES)[0]["ChildCount"] == 2
    assert [e["IndexNumber"] for e in catalog.episodes(SERIES, SEASON + "1")] == [1, 3]
    assert catalog.item(SERIES)["ChildCount"] == 2
    # Next up: the first unwatched one after the last watched.
    assert [e["IndexNumber"] for e in catalog.next_up(series_id=SERIES)] == [3]
    # Offline the next episode only exists when it is on the phone.
    assert catalog.following(catalog.item(episode(1)["Id"]))["IndexNumber"] == 3
    assert catalog.following(catalog.item(episode(1, season=2)["Id"])) is None
    with pytest.raises(HttpError):
        catalog.item("0" * 32)


@pytest.mark.parametrize("states, expected", [
    ([], ("none", 0, 0, 0)),
    (["ready", "none", "queued"], ("none", 1, 0, 3)),
    (["ready", "queued", "failed"], ("downloading", 1, 1, 3)),
    (["ready", "downloading"], ("downloading", 1, 0, 2)),
    (["ready", "failed", "paused"], ("failed", 1, 2, 3)),
    (["ready", "unavailable"], ("unavailable", 1, 0, 2)),
    (["ready", "ready"], ("ready", 2, 0, 2)),
])
def test_several_downloads_have_one_state(states, expected):
    from ephyra.offline.summary import summary
    assert tuple(summary(states)) == expected
