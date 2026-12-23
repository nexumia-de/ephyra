"""When a failed stream is the connection's fault, and when a playing one
stands still."""
import pytest
from phosh_toolkit.http import (AUTH, CANCELLED, CERTIFICATE_REQUIRED, NETWORK,
                                SERVER, TLS, HttpError)

from ephyra.stream_health import StallWatch, WatchedClient, is_connection_error

MS = 1000


@pytest.mark.parametrize("error, lost", [
    (HttpError(NETWORK, "refused"), True),
    (HttpError(TLS, "captive portal"), True),
    (HttpError(SERVER, "Server error 502", 502), True),
    (HttpError(SERVER, "Server error 500", 500), False),
    (HttpError(SERVER, "Server error 404", 404), False),
    (HttpError(AUTH, "Signed out", 401), False),
    (HttpError(CERTIFICATE_REQUIRED, "certificate", 400), False),
    (HttpError(CANCELLED, "Cancelled"), False),
    (ValueError("no stream"), False)])
def test_connection_errors(error, lost):
    assert is_connection_error(error) is lost


class Client:
    def __init__(self, answer):
        self.answer = answer

    def open(self, *_args, **_kwargs):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer, {}, None


@pytest.mark.parametrize("answer, reports", [
    (206, [False]), (404, [False]), (503, [True]),
    (HttpError(NETWORK, "refused"), [True]),
    # A jump cancels the request before: says nothing about the network.
    (HttpError(CANCELLED, "Cancelled"), [])])
def test_the_proxys_requests_are_watched(answer, reports):
    seen = []
    client = WatchedClient(Client(answer), seen.append)
    if isinstance(answer, Exception):
        with pytest.raises(HttpError):
            client.open("GET", "http://x")
    else:
        assert client.open("GET", "http://x")[0] == answer
    assert seen == reports


def feed(watch, start, positions, playing=True):
    """One look every 250 ms; the answers."""
    return [watch.update(start + i * 250 * MS, p * MS, playing)
            for i, p in enumerate(positions)]


def test_a_running_stream_never_stalls():
    watch = StallWatch()
    watch.start(0)
    assert not any(feed(watch, 0, range(0, 5000, 250)))


def test_standing_for_a_second_is_a_stall_until_it_runs():
    watch = StallWatch()
    watch.start(0)
    assert feed(watch, 0, [0, 250, 500, 500, 500, 500, 500, 500, 750]) == \
        [False] * 6 + [True, True, False]


def test_a_pause_is_no_stall():
    watch = StallWatch()
    watch.start(0)
    assert not any(feed(watch, 0, [500] * 10, playing=False))
    # And going on gets its second, too.
    assert not any(feed(watch, 2500 * MS, [500] * 3))


def test_a_jump_shows_sooner_and_is_no_progress_itself():
    watch = StallWatch()
    watch.start(0)
    feed(watch, 0, [0, 250])
    watch.jumped(300 * MS)
    # The old position, the target, the key frame before it, running.
    assert feed(watch, 500 * MS, [250, 20_000, 19_000, 19_000, 19_250]) == \
        [False, False, True, True, False]


def test_a_quick_jump_shows_nothing():
    watch = StallWatch()
    watch.start(0)
    feed(watch, 0, [0, 250])
    watch.jumped(300 * MS)
    assert not any(feed(watch, 400 * MS, [20_000, 20_250, 20_500]))


def test_resuming_waits_until_it_runs_at_the_position():
    watch = StallWatch()
    watch.start(0, waiting=True)
    watch.jumped(0)
    assert feed(watch, 0, [0, 600_000, 600_000, 600_250]) == \
        [True, True, True, False]


def test_a_started_stream_has_not_run_yet():
    watch = StallWatch()
    watch.start(0)
    feed(watch, 0, [0, 0, 0])
    assert not watch.ran
    feed(watch, 750 * MS, [0, 250])
    assert watch.ran
    watch.start(2000 * MS)
    assert not watch.ran
