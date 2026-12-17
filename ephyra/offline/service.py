"""Everything offline of one signed-in server, as the window holds it:
downloads, local pages, watching and smart downloads
(docs/downloads.md)."""
from phosh_toolkit import route

from ephyra.connection import OFFLINE
from ephyra.offline.catalog import Catalog
from ephyra.offline.manager import Downloads
from ephyra.offline.smart_run import SmartRunner
from ephyra.offline.watching import Watching
from ephyra.videos import folders as video_folders
from ephyra.videos import is_local_id
from ephyra.videos.catalog import VideoCatalog
from ephyra.videos.library import LocalVideos


class Offline:
    def __init__(self, connection):
        self.conn = connection
        self.downloads = Downloads(connection)
        self.index = self.downloads.index
        self.catalog = Catalog(self.index)
        self.videos = LocalVideos()
        self.video_catalog = VideoCatalog(self.videos)
        self.watching = Watching(self.downloads, self.videos)
        self.smart = SmartRunner(self.downloads, self.watching)
        self._state = connection.state
        self._handler = connection.connect("state-changed", self._on_state)

    def start(self):
        self.downloads.start()
        video_folders.rescan(self.videos, self.conn.account)
        if self.conn.state in (route.LOCAL, route.REMOTE):
            self._reconnected()
        else:
            # At start: once the route is found the state changes.
            self.smart.later(5)

    def close(self):
        self.conn.disconnect(self._handler)
        self.smart.close()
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
        self._state = self.conn.state

    def _reconnected(self):
        self.watching.send(self.smart.later)
