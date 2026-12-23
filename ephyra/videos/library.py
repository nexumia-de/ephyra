"""The films and series found in the video folders, and the user's
state for them (watched, position, favourite), both kept on the phone
in the data directory: `local-videos.json` (what the last scan found,
shown at once at start) and `local-state.json`. The state is keyed by
the entry id (title and year, series and number), so it survives a
rescan and a file that moves; a series has only its star there, under
the series id. No server needed (docs/local-videos.md).
Used from the main loop; the scan runs in a worker."""
import json
import logging
import os
from pathlib import Path

from gi.repository import GObject
from phosh_toolkit import tasks

from ephyra import settings
from ephyra.offline import outbox
from ephyra.offline.index import write_json
from ephyra.videos import is_local_id, items, scanner

log = logging.getLogger("ephyra.videos")
VERSION = 1


def _load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class LocalVideos(GObject.Object):
    """"changed" after a scan, a change of state or of the matches;
    "scanned" after each scan that found something."""
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "scanned": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, directory=None):
        super().__init__()
        self.directory = Path(directory or settings.data_dir())
        self.entries = {}
        self.state = {}
        self.scanning = False
        self._scan_again = None
        # {entry id: server id} of the videos the server has too, while
        # it can be reached (matched(), docs/local-videos.md).
        self.matches = {}
        for entry in _load(self.directory / "local-videos.json").get("entries", []):
            if isinstance(entry, dict) and entry.get("id") and entry.get("path"):
                self.entries[entry["id"]] = entry
        self.state = _load(self.directory / "local-state.json").get("items", {})
        self._build()

    # --- the model --------------------------------------------------------

    def _build(self):
        """The item dicts of every entry that can be played now."""
        self.movies, self.episodes_by_series = {}, {}
        self.series_items, self.season_items, self.by_id = {}, {}, {}
        first = {}
        for entry in sorted(self.entries.values(), key=lambda e: (
                e["kind"], e.get("series", ""), e.get("season", 0), e.get("number", 0))):
            if not os.path.isfile(entry["path"]):
                continue
            state = self.state.get(entry["id"])
            if entry["kind"] == "movie":
                item = items.movie(entry, state)
                self.movies[entry["id"]] = item
            else:
                item = items.episode(entry, state)
                self.episodes_by_series.setdefault(item["SeriesId"], []).append(item)
                first.setdefault(item["SeriesId"], entry)
            self.by_id[entry["id"]] = item
        seasons = {}
        for sid, episodes in self.episodes_by_series.items():
            entry = first[sid]
            self.series_items[sid] = items.series(entry, episodes, self.state.get(sid))
            self.by_id[sid] = self.series_items[sid]
            for episode in episodes:
                seasons.setdefault((sid, episode["ParentIndexNumber"]), []).append(episode)
        for (sid, number), episodes in seasons.items():
            season = items.season(first[sid]["series"], number, episodes)
            self.season_items[season["Id"]] = season
            self.by_id[season["Id"]] = season

    def has_videos(self):
        return bool(self.movies or self.episodes_by_series)

    # --- matched to the server ----------------------------------------------

    def set_matches(self, matches, handed=()):
        """The server has these videos too ({entry id: server id}); the
        state of the `handed` entries and series went to the server and
        is no longer kept on the phone. Empty matches: no server now."""
        matches = {i: s for i, s in matches.items() if i in self.entries}
        handed = [i for i in handed if i in self.state]
        if matches == self.matches and not handed:
            return
        self.matches = matches
        for entry_id in handed:
            del self.state[entry_id]
        if handed:
            self._save_state()
            self._build()
        self.emit("changed")

    def matched(self, item_id):
        """True for a film or episode the server has, and for a series or
        season all of whose episodes it has."""
        if item_id in self.entries:
            return item_id in self.matches
        episodes = self.episodes(item_id)
        return bool(episodes) and all(e["Id"] in self.matches for e in episodes)

    def entry_for(self, server_id):
        """The entry id of the file of a server's film or episode, or None."""
        return next((i for i, s in self.matches.items() if s == server_id), None)

    def owns(self, item_id):
        """True for the id of anything from the video folders."""
        return is_local_id(item_id)

    def entry(self, item_id):
        return self.entries.get(item_id) or self.entries.get(self.entry_for(item_id))

    def path(self, item_id):
        """The video file of a film or episode (or of the server's film
        or episode it was matched to), or None."""
        entry = self.entries.get(item_id) or self.entries.get(self.entry_for(item_id))
        return Path(entry["path"]) if entry and os.path.isfile(entry["path"]) else None

    def image(self, item_id, kind):
        """The poster, backdrop or still file of an item, or None
        (`Images.local`)."""
        entry = self.entries.get(item_id)
        if entry is not None:
            key = {"Primary": "thumb" if entry["kind"] == "episode" else "poster",
                   "Thumb": "thumb", "Backdrop": "backdrop"}.get(kind, "poster")
            return _existing(entry.get(key))
        # A series: the poster and backdrop of any of its episodes.
        for episode in self.entries.values():
            if episode["kind"] == "episode" and scanner.series_id(episode["series"]) == item_id:
                return _existing(episode.get("series_backdrop" if kind == "Backdrop"
                                             else "series_poster"))
        return None

    # --- scanning ---------------------------------------------------------

    def scan(self, folders, keep=(), done=None):
        """Look through `folders` in a worker. Entries of the folders in
        `keep` (listed, but not there now: a card taken out) are kept;
        those of folders that were removed are dropped."""
        if self.scanning:
            self._scan_again = (list(folders), list(keep), done)
            return
        self.scanning = True
        tasks.run(scanner.scan, lambda found, error: self._scanned(
            found, error, list(keep), done), list(folders))

    def _scanned(self, found, error, keep, done):
        self.scanning = False
        if error is not None:
            log.warning("scanning the video folders: %s", error)
        else:
            kept = {i: e for i, e in self.entries.items() if e.get("folder") in keep}
            self.entries = {**kept, **{e["id"]: e for e in found}}
            self._save_entries()
            self._build()
            self.emit("changed")
            self.emit("scanned")
        if self._scan_again:
            again, self._scan_again = self._scan_again, None
            self.scan(*again)
        elif done:
            done(error)

    def _save_entries(self):
        try:
            write_json(self.directory / "local-videos.json",
                       {"version": VERSION, "entries": list(self.entries.values())})
        except OSError as e:
            log.warning("video index not saved: %s", e)

    # --- the user's state -------------------------------------------------

    def _save_state(self):
        try:
            write_json(self.directory / "local-state.json",
                       {"version": VERSION, "items": self.state})
        except OSError as e:
            log.warning("video state not saved: %s", e)

    def note(self, item_id, data, changed=True):
        """Keep `data` (UserData fields) for a film, an episode or a
        series (which reads only its star) and rebuild the item dicts."""
        if not data or (item_id not in self.entries
                        and item_id not in self.series_items):
            return
        self.state[item_id] = {**self.state.get(item_id, {}), **data}
        self._save_state()
        self._build()
        if changed:
            self.emit("changed")

    def progress(self, item_id, position, duration, ended=False):
        """The player is at `position` seconds of `duration`: returns
        (played, ticks) as the server counts them and keeps them."""
        # A file without a runtime in its .nfo: what the player measured
        # before, kept with the state.
        duration = duration or self.state.get(item_id, {}).get("RunTimeTicks", 0) / items.TICKS
        played, ticks = outbox.outcome(position, duration, ended)
        data = {"PlaybackPositionTicks": ticks,
                "LastPlayedDate": outbox.stamp(outbox.now())}
        if duration:
            data["RunTimeTicks"] = int(duration * items.TICKS)
        if played:
            data["Played"] = True
        self.note(item_id, data, changed=False)
        return played, ticks

    def mark(self, item_id, played):
        """Watched or not: a film, an episode, or all episodes of a season
        or series. Returns their state before, for put_back()."""
        ids = [item_id] if item_id in self.entries else [
            e["Id"] for e in self.episodes(item_id)]
        before = {one: dict(self.state.get(one, {})) for one in ids}
        for one in ids:
            self.note(one, {"Played": bool(played), "PlaybackPositionTicks": 0},
                      changed=False)
        self.emit("changed")
        return before

    def put_back(self, before):
        """Undo mark(). A star given meanwhile stays."""
        for item_id, data in before.items():
            star = self.state.pop(item_id, {}).get("IsFavorite")
            data = data if star is None else {**data, "IsFavorite": star}
            if data:
                self.state[item_id] = data
        self._save_state()
        self._build()
        self.emit("changed")

    def episodes(self, series_id, season_id=None):
        """The episode items of a series (of one season), in order."""
        found = self.episodes_by_series.get(series_id)
        if found is None and season_id is None:
            season = self.season_items.get(series_id)
            if season is not None:
                return self.episodes(season["SeriesId"], season["Id"])
        return [e for e in found or [] if season_id is None or e["SeasonId"] == season_id]

    def favourite(self, item_id, on):
        """A star or none for a film, an episode or a series."""
        self.note(item_id, {"IsFavorite": bool(on)})


def _existing(path):
    return Path(path) if path and os.path.isfile(path) else None
