"""Marking as played with Undo (issue #124, ephyra/marks.py): what the
server's mark on a show, a season or a started video takes away comes back.
The demo server follows Folder.MarkPlayed / MarkUnplayed and BaseItem's
(jellyfin v10.10.7); no real server was asked."""
import copy

import pytest
from phosh_toolkit.http import NETWORK, SERVER, HttpError
from phosh_toolkit.route import LOCAL

from conftest import run_until
from ephyra.connection import OFFLINE
from ephyra.demo import count_up
from ephyra.marks import FIELDS, Mark

SERIES = "3005f49a4acf9e2325113a48321293a9"   # Harbour Tales, 3 of 10 played
SEASON = "56a3efedb71da8708a03fab04616ab8c"   # Season 1, episodes 1-3 played
FIRST = "7cdc6aaa219a0375166473e2c4e46d98"    # S1:E1
SECOND = "76782c0b5d8eb4c3f4f8a9b2ae7c1234"   # S1:E2
FOURTH = "6401c0cc04f9062090986291ee4b412f"   # S1:E4
MOVIE = "97ad993bf16905897954eb9e2fcd41cb"    # started


def state(demo):
    """What matters of every item; missing is the same as none."""
    return {i: {k: (item.get("UserData") or {}).get(k) or None
                for k in (*FIELDS, "PlayedPercentage", "UnplayedItemCount")}
            for i, item in demo.items.items()}


@pytest.fixture
def history(demo):
    """Watched on different days, one of them again since, one begun."""
    demo.items[FIRST]["UserData"].update(
        PlayCount=3, LastPlayedDate="2025-01-02T20:00:00.1234567Z")
    demo.items[SECOND]["UserData"].update(
        PlayCount=1, LastPlayedDate="2025-01-03T20:00:00.0000000Z",
        PlaybackPositionTicks=6_000_000_000)
    demo.items[FOURTH]["UserData"].update(
        PlayCount=1, LastPlayedDate="2025-01-05T20:00:00.0000000Z",
        PlaybackPositionTicks=7_200_000_000)
    for item_id in (SECOND, FOURTH, MOVIE):
        count_up(demo, demo.items[item_id])
    return state(demo)


@pytest.mark.parametrize("item_id, kind, played, title", [
    (SERIES, "Series", True, "7 episodes now played"),
    (SEASON, "Season", True, "3 episodes now played"),
    (SERIES, "Series", False, "3 episodes now unplayed"),
    (MOVIE, "Movie", True, "Marked as played"),
    (MOVIE, "Movie", False, "Marked as unplayed"),
])
def test_restore_gives_back_marks_positions_and_dates(
        demo, signed_in, history, item_id, kind, played, title):
    mark = Mark({"Id": item_id, "Type": kind}, played)
    mark.send(signed_in.jellyfin)
    assert state(demo) != history
    assert mark.lost and mark.title == title
    mark.restore(signed_in.jellyfin)
    after = state(demo)
    assert {i: s for i, s in after.items() if s != history[i]} == {}


def test_only_the_episodes_of_the_season_are_written(demo, signed_in, history):
    mark = Mark({"Id": SEASON, "Type": "Season"}, True)
    mark.send(signed_in.jellyfin)
    del demo.user_data_calls[:]
    mark.restore(signed_in.jellyfin)
    written = {i for _kind, i, _data in demo.user_data_calls}
    # Not the first: it was played and still is.
    # Nor any other season's: the third has no date, so the mark gave it one.
    assert len(written) == 5 and FIRST not in written and SEASON not in written


def test_a_mark_that_takes_nothing_away_has_no_undo():
    assert not Mark({"Id": "m", "Type": "Movie"}, True, {"m": {"Played": False}}).lost
    assert not Mark({"Id": "s", "Type": "Season"}, True,
                    {"e": {"Played": True, "LastPlayedDate": "2025-01-02T20:00:00Z"}}).lost
    one = Mark({"Id": "s", "Type": "Season"}, True, {"e": {}, "f": {"Played": True}})
    assert one.lost and one.title == "1 episode now played"


class Flaky:
    """A server whose answers get lost when `errors` says so."""

    def __init__(self, data, errors=()):
        self.data, self.errors = data, list(errors)

    def _answer(self, value):
        error = self.errors.pop(0) if self.errors else None
        if error is not None:
            raise error
        return copy.deepcopy(value)

    def episode_marks(self, _parent_id):
        return self._answer([{"Id": i, "UserData": d} for i, d in self.data.items()])

    def set_played(self, item_id, played):
        for i in ([item_id] if item_id in self.data else self.data):
            self.data[i] = {"Played": played}
        return self._answer({})

    def set_user_data(self, item_id, data):
        self.data[item_id].update(data)
        return self._answer(self.data[item_id])


def test_the_state_before_is_read_once_when_the_answer_got_lost():
    """Connection.call runs a request again after a network error; the
    mark may be set by then, and Undo must not know only the marked state."""
    server = Flaky({"a": {}, "b": {"Played": True}},
                   [None, HttpError(NETWORK, "lost")])
    mark = Mark({"Id": "s", "Type": "Season"}, True)
    with pytest.raises(HttpError):
        mark.send(server)
    mark.send(server)
    assert mark.before == {"a": {}, "b": {"Played": True}}
    assert mark.title == "1 episode now played"


def test_restore_goes_on_after_an_error_and_skips_what_is_gone():
    server = Flaky({i: {"Played": True} for i in "abc"},
                   [None, HttpError(NETWORK, "lost"),
                    HttpError(SERVER, "Not found", 404)])
    mark = Mark({"Id": "s", "Type": "Season"}, True, {i: {} for i in "abc"})
    with pytest.raises(HttpError):
        mark.restore(server)
    assert server.data["a"] == {"Played": False}
    assert list(mark.restore(server)) == ["c"]     # b is gone, c still done
    assert server.data["c"] == {"Played": False}


# --- without the server ----------------------------------------------------

@pytest.fixture
def downloaded(demo, signed_in):
    from ephyra.offline.service import Offline
    offline = Offline(signed_in)
    offline.start()
    offline.downloads.downloader.set_allowed(True)
    offline.downloads.add(dict(demo.items[MOVIE]))
    run_until(lambda: (r := offline.index.get(MOVIE)) is not None and r.complete)
    yield offline
    offline.close()


def test_undo_offline_brings_back_what_waited_for_the_server(downloaded):
    box = downloaded.downloads.outbox
    downloaded.conn.state = OFFLINE
    before, undo = downloaded.watching.mark(MOVIE, True)
    assert before[MOVIE]["PlaybackPositionTicks"] == 24_000_000_000
    assert undo() is True and len(box) == 0
    assert downloaded.index.item(MOVIE)["UserData"]["PlaybackPositionTicks"] == 24_000_000_000
    # Watched a bit without the server before: that waits again.
    downloaded.watching.stopped(MOVIE, 3000, 6720)
    waiting = box.get(MOVIE)
    _before, undo = downloaded.watching.mark(MOVIE, True)
    assert undo() is True and box.get(MOVIE) == waiting
    data = downloaded.index.item(MOVIE)["UserData"]
    assert data["Played"] is False and data["PlaybackPositionTicks"] == 30_000_000_000


def test_undo_tells_the_server_when_it_heard_of_the_mark(downloaded, demo):
    downloaded.conn.state = OFFLINE
    before, undo = downloaded.watching.mark(MOVIE, True)
    downloaded.conn.state = LOCAL
    done = []
    downloaded.watching.send(lambda: done.append(True))
    run_until(lambda: done)
    assert demo.items[MOVIE]["UserData"]["Played"] is True
    assert undo() is False
    Mark({"Id": MOVIE, "Type": "Movie"}, True, before).restore(downloaded.conn.jellyfin)
    assert demo.items[MOVIE]["UserData"]["Played"] is False
    assert demo.items[MOVIE]["UserData"]["PlaybackPositionTicks"] == 24_000_000_000
