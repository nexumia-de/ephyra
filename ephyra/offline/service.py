"""Everything offline of one signed-in server, as the window holds it:
downloads, local pages, watching, smart downloads and uploads
(docs/downloads.md)."""
import logging

from phosh_toolkit import route

from ephyra.connection import OFFLINE
from ephyra.offline.catalog import Catalog
from ephyra.offline.manager import Downloads
from ephyra.offline.smart_run import SmartRunner
from ephyra.offline.watching import Watching
from ephyra.videos import folders as video_folders
from ephyra.videos import is_local_id
from ephyra.videos.after_upload import AfterUpload
from ephyra.videos.catalog import VideoCatalog
from ephyra.videos.library import LocalVideos
from ephyra.videos.server import look_up
from ephyra.videos.uploads import Uploads

log = logging.getLogger("ephyra.videos")


class Offline:
    def __init__(self, connection):
        self.conn = connection
        self.downloads = Downloads(connection)
        self.index = self.downloads.index
        self.catalog = Catalog(self.index)
        self.videos = LocalVideos()
        # The server answered which videos it has: until then a video of
        # the video folders may be on the server too (search leaves them out).
        self.videos_matched = False
        self.video_catalog = VideoCatalog(self.videos)
        self.uploads = Uploads(connection, self.videos)
        self.after_upload = AfterUpload(connection, self.uploads, self.match_videos)
        self.watching = Watching(self.downloads, self.videos)
        self.smart = SmartRunner(self.downloads, self.watching)
        self._state = connection.state
        self._was_offline = connection.state == OFFLINE
        # Set by the window: called with whether something watched
        # meanwhile was sent, once the server is back.
        self.on_reconnected = None
        self._handler = connection.connect("state-changed", self._on_state)
        self.videos.connect("scanned", lambda *_: self.match_videos())

    def start(self):
        self.downloads.start()
        self.uploads.start()
        video_folders.rescan(self.videos, self.conn.account)
        if self.conn.state in (route.LOCAL, route.REMOTE):
            self._reconnected()
        else:
            # At start: once the route is found the state changes.
            self.smart.later(5)

    def close(self):
        self.conn.disconnect(self._handler)
        self.smart.close()
        self.after_upload.close()
        self.uploads.close()
        self.downloads.close()

    def has_local(self):
        """Something to show without the server: downloads or videos
        from the video folders."""
        return self.downloads.has_downloads() or self.videos.has_videos()

    def catalog_for(self, item_id):
        """The catalog that answers for `item_id`: the video folders for
        their items, else the downloads."""
        return self.video_catalog if is_local_id(item_id) else self.catalog

    def local_image(self, item_id, kind):
        """Posters and stills of downloads and video folders (Images.local)."""
        if is_local_id(item_id):
            return self.videos.image(item_id, kind)
        return self.index.local_image(item_id, kind)

    @property
    def offline(self):
        """No route to the server: pages show what is on the phone."""
        return self.conn.state == OFFLINE

    def _on_state(self, *_):
        """Back online: tell the server what was watched, then see what
        the smart rule wants."""
        if self.conn.state in (route.LOCAL, route.REMOTE) and self._state != self.conn.state:
            self._reconnected()
        elif self.conn.state == OFFLINE:
            self._was_offline = True
            # Without the server every video plays and counts on the phone.
            self.videos_matched = False
            self.videos.set_matches({})
        self._state = self.conn.state

    def _reconnected(self):
        # Not when only the route changed: a page whose requests fail
        # looks for a new route each time and would load without end.
        back, self._was_offline = self._was_offline, False
        waiting = len(self.downloads.outbox)

        def sent():
            self.smart.later()
            if back and self.on_reconnected is not None:
                self.on_reconnected(waiting > 0)
            # After the outbox: the hand-over compares with the server's
            # dates, which the outbox may still change.
            self.match_videos()
        self.watching.send(sent)

    def match_videos(self):
        """Ask the server which videos of the video folders it has and
        hand it their state from the phone (docs/local-videos.md)."""
        videos = self.videos
        if not videos.entries or self.conn.state not in (route.LOCAL, route.REMOTE):
            return
        entries, state = list(videos.entries.values()), dict(videos.state)

        def done(result, error):
            if error is not None:
                log.info("matching the video folders: %s", error)
            elif self.conn.state in (route.LOCAL, route.REMOTE):
                matches, handed = result
                first, self.videos_matched = not self.videos_matched, True
                # Watched again meanwhile: that state waits for next time.
                videos.set_matches(matches, [i for i in handed
                                             if videos.state.get(i) == state[i]])
                if first:
                    # Upload buttons waited for the answer.
                    self.uploads.emit("changed")
        jellyfin, uploaded = self.conn.jellyfin, self.uploads.paths()
        self.conn.call(lambda: look_up(jellyfin, entries, state, uploaded), done)
