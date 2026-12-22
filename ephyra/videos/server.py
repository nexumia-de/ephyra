"""Asking the server which videos of the video folders it has, and
handing it the phone's state of those (docs/local-videos.md#matched-to-the-server).
Runs in a worker thread (Connection.call); no GTK."""
import logging

from phosh_toolkit.http import HttpError

from ephyra.offline import outbox
from ephyra.videos import handover, matching

log = logging.getLogger("ephyra.videos")


def series_folder(jellyfin, entry, uploaded):
    """The name of the folder the server has the series of an episode
    entry in, or "" (a film, a series it does not have)."""
    if entry.get("kind") != "episode":
        return ""
    shows = matching.series([entry], jellyfin.provider_items("Series"), uploaded)
    return "".join(matching.folder_name(show) for show in shows.values())


def look_up(jellyfin, entries, state, uploaded=None):
    """Match `entries` (the scanned entries) to the server's films and
    episodes and hand over `state` ({entry id: user data}) of the matched
    ones. Returns ({entry id: server id}, [entry ids whose state the
    server has now]). A failed hand-over keeps that state for the next
    time. `uploaded`: {entry id: path} of what Ephyra uploaded."""
    entries = list(entries)
    found = {}
    if any(e.get("kind") == "movie" for e in entries):
        found.update(matching.movies(entries, jellyfin.provider_items("Movie"),
                                     uploaded))
    if any(e.get("kind") == "episode" for e in entries):
        shows = matching.series(entries, jellyfin.provider_items("Series"), uploaded)
        episodes = {show["Id"]: jellyfin.episodes_from(show["Id"])
                    for show in {s["Id"]: s for s in shows.values()}.values()}
        found.update(matching.episodes(entries, shows, episodes))
    handed = []
    at = outbox.stamp(outbox.now())
    for entry_id, item in found.items():
        if entry_id not in state:
            continue
        try:
            handover.send(jellyfin, item["Id"], state[entry_id], item.get("UserData"), at)
        except HttpError as e:
            log.info("video state of %s not handed over: %s", entry_id, e)
            continue
        handed.append(entry_id)
    return {entry_id: item["Id"] for entry_id, item in found.items()}, handed
