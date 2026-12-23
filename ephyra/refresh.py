"""Pages that stay right while the app is open (docs/design.md, rule 10):
after a played mark, a star or watching something, when they are opened
or the window is looked at again after a while, when the connection is
back, and with the Refresh command."""
import time

from gi.repository import GLib, Gtk

from ephyra import errors
from ephyra.connection import OFFLINE

# Seconds after which an answer of the server is asked for again when
# the page is opened or the window becomes active.
STALE = 5 * 60


def clock():
    """Seconds that go on while the phone sleeps, unlike time.monotonic()."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Fresh:
    """A page with the server's items. refresh() loads them again without
    the loading page: what is there stays, also after an error, and with
    it the scroll position. The page calls asked() with every request and
    answered() with its result."""

    asked_at = None
    # Shows an error or only what is on the phone: loads again as soon as
    # the server is back.
    wanting = False

    def refresh(self, done=None):
        """done(error) once the answer is shown; not called when another
        request replaced this one."""
        raise NotImplementedError

    def asked(self):
        self.asked_at = clock()

    def answered(self, error=None, alone=False, done=None):
        """`alone`: made without the server."""
        self.wanting = error is not None or alone
        if done is not None:
            done(error)

    def outdate(self):
        """Load again the next time the page is opened."""
        self.asked_at = None

    @property
    def stale(self):
        return self.asked_at is None or clock() - self.asked_at > STALE


class Refresher:
    """Decides which pages of the window load again, and when."""

    def __init__(self, window):
        self.window = window
        window.nav.connect("notify::visible-page", lambda *_: self.look())
        window.connect("notify::is-active", self._on_active)

    # --- the pages ---------------------------------------------------------

    def shown(self):
        """The page on screen, or None when it is not a Fresh one."""
        page = self.window.nav.get_visible_page()
        if page is not None and page is self.window.main:
            page = page.stack.get_visible_child()
        # A genre's page (LibraryPage) holds the library's grid.
        page = getattr(page, "library", page)
        return page if isinstance(page, Fresh) else None

    def _open(self):
        """Every open page, the ones of the sidebar included."""
        stack = self.window.nav.get_navigation_stack()
        pages = [stack.get_item(i) for i in range(stack.get_n_items())]
        pages = [getattr(page, "library", page) for page in pages]
        if self.window.main:
            pages += self.window.main.content_pages.values()
        return [page for page in pages if isinstance(page, Fresh)]

    # --- when --------------------------------------------------------------

    def changed(self, but=None):
        """Played marks, positions or stars changed. The pages one can go
        back to load again now, the sidebar's others when they are opened.
        `but`: a page that shows the change already."""
        if self.window.offline is None:
            return GLib.SOURCE_REMOVE
        main = self.window.main
        places = main.content_pages if main else {}
        # Home shows marks and positions and is where most visits end.
        later = [page for key, page in places.items() if key != "home"
                 and page is not main.stack.get_visible_child()]
        for page in self._open():
            if page in later:
                page.outdate()
            elif page is not but:
                page.refresh()
        return GLib.SOURCE_REMOVE

    def look(self):
        """The page on screen was opened, or the window became active."""
        page = self.shown()
        if page is not None and page.stale and self.window.offline is not None \
                and not self.window.offline.offline:
            page.refresh()

    def _on_active(self, window, _pspec):
        if window.is_active():
            self.look()

    def reconnected(self, sent):
        """The server is back. `sent`: it was told what had been watched
        meanwhile."""
        if self.window.offline is None:
            return
        for page in self._open():
            if sent or page.wanting:
                page.refresh()

    def refresh(self):
        """The Refresh command: the page on screen; on the main page the
        libraries of the sidebar too."""
        window = self.window
        page = self.shown()
        on_main = window.main is not None \
            and window.nav.get_visible_page() is window.main
        if window.offline is None or not (page or on_main):
            return
        if window.connection.state == OFFLINE:
            # Look for the server first; reconnected() then loads the page.
            if page is not None:
                page.wanting = True
            window.connection.resolve(
                lambda error: window.toast(errors.message(error)) if error else None)
            return

        def done(error):
            window.toast("Refreshed" if error is None else errors.message(error))
        if on_main:
            window.main.refresh(done)
        else:
            page.refresh(done)
