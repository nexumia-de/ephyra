"""After an upload (docs/uploads.md#on-the-server): ask the server for a
scan and look for the videos until it lists them; the matching then hands
over what the phone kept (server.look_up). No GTK."""
import logging

from gi.repository import GLib
from phosh_toolkit import tasks

from ephyra.videos.uploads import UPLOADED

log = logging.getLogger("ephyra.uploads")

# Seconds between the looks: a requested scan takes seconds to minutes,
# Jellyfin's real-time monitoring waits 60 s after the last change. What
# is not there after the last one is found at the next start or reconnect.
LOOKS = (15, 60, 120, 300, 900, 1800, 3600)


class AfterUpload:
    def __init__(self, connection, uploads, match):
        self.conn, self.uploads, self.match = connection, uploads, match
        self._timer = 0
        self._look = 0
        self._handler = uploads.connect("finished", self._on_finished)

    def close(self):
        self.uploads.disconnect(self._handler)
        self._stop()

    def _stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _on_finished(self, _uploads, _names):
        def asked(started, error):
            if error is not None:
                log.info("library scan not started: %s", error)
            elif not started:
                log.info("no administrator: the server scans by itself")
        # Not Connection.call: a scan is never asked for twice.
        tasks.run(self.conn.jellyfin.refresh_library, asked)
        self._look = 0
        self._later()

    def _later(self):
        self._stop()
        if self._look < len(LOOKS):
            self._timer = GLib.timeout_add_seconds(LOOKS[self._look], self._on_timer)
            self._look += 1

    def _on_timer(self):
        self._timer = 0
        jobs = self.uploads.jobs()
        if any(self.uploads.state(i, jobs)[0] == UPLOADED for i in self.uploads.uploaded):
            self.match()
            self._later()
        return GLib.SOURCE_REMOVE
