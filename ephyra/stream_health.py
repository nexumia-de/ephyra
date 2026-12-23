"""Is the stream all right? What the player can't learn from GStreamer:
whether a failed stream was the connection's fault, and whether a playing
one stands still (docs/playback.md#connection-lost). No GTK."""
from phosh_toolkit.http import CANCELLED, NETWORK, PROXY_LOGIN, TLS, HttpError

# What a reverse proxy answers for a server it can't reach.
GATEWAY = (502, 503, 504)

STALLED_AFTER = 1_000_000    # µs without a step forward while playing
JUMP_GRACE = 500_000         # µs a jump may take before it counts as slow
LONGEST_STEP = 2_000_000     # µs: more between two looks is a jump


def is_connection_error(error):
    """The server could not be asked at all: another try helps, another
    format doesn't. A server that refuses (404, signed out) was reached."""
    return isinstance(error, HttpError) and (
        error.kind in (NETWORK, TLS, PROXY_LOGIN) or error.status in GATEWAY)


class WatchedClient:
    """The http.Client the media proxy streams with; `report(failed)` says
    after each request, in the proxy's thread, whether the connection
    failed. GStreamer only gets a 502 from the proxy, and of that a
    message in the system's language."""

    def __init__(self, client, report):
        self._client = client
        self._report = report

    def open(self, *args, **kwargs):
        try:
            answer = self._client.open(*args, **kwargs)
        except HttpError as e:
            if e.kind != CANCELLED:    # a jump or stop, not a failure
                self._report(is_connection_error(e))
            raise
        self._report(answer[0] in GATEWAY)
        return answer


class StallWatch:
    """Whether a playing stream stands still. Fed with the position
    several times a second; times and positions in µs."""

    def __init__(self):
        self.stalled = False
        self.ran = False     # since start()
        self._position = None
        self._deadline = 0

    def start(self, now, waiting=False):
        """A stream was prepared. `waiting`: it first jumps to where it
        goes on, so it counts as standing until it runs there."""
        self.stalled = waiting
        self.ran = False
        self._position = None
        self._deadline = now + STALLED_AFTER

    def jumped(self, now):
        """The position changes now without the stream having run."""
        self._position = None
        self._deadline = now + JUMP_GRACE

    def update(self, now, position, playing):
        """The state after this look at the stream."""
        # Backwards is no progress: a jump lands on the key frame before.
        ran = self._position is not None and \
            0 < position - self._position <= LONGEST_STEP
        self._position = position
        self.ran = self.ran or ran
        if ran or not playing:
            self.stalled = False
            self._deadline = now + STALLED_AFTER
        elif now >= self._deadline:
            self.stalled = True
        return self.stalled
