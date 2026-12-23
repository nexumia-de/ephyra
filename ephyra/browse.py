"""The library: a sidebar with Home, Downloads, Favorites and the user's
libraries, and the page of the chosen one."""
from gi.repository import Adw, Gtk, Pango

from phosh_toolkit import closing, route
from phosh_toolkit.widgets import weakly

from ephyra import widgets
from ephyra.connection import CONNECTING, OFFLINE
from ephyra.downloads_page import DownloadsPage
from ephyra.favorites_view import FavoritesView
from ephyra.genres import GenreSection
from ephyra.home import HomeView
from ephyra.library import (LIBRARY_TYPES, LibraryView, SortActions, SortSection,
                            filtered, latest, options, sort_menu)
from ephyra.main_menu import main_menu_button
from ephyra.refresh import Fresh

NOT_OFFLINE = "Not available offline"
SORT_AND_FILTER = "Sort and Filter"
# The sidebar's rows above the libraries: key, title, icon.
PLACES = (("home", "Home", "go-home-symbolic"),
          ("downloads", "Downloads", "folder-download-symbolic"),
          ("favorites", "Favorites", "starred-symbolic"))


def state_text(conn):
    return {route.LOCAL: "Home network", route.REMOTE: "Remote",
            CONNECTING: "Connecting…", OFFLINE: "Offline"}[conn.state]


def _names(views):
    """What the sidebar shows of the libraries."""
    return [(v["Id"], v["Name"], v.get("CollectionType")) for v in views]


class MainPage(Adw.NavigationPage):
    def __init__(self, window):
        super().__init__(title=window.app_name, tag="library")
        self.window = window
        self.conn = window.connection
        self.views = []
        self.content_pages = {}
        # The sidebar shows the libraries remembered from the last visit,
        # and Home and Downloads from the phone (docs/downloads.md).
        self.offline_mode = False
        # One /UserViews request at a time: the first route found during
        # sign-in used to send a second one (#21).
        self._views_pending = False

        # Sidebar
        self.sidebar_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.sidebar_list.add_css_class("navigation-sidebar")
        self.sidebar_list.add_css_class("ephyra-sidebar")
        self.sidebar_list.connect("row-activated", self._on_row)
        self.sidebar_title = Adw.WindowTitle(title=window.app_name)
        header = Adw.HeaderBar(title_widget=self.sidebar_title)
        header.pack_end(main_menu_button())
        sidebar_view = Adw.ToolbarView()
        sidebar_view.add_top_bar(header)
        sidebar_view.set_content(Gtk.ScrolledWindow(
            child=self.sidebar_list, hscrollbar_policy=Gtk.PolicyType.NEVER))
        sidebar = Adw.NavigationPage(title=window.app_name, child=sidebar_view,
                                     tag="sidebar")

        # Content
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.banner = Adw.Banner(button_label="Try Again")
        self.banner.connect("button-clicked", lambda *_: self.conn.resolve())
        self.search = Gtk.Button(icon_name="system-search-symbolic",
                                 tooltip_text="Search")
        self.search.update_property([Gtk.AccessibleProperty.LABEL], ["Search"])
        # The action alone says whether the button is on: GTK overwrites
        # the button's own state when it gets into the window (#164).
        self.search_action = window.get_application().lookup_action("search")
        self.search.set_action_name("app.search")
        search = self.search
        # Sort order and filters of the library on screen (library.py).
        # The page holds them (docs/closed-pages.md).
        self.sort_actions = SortActions(self.conn, weakly(self._on_sort_changed))
        self.insert_action_group("library", self.sort_actions)
        self.sort_by = SortSection()
        self.genres = GenreSection(self.conn)
        self.sort_button = Gtk.MenuButton(
            icon_name="view-sort-descending-symbolic",
            menu_model=sort_menu(self.sort_by, self.genres),
            tooltip_text=SORT_AND_FILTER, visible=False)
        self.sort_button.update_property([Gtk.AccessibleProperty.LABEL],
                                         [SORT_AND_FILTER])
        # With the active genre of a library as subtitle.
        self.content_title = Adw.WindowTitle(title="Home")
        self.content_header = Adw.HeaderBar(title_widget=self.content_title)
        self.content_header.pack_end(search)
        self.content_header.pack_end(self.sort_button)
        content_view = Adw.ToolbarView()
        content_view.add_top_bar(self.content_header)
        content_view.add_top_bar(self.banner)
        content_view.set_content(self.stack)
        # One Try Again per error: the banner hides while an error page
        # with its own button is shown.
        self.stack.connect("notify::visible-child", self._update_banner)
        self.content = Adw.NavigationPage(title="Home", child=content_view,
                                          tag="content")

        self.split = Adw.NavigationSplitView(sidebar=sidebar,
                                             content=self.content,
                                             show_content=True)
        self.set_child(self.split)
        self._state_handler = self.conn.connect("state-changed", self._on_state)
        self._on_state()
        # Offline, Search depends on what is on the phone.
        self._local_handlers = [(source, source.connect("changed", self._update_search))
                                for source in (window.offline.downloads, window.offline.videos)]
        self.reload()

    def close(self):
        """Replaced (signed out): no more requests for this page. It used
        to load the libraries again on the next route change and sign out
        a second time (#21)."""
        if self._state_handler:
            self.conn.disconnect(self._state_handler)
            self._state_handler = 0
        for source, handler in self._local_handlers:
            source.disconnect(handler)
        self._local_handlers = []

    # --- sidebar -------------------------------------------------------

    def reload(self):
        """Fetch the libraries, then show Home."""
        if self._views_pending:
            return
        self._views_pending = True
        self.conn.call(self.conn.jellyfin.views, self._on_views)

    def _on_views(self, views, error):
        self._views_pending = False
        if self.window.main is not self:
            return              # signed out meanwhile
        offline = self.window.offline
        if error is not None:
            if offline.offline and offline.has_local():
                self._enter_offline()
                return
            self._show_error(error, self.reload)
            return
        self.offline_mode = False
        self._set_views(views or [])
        self.show("home")
        self._on_state()

    def _set_views(self, views):
        """The server's libraries: in the sidebar, kept for the next
        start without it, and on Home, which has a section for each."""
        if _names(views) != _names(self.views) and "home" in self.content_pages:
            self.content_pages["home"].outdate()
        self.views = views
        index = self.window.offline.index
        index.views = views
        index.save()
        self._build_sidebar()

    def refresh(self, done):
        """The Refresh command: the libraries of the sidebar, then the
        page on screen; the others load when they are opened.
        done(error)."""
        if self._views_pending:
            return
        self._views_pending = True

        def loaded(views, error):
            self._views_pending = False
            if self.window.main is not self:
                return          # signed out meanwhile
            if error is not None:
                done(error)
                return
            key = self.stack.get_visible_child_name()
            if key == "error" or self.offline_mode:
                self._on_views(views, None)
                done(None)
                return
            if _names(views) != _names(self.views):
                self._set_views(views)
                if key in self._keys():
                    self._select(key)
                else:
                    self.show("home")
            self.genres.forget()
            for page in self.content_pages.values():
                if isinstance(page, Fresh):
                    page.outdate()
            page = self.stack.get_visible_child()
            if isinstance(page, Fresh):
                page.refresh(done)
            else:
                done(None)
        self.conn.call(self.conn.jellyfin.views, loaded)

    def _enter_offline(self):
        """No server: Downloads is the first page, the libraries stay in
        the sidebar but can't be opened."""
        self.offline_mode = True
        self.views = self.window.offline.index.views
        self._build_sidebar()
        self.show("downloads" if self.window.offline.downloads.has_downloads() else "home")
        self._on_state()

    def _build_sidebar(self):
        while row := self.sidebar_list.get_row_at_index(0):
            self.sidebar_list.remove(row)
        for key, title, icon in PLACES:
            self._add_row(icon, title, key)
        for view in self.views:
            row = self._add_row(widgets.icon_for(view), view["Name"], view["Id"])
            if self.offline_mode:
                row.set_sensitive(False)
                row.set_tooltip_text(NOT_OFFLINE)
        self.sidebar_list.select_row(self.sidebar_list.get_row_at_index(0))

    def _add_row(self, icon, title, key):
        box = Gtk.Box(spacing=12)
        box.append(Gtk.Image(icon_name=icon))
        box.append(Gtk.Label(label=title, xalign=0,
                             ellipsize=Pango.EllipsizeMode.END))
        row = Gtk.ListBoxRow(child=box)
        row.key = key
        self.sidebar_list.append(row)
        return row

    def _keys(self):
        """What the rows of the sidebar open, in their order."""
        return [name for name, *_ in PLACES] + [v["Id"] for v in self.views]

    def _select(self, key):
        row = self.sidebar_list.get_row_at_index(self._keys().index(key))
        if row:
            self.sidebar_list.select_row(row)

    def _on_row(self, listbox, row):
        self.show(row.key)
        self.split.set_show_content(True)

    def show(self, key, newest=False):
        """Show "home", "downloads", "favorites" or a library by id; with `newest`
        ("Show All" of its newest items on Home) the newest first and
        unfiltered, for this visit only: its own order is kept."""
        places = {name: title for name, title, _ in PLACES}
        self._select(key)
        library = key not in places
        if library:
            view = next(v for v in self.views if v["Id"] == key)
            opts = latest(view) if newest else options(self.conn.account, view)
        if key not in self.content_pages:
            if key == "home":
                page = HomeView(self.window, self)
            elif key == "downloads":
                page = DownloadsPage(self.window)
            elif key == "favorites":
                page = FavoritesView(self.window)
            else:
                page = LibraryView(self.window, view, opts)
            self.content_pages[key] = page
            self.stack.add_named(page, key)
            if isinstance(page, Gtk.Stack):
                page.connect("notify::visible-child", self._update_banner)
        elif library:
            self.content_pages[key].show_options(opts)
        page = self.content_pages[key]
        if key == "favorites" or (isinstance(page, Fresh) and page.stale):
            page.refresh()
        self.stack.set_visible_child_name(key)
        self.sort_button.set_visible(library)
        title = view["Name"] if library else places[key]
        self.content.set_title(title)
        self.content_title.set_title(title)
        self.content_title.set_subtitle("")
        if library:
            self.sort_by.show(view)
            self.sort_actions.show(key, opts)
            self.genres.show(key, LIBRARY_TYPES.get(view.get("CollectionType")),
                             opts["genre"])
            self._update_filtered(opts)

    def _update_filtered(self, opts):
        """The sort button stands out while a filter is on; the header
        names the genre."""
        self.content_title.set_subtitle(opts["genre"])
        on = filtered(opts)
        if on:
            self.sort_button.add_css_class("accent")
        else:
            self.sort_button.remove_css_class("accent")
        tip = f"{SORT_AND_FILTER} (Filtered)" if on else SORT_AND_FILTER
        self.sort_button.set_tooltip_text(tip)
        self.sort_button.update_property([Gtk.AccessibleProperty.LABEL], [tip])

    def _on_sort_changed(self, key, opts):
        self._update_filtered(opts)
        page = self.content_pages.get(key)
        if page is not None:
            page.show_options(opts)

    def _show_error(self, error, retry):
        widgets.show_load_error(self.stack, "Can\u2019t Load Your Libraries",
                                error, retry)

    def _showing_error(self):
        """Whether the content is an error page with its own Try Again."""
        if self.stack.get_visible_child_name() == "error":
            return True
        page = self.stack.get_visible_child()
        return isinstance(page, Gtk.Stack) and page.get_visible_child_name() == "error"

    def _update_banner(self, *_):
        if closing.closed(self):
            return              # a library's late answer changed its page
        self.banner.set_revealed(self.conn.state == OFFLINE
                                 and not self._showing_error())

    def _update_search(self, *_):
        """Offline, search finds what is on the phone (offline/search.py)."""
        searchable = self.conn.state != OFFLINE or self.window.offline.has_local()
        self.search_action.set_enabled(searchable)
        self.search.set_tooltip_text("Search" if searchable else NOT_OFFLINE)

    def _on_state(self, *_):
        server = self.conn.account.server_name or "Jellyfin"
        self.sidebar_title.set_subtitle(f"{server} · {state_text(self.conn)}")
        offline = self.conn.state == OFFLINE
        self._update_search()
        if offline:
            if self.window.offline.downloads.has_downloads():
                self.banner.set_title("Offline · Showing downloads")
            elif self.window.offline.has_local():
                self.banner.set_title("Offline · Showing videos on this device")
            else:
                self.banner.set_title("Can\u2019t reach the server")
            if self.window.offline.has_local() and not self.offline_mode:
                self._enter_offline()
        self._update_banner()
        if not offline:
            if self.conn.state != CONNECTING and (not self.views or self.offline_mode):
                self.reload()
