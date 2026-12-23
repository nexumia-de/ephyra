"""One state for several downloads: the season button and a series on the
Downloads page (docs/downloads.md#a-season). A pure function. No GTK."""
from collections import namedtuple

from ephyra.offline.manager import (DOWNLOADING, FAILED_STATE, NONE, PAUSED_STATE,
                                    QUEUED, READY, UNAVAILABLE)

UNFINISHED = (QUEUED, DOWNLOADING)
STOPPED = (FAILED_STATE, PAUSED_STATE)

# `done`: finished and on the phone; `stopped`: failed or paused.
Summary = namedtuple("Summary", "state done stopped total")


def summary(states):
    """Sum up the states of Downloads.state(). NONE as soon as one is not
    downloaded, DOWNLOADING while one waits or runs, FAILED_STATE when the
    rest stopped, READY only when every one is finished."""
    states = list(states)
    if not states or NONE in states:
        state = NONE
    elif any(s in UNFINISHED for s in states):
        state = DOWNLOADING
    elif any(s in STOPPED for s in states):
        state = FAILED_STATE
    elif UNAVAILABLE in states:
        state = UNAVAILABLE
    else:
        state = READY
    return Summary(state, states.count(READY),
                   sum(1 for s in states if s in STOPPED), len(states))
