"""Watching downloaded videos: what the phone remembers while the server
cannot be told, and sending it when the route is back
(docs/downloads.md#watching-offline). The local user data keeps the
offline pages right (played badge, resume position)."""
import logging
import time

from phosh_toolkit import route

from ephyra.offline import outbox

log = logging.getLogger("ephyra.offline")


class Watching:
    def __init__(self, downloads, videos=None):
        self.downloads = downloads
        self.videos = videos
        self.conn = downloads.conn
        self._sending = False

    def local_only(self, item_id):
        """True for something from a video folder: the server does not
        know it, so its state stays on the phone (docs/local-videos.md)."""
        return self.videos is not None and self.videos.owns(item_id)

    @property
    def online(self):
        return self.conn.state in (route.LOCAL, route.REMOTE)

    # --- local state ------------------------------------------------------

    def note(self, item_id, data):
        """Update the local copy of an item's user data (from the
        server's answer or from watching)."""
        if self.local_only(item_id):
            self.videos.note(item_id, data)
            return
        self.downloads.index.note_star(item_id, data)
        record = self.downloads.index.get(item_id)
        if record is None or not data:
            return
        record.user_data = {**record.user_data, **data}
        if not record.user_data.get("Played"):
            record.watched_at = 0
        elif not record.watched_at:
            record.watched_at = time.time()
        self.downloads.index.save()

    def learn(self, items):
        """Items just loaded from the server: keep what they say about
        downloaded ones (of a series its star), except where the outbox
        still holds something newer for the server."""
        changed = False
        waiting = self.downloads.outbox
        for item in items or ():
            self.downloads.index.note_star(item.get("Id"), item.get("UserData"))
            record = self.downloads.index.get(item.get("Id"))
            data = item.get("UserData")
            if (record is not None and data and data != record.user_data
                    and item["Id"] not in waiting):
                self.note(item["Id"], data)
                changed = True
        if changed:
            self.downloads.emit("changed")

    def progress(self, item_id, position, duration, ended=False):
        """The player is at `position` seconds: returns (played, ticks)
        and keeps them locally. Stopping early does not make a watched
        item unwatched, as on the server (UserDataManager.UpdatePlayState)."""
        if self.local_only(item_id):
            return self.videos.progress(item_id, position, duration, ended)
        played, ticks = outbox.outcome(position, duration, ended)
        data = {"PlaybackPositionTicks": ticks,
                "LastPlayedDate": outbox.stamp(outbox.now())}
        if played:
            data["Played"] = True
        self.note(item_id, data)
        return played, ticks

    # --- for the server ---------------------------------------------------

    def stopped(self, item_id, position, duration, ended=False):
        """The player stopped a downloaded video: returns (played,
        ticks). Offline the result waits in the outbox; online the player
        tells the server."""
        played, ticks = self.progress(item_id, position, duration, ended)
        if not self.online and not self.local_only(item_id):
            self.defer(item_id, played, ticks)
        return played, ticks

    def favourite(self, item_id, on):
        """Favourite or not for something from a video folder."""
        self.videos.favourite(item_id, on)

    def defer(self, item_id, played, ticks):
        """Keep the result of watching for the next time the server can
        be reached."""
        self.downloads.outbox.record(
            item_id, outbox.PLAYED if played else outbox.POSITION, ticks)

    def mark(self, item_id, played):
        """Mark as watched or unwatched without the server. Returns
        (before, undo): {item id: user data as it was} and a function that
        takes it back, False when the server knows of the mark already and
        has to be told."""
        if self.local_only(item_id):
            before = self.videos.mark(item_id, played)

            def undo():
                self.videos.put_back(before)
                return True
            return before, undo
        record = self.downloads.index.get(item_id)
        box = self.downloads.outbox
        before, waiting = dict(record.user_data), box.get(item_id)
        self.note(item_id, {"Played": played, "PlaybackPositionTicks": 0})
        box.record(item_id, outbox.PLAYED if played else outbox.UNPLAYED)
        marked = box.get(item_id)
        self.downloads.emit("changed")

        def undo():
            self.note(item_id, {"Played": False, "PlaybackPositionTicks": 0,
                                "LastPlayedDate": None, **before})
            # Also while it is being sent: who knows how far that got.
            known = self._sending or box.get(item_id) != marked
            if not known:
                box.put_back(item_id, waiting)
            self.downloads.emit("changed")
            return not known
        return {item_id: before}, undo

    def send(self, done=None):
        """Send what waits, oldest first, once online. done() after."""
        if self._sending or not self.online or not len(self.downloads.outbox):
            if done:
                done()
            return
        self._sending = True
        answers = []
        jellyfin = self.conn.jellyfin
        box = self.downloads.outbox

        def work():
            return outbox.send_all(box, jellyfin,
                                   lambda i, data: answers.append((i, data)))

        def finished(_count, error):
            self._sending = False
            if error is not None:
                log.info("sending offline progress: %s", error)
            for item_id, data in answers:
                self.note(item_id, data)
            self.downloads.emit("changed")
            if done:
                done()
        self.conn.call(work, finished)
