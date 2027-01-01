from gi.repository import Adw, GLib, Gtk
from phosh_toolkit import closing, proxy_login
from phosh_toolkit.proxy import MediaProxy

from ephyra import NAME, text, upload_actions
from ephyra import connection as connection_module
from ephyra.browse import MainPage
from ephyra.detail import DetailPage
from ephyra.favorites_view import FavoritesShelf
from ephyra.images import Images
from ephyra.library_page import LibraryPage
from ephyra.offline.service import Offline
from ephyra.player import PlayerPage
from ephyra.refresh import Refresher
from ephyra.search_page import SearchPage
from ephyra.setup import SetupPage
from ephyra.shelf_page import ShelfPage
from ephyra.start_page import StartPage


class Window(Adw.ApplicationWindow):
    def __init__(self, app, connection):
        super().__init__(application=app, default_width=1000,
                         default_height=700, title=NAME)
        # Breakpoints need a minimum size (phosh-toolkit adaptive rules).
        self.set_size_request(360, 294)
        self.app_name = NAME
        self.app_icon = app.get_application_id()
        self.connection = connection
        self.images = Images(connection)
        self.proxy = MediaProxy(connection.forward)
        # A video playing when the route changes (Wi-Fi gone) moves to the
        # new address (phosh-toolkit docs/shared-connection.md).
        self.proxy.follow(connection)
        self.main = None
        # The toast of the last played mark, and the mark being written or
        # taken back on the server (detail_marks.py).
        self.mark_toast = None
        self.marking = None
        # Downloads, watching and smart downloads of the signed-in server
        # (docs/downloads.md); made when the library opens.
        self.offline = None
        self.nav = Adw.NavigationView()
        # Closed pages and dialogs lose their content; a late answer asks
        # closing.closed() first (docs/closed-pages.md).
        self.closer = closing.Closer("ephyra")
        self.closer.follow(self, self.nav)
        self.refresher = Refresher(self)
        self.toasts = Adw.ToastOverlay(child=self.nav)
        self.set_content(self.toasts)

        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 600sp"))
        breakpoint.connect("apply", lambda *_: self._collapse(True))
        breakpoint.connect("unapply", lambda *_: self._collapse(False))
        self.add_breakpoint(breakpoint)
        self._collapsed = False

        connection.connect("signed-out", self._on_signed_out)
        connection.connect("proxy-login", self._on_proxy_login)
        connection.connect("login-read", self._on_login_read)
        if connection.reading_login:
            self.nav.replace([self._start_page()])
        else:
            self._on_login_read(connection)
        self.connect("close-request", lambda *_: self.proxy.stop())
        self.connect("destroy", lambda *_: self._close_main())
        self.connect("destroy", lambda *_: self._stop_offline())

    def _collapse(self, collapsed):
        self._collapsed = collapsed
        if self.main:
            self.main.split.set_collapsed(collapsed)

    def toast(self, message):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(message)))

    # --- pages -------------------------------------------------------

    def _start_page(self):
        return StartPage(self, self.connection.read_login, self.show_setup)

    def _on_login_read(self, connection):
        """The keyring has answered at the start, maybe only once its unlock
        prompt was (docs/connection.md#the-start-and-sign-out)."""
        if connection.signed_in:
            # First: the route may have been looked for, in vain, without
            # the certificate.
            connection.resolve()
            self.show_library()
        elif connection.keyring_failed:
            page = self.nav.get_visible_page()
            if not isinstance(page, StartPage):
                page = self._start_page()
                self.nav.replace([page])
            page.show_failed()
        else:
            self.show_setup()

    def show_setup(self):
        self._close_main()
        self._stop_offline()
        self.closer.replace(self.nav, [SetupPage(self)])

    def _start_offline(self):
        if self.offline is None:
            self.offline = Offline(self.connection)
            self.images.local = self.offline.local_image
            self.offline.downloads.connect(
                "message", lambda _d, text: self.toast(text))
            self.offline.uploads.connect("finished", lambda _u, names: self.toast(
                upload_actions.finished_text(names)))
            self.offline.on_reconnected = self.refresher.reconnected
            self.offline.start()

    def _stop_offline(self):
        if self.offline is not None:
            self.offline.close()
            self.offline = None
            self.images.local = None

    def show_library(self):
        self._close_main()
        self._start_offline()
        self.main = MainPage(self)
        self.main.split.set_collapsed(self._collapsed)
        self.closer.replace(self.nav, [self.main])

    def _close_main(self):
        if self.main:
            self.main.close()
        self.main = None

    def show_view(self, index):
        """Home (0) or the n-th library of the sidebar."""
        if not self.main:
            return
        self.nav.pop_to_page(self.main)
        keys = ["home"] + [v["Id"] for v in self.main.views]
        if 0 <= index < len(keys):
            self.main.show(keys[index])
            self.main.split.set_show_content(True)

    def show_downloads(self):
        """The Downloads page (Ctrl+D)."""
        if not self.main:
            return
        self.nav.pop_to_page(self.main)
        self.main.show("downloads")
        self.main.split.set_show_content(True)

    def show_search(self):
        if self.main and not isinstance(self.nav.get_visible_page(), SearchPage):
            self.nav.push(SearchPage(self))

    def show_shelf(self, title):
        """All cards of a Home section (ShelfPage)."""
        self.nav.push(ShelfPage(self, title))

    def show_favorites(self, group):
        """All favourites of one kind (favorites.Group)."""
        self.nav.push(FavoritesShelf(self, group))

    def show_genre(self, kind, genre):
        """Everything of a genre; `kind`: a CollectionType (genres.py)."""
        self.nav.push(LibraryPage(self, kind, genre))

    def show_item(self, item):
        if item.get("Type") == "CollectionFolder" and self.main:
            self.nav.pop_to_page(self.main)
            self.main.show(item["Id"])
            self.main.split.set_show_content(True)
            return
        self.nav.push(DetailPage(self, item))

    def play(self, item, start=0, queue=None):
        """`queue`: the album's tracks (TrackQueue), played on after it."""
        if item.get("MediaType") not in ("Video", "Audio"):
            self.show_item(item)
            return
        self.nav.push(PlayerPage(self, item, start, queue=queue))

    def play_instead(self, page, item, start=None, **carry):
        """The next episode or track in place of the player `page`,
        without an animation: back from it still leads to the page before.
        `start`: the episode's resume position if None. `carry`: the
        rotation of the player before, the album's queue (PlayerPage)."""
        stack = self.nav.get_navigation_stack()
        pages = [stack.get_item(i) for i in range(stack.get_n_items())]
        pages = [p for p in pages if p is not page]
        if start is None:
            start = text.resume_seconds(item)
        pages.append(PlayerPage(self, item, start, **carry))
        self.closer.replace(self.nav, pages)

    def after_playback(self, item):
        """Positions and played marks changed: reload the pages that show
        them, once the player is gone."""
        self.marks_changed(500)

    def marks_changed(self, delay=0):
        """Played marks changed (after watching, or marked on a page):
        reload every page that shows them (refresh.py), and let smart
        downloads see them."""
        GLib.timeout_add(delay, self.refresher.changed)
        if self.offline is not None:
            self.offline.smart.later()

    def favorites_changed(self, item_id):
        """An item got a star or lost it. Its own page shows that, but the
        answer may come after it was left."""
        page = self.nav.get_visible_page()
        own = getattr(page, "item", {}).get("Id") == item_id
        self.refresher.changed(but=page if own else None)

    def refresh(self):
        """The Refresh command (F5)."""
        self.refresher.refresh()

    def _on_proxy_login(self, connection, url):
        """The reverse proxy in front of the server wants its own login
        (again): show its page (docs/connection.md)."""
        if connection.signed_in:
            proxy_login.sign_in(self.nav, connection, connection.jellyfin.http,
                                connection.proxy_cookies,
                                connection_module.probe_through, url,
                                certificate_hosts_extra=connection.account
                                .certificate_hosts)

    def _on_signed_out(self, *_):
        self.show_setup()
        self.toast("The server signed you out. Please sign in again.")
