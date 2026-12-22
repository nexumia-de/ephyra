"""Handing the phone's state of a video to the server once the server
has the video too (docs/local-videos.md#matched-to-the-server): what was
watched on the phone goes to the server if it is newer than the server's
own `LastPlayedDate` ("newer wins", as offline progress,
ephyra/offline/outbox.py); a favourite is added. Pure; no GTK, no
requests."""
from ephyra.offline.outbox import parse_date

PLAYED, POSITION, FAVOURITE = "played", "position", "favourite"


def _newer(state, server):
    mine = parse_date(state.get("LastPlayedDate"))
    theirs = parse_date(server.get("LastPlayedDate"))
    return theirs is None or mine is None or mine > theirs


def actions(state, server):
    """[(kind, value)] to send for the phone's `state` of a video and the
    server's user data of the same video."""
    state, server = state or {}, server or {}
    found = []
    if not server.get("Played") and _newer(state, server):
        if state.get("Played"):
            found.append((PLAYED, state.get("LastPlayedDate")))
        elif state.get("PlaybackPositionTicks"):
            found.append((POSITION, int(state["PlaybackPositionTicks"])))
    if state.get("IsFavorite") and not server.get("IsFavorite"):
        found.append((FAVOURITE, True))
    return found


def send(jellyfin, item_id, state, server, at):
    """Send the actions for one video in the calling worker thread. `at`:
    the time to send for a position without a date of its own."""
    for kind, value in actions(state, server):
        if kind == PLAYED:
            jellyfin.set_played(item_id, True, date=value)
        elif kind == POSITION:
            jellyfin.set_position(item_id, value, state.get("LastPlayedDate") or at)
        else:
            jellyfin.set_favorite(item_id, True)
