"""Smart downloads at work: ask the server how far each series is, apply
the rule of smart.py and start or delete downloads
(docs/downloads.md#smart-downloads). Runs after an episode ended, at
start, when the network allows downloads again and after the offline
progress was sent."""
import logging
import time

from gi.repository import GLib

from ephyra.offline import smart

log = logging.getLogger("ephyra.offline")
DEBOUNCE = 2     # seconds: several triggers in a row make one run
NEXT_UP_SERIES = 12


class SmartRunner:
    def __init__(self, downloads, watching):
        self.downloads = downloads
        self.watching = watching
        self.conn = downloads.conn
        self.wanted = {}        # series id -> ids of the wanted episodes
        self._timer = 0
        self._running = False
        self._again = False
        self._held = False
        downloads.smart = self

    # --- settings per series ----------------------------------------------

    def series(self, series_id):
        """{"smart": bool, "count": int} of a series; the count falls
        back to the preference."""
        saved = self.downloads.index.series.get(series_id) or {}
        return {"smart": bool(saved.get("smart")),
                "count": saved.get("count") or self.conn.account.smart_count}

    def set_series(self, series_id, on=None, count=None):
        saved = self.downloads.index.series.setdefault(series_id, {})
        if on is not None:
            saved["smart"] = on
            if on:
                saved["skip"] = []
        if count is not None:
            saved["count"] = max(smart.COUNT_MIN, min(smart.COUNT_MAX, int(count)))
        self.downloads.index.save()
        self.later(0)

    def own_series(self):
        return [sid for sid, saved in self.downloads.index.series.items()
                if saved.get("smart")]

    # --- running ----------------------------------------------------------

    def later(self, delay=DEBOUNCE):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(int(delay * 1000), self._fire)

    def hold(self):
        """A played mark may still be taken back (detail_marks.py): nothing
        is deleted or fetched because of it until release(), whatever else
        asks for a run meanwhile."""
        self._held = True

    def release(self):
        self._held = False
        self.later()

    def close(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _fire(self):
        self._timer = 0
        self.run()
        return GLib.SOURCE_REMOVE

    def run(self):
        """One pass over the series. Without the server there is nothing
        to ask: it waits for the route (the trigger comes again). Held, it
        waits for release()."""
        if self._held:
            return
        if self._running:
            self._again = True
            return
        scope = self.conn.account.smart_scope
        own = self.own_series()
        if not self.watching.online or (not own and scope != "next-up"):
            return
        self._running = True
        jellyfin = self.conn.jellyfin

        def fetch():
            ids = list(own)
            if scope == "next-up":
                ids += [i["SeriesId"] for i in jellyfin.next_up(NEXT_UP_SERIES)
                        if i.get("SeriesId")]
            found = {}
            for series_id in dict.fromkeys(ids):
                episodes = jellyfin.episodes_from(series_id)
                upcoming = jellyfin.next_up(1, series_id)
                found[series_id] = (episodes, upcoming[0]["Id"] if upcoming else None)
            return found

        self.conn.call(fetch, self._on_answer)

    def _on_answer(self, found, error):
        self._running = False
        if error is not None:
            log.info("smart downloads: %s", error)
        elif not self._held:     # else release() asks again
            for series_id, (episodes, next_id) in found.items():
                self.apply(series_id, episodes, next_id)
        if self._again:
            self._again = False
            self.later()

    def apply(self, series_id, episodes, next_id, now=None):
        downloads, account = self.downloads, self.conn.account
        now = now or time.time()
        self.watching.learn(episodes)
        have = {r.id: smart.Downloaded(
                    r.smart, r.complete, bool(r.user_data.get("Played")), r.watched_at)
                for r in downloads.index.episodes(series_id)}
        saved = downloads.index.series.get(series_id) or {}
        decision = smart.decide(
            episodes, have, next_id, self.series(series_id)["count"],
            account.smart_delete, now, skip=saved.get("skip", []),
            room=not downloads.space_short())
        self.wanted[series_id] = decision.wanted
        for episode_id in decision.delete:
            removal = downloads.remove(episode_id, by_user=False)
            if removal is not None:
                downloads.commit(removal)
        by_id = {e["Id"]: e for e in episodes}
        for episode_id in decision.download:
            downloads.add(by_id[episode_id], smart=True)
        log.info("smart %s: wanted %d, download %d, delete %d", series_id,
                 len(decision.wanted), len(decision.download), len(decision.delete))
        return decision

    # --- for the pages ----------------------------------------------------

    def kept(self, series_id):
        """(finished, wanted) episodes of a series' smart downloads."""
        wanted = self.wanted.get(series_id) or []
        index = self.downloads.index
        done = sum(1 for i in wanted
                   if index.get(i) is not None and index.get(i).complete)
        return done, len(wanted)

    def paused(self):
        return self.downloads.space_short()
