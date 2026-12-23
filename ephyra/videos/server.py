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
    episodes and hand over `state` ({entry or series id: user data}) of
    the matched ones, of a series once all its episodes are matched.
    Returns ({entry id: server id}, [entry and series ids whose state the
    server has now]). A failed hand-over keeps that state for the next
    time. `uploaded`: {entry id: path} of what Ephyra uploaded."""
    entries = list(entries)
    found, whole = {}, {}
    if any(e.get("kind") == "movie" for e in entries):
        found.update(matching.movies(entries, jellyfin.provider_items("Movie"),
                                     uploaded))
    if any(e.get("kind") == "episode" for e in entries):
        shows = matching.series(entries, jellyfin.provider_items("Series"), uploaded)
        episodes = {show["Id"]: jellyfin.episodes_from(show["Id"])
                    for show in {s["Id"]: s for s in shows.values()}.values()}
        found.update(matching.episodes(entries, shows, episodes))
        whole = matching.whole_series(entries, shows, found)
    handed = []
    at = outbox.stamp(outbox.now())
    for local_id, item in {**found, **whole}.items():
        if local_id not in state:
            continue
        try:
            handover.send(jellyfin, item["Id"], state[local_id], item.get("UserData"), at)
        except HttpError as e:
            log.info("video state of %s not handed over: %s", local_id, e)
            continue
        handed.append(local_id)
    return {entry_id: item["Id"] for entry_id, item in found.items()}, handed
