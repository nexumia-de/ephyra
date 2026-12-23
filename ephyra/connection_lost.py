"""The player's "Connection Lost" page: Try Again, and going on by itself
once the server answers again (docs/playback.md#connection-lost)."""
import logging

from gi.repository import Adw, GLib, Gtk

from phosh_toolkit import route
from phosh_toolkit.http import PROXY_LOGIN

from ephyra.connection import CONNECTING, OFFLINE

log = logging.getLogger("ephyra.player")

LOOK_EVERY = 10    # seconds between looks for the server while the page shows


def page(description, retry):
    status = Adw.StatusPage(icon_name="network-offline-symbolic",
                            title="Connection Lost", description=description)
    button = Gtk.Button(label="Try Again", halign=Gtk.Align.CENTER)
    button.add_css_class("pill")
    button.add_css_class("suggested-action")
    button.connect("clicked", lambda *_: retry())
    status.set_child(button)
    return status


class ConnectionWait:
    """Calls `found()` once when the server can be reached again."""

    def __init__(self, conn, found):
        self.conn = conn
        self._found = found
        self._handler = self._timer = 0
        # A server that answers while its stream keeps failing must not
        # be asked for streams forever: without a real interruption there
        # is one try by itself until something played again.
        self._tried = False
        self._was_offline = False

    @property
    def waiting(self):
        return bool(self._handler)

    def played(self):
        self._tried = False

    def start(self):
        self.stop()
        self._was_offline = self.conn.state == OFFLINE
        self._handler = self.conn.connect("state-changed", self._on_state)
        # The network of a phone reports its changes; a server that comes
        # back does not.
        self._timer = GLib.timeout_add_seconds(LOOK_EVERY, self._look)
        if self.conn.state not in (OFFLINE, CONNECTING):
            # Nobody noticed yet: is the server really gone?
            self.conn.resolve()

    def stop(self):
        if self._handler:
            self.conn.disconnect(self._handler)
            GLib.source_remove(self._timer)
        self._handler = self._timer = 0

    def _look(self):
        # A proxy that wants its login would open its page every time.
        if self.conn.state == OFFLINE and \
                getattr(self.conn.error, "kind", None) != PROXY_LOGIN:
            self.conn.resolve()
        return GLib.SOURCE_CONTINUE

    def _on_state(self, *_):
        if self.conn.state == OFFLINE:
            self._was_offline = True
        elif self.conn.state in (route.LOCAL, route.REMOTE) and \
                (self._was_offline or not self._tried):
            log.info("the server is back: going on")
            self._tried = True
            self.stop()
            self._found()
