"""The smart downloads rule (docs/downloads.md#smart-downloads): which
episodes of a series should be on the phone, and which smart downloads
may go. A pure function; the manager asks the server, calls it and acts
on the answer. No GTK."""
from collections import namedtuple

DAY = 86400
# Preference value -> seconds after watching; None: never delete.
DELAYS = {"never": None, "now": 0, "1d": DAY, "7d": 7 * DAY}
LABELS = {"never": "Never", "now": "Right Away", "1d": "After 1 Day",
          "7d": "After 7 Days"}
COUNT_MIN, COUNT_MAX = 1, 10

# `downloaded`: one per episode of the series that is on the phone.
Downloaded = namedtuple("Downloaded", "smart complete played watched_at")
Decision = namedtuple("Decision", "wanted download delete")


def order(episode):
    return (episode.get("ParentIndexNumber") or 0, episode.get("IndexNumber") or 0)


def played(episode):
    return bool((episode.get("UserData") or {}).get("Played"))


def wanted(episodes, next_id, count, skip=()):
    """Ids of the next unwatched episode and the ones after it, `count`
    in all, across seasons. `episodes`: the series in order. Specials
    (season 0) and the episodes in `skip` are left out. `next_id`: the
    server's Next Up episode, used when it is in the list; otherwise the
    first unwatched one."""
    regular = [e for e in episodes if (e.get("ParentIndexNumber") or 0) != 0
               and e["Id"] not in set(skip)]
    ids = [e["Id"] for e in regular]
    if next_id in ids:
        start = ids.index(next_id)
    else:
        start = next((i for i, e in enumerate(regular) if not played(e)), None)
        if start is None:
            return []
    return ids[start:start + max(COUNT_MIN, count)]


def decide(episodes, downloaded, next_id, count, delete_after, now,
           skip=(), room=True):
    """What to do for one series.

    `downloaded`: {episode id: Downloaded}; `delete_after`: a key of
    DELAYS; `skip`: episodes the user deleted by hand (never wanted
    again, the window goes on to the next one); `room`: False when the space limit is
    reached, then nothing more is downloaded.

    Deleted: smart downloads that are watched and have been for the
    delay (except the last finished download of the series, which stays
    until a newer one is there), and unwatched ones that are no longer
    wanted (the user skipped ahead). Manual downloads never are."""
    want = wanted(episodes, next_id, count, skip)
    download = [] if not room else [i for i in want if i not in downloaded]
    positions = {e["Id"]: order(e) for e in episodes}
    finished = [i for i, d in downloaded.items() if d.complete and i in positions]
    last = max(finished, key=lambda i: positions[i], default=None)
    delay = DELAYS.get(delete_after, DELAYS["1d"])
    delete = []
    for episode_id, have in downloaded.items():
        if not have.smart:
            continue
        if have.played:
            if (delay is not None and episode_id != last
                    and have.watched_at and now - have.watched_at >= delay):
                delete.append(episode_id)
        elif episode_id not in want:
            delete.append(episode_id)
    return Decision(want, download, delete)
