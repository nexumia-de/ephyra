"""Everything offline of one signed-in server, as the window holds it:
downloads, local pages, watching and smart downloads
(docs/downloads.md)."""
from phosh_toolkit import route

from ephyra.connection import OFFLINE
from ephyra.offline.catalog import Catalog
from ephyra.offline.manager import Downloads
from ephyra.offline.smart_run import SmartRunner
from ephyra.offline.watching import Watching


class Offline:
    def __init__(self, connection):
        self.conn = connection
        self.downloads = Downloads(connection)
        self.index = self.downloads.index
        self.catalog = Catalog(self.index)
        self.watching = Watching(self.downloads)
        self.smart = SmartRunner(self.downloads, self.watching)
        self._state = connection.state
        self._handler = connection.connect("state-changed", self._on_state)

    def start(self):
        self.downloads.start()
        if self.conn.state in (route.LOCAL, route.REMOTE):
            self._reconnected()
        else:
            # At start: once the route is found the state changes.
            self.smart.later(5)

    def close(self):
        self.conn.disconnect(self._handler)
        self.smart.close()
        self.downloads.close()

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
