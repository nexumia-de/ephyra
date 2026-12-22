"""The search page: the server's library, and the videos only on the
phone with it; offline, what is on the phone
(docs/local-videos.md#search)."""
from gi.repository import Adw, Gio, Gtk

from ephyra import widgets
from ephyra.offline import search as phone_search


class SearchPage(Adw.NavigationPage):
    def __init__(self, window):
        super().__init__(title="Search", tag="search")
        self.window = window
        self.entry = Gtk.SearchEntry(hexpand=True,
                                     placeholder_text="Search Library")
        self.entry.connect("search-changed", self._on_changed)
        self.entry.connect("activate", self._on_changed)
        header = Adw.HeaderBar(title_widget=Adw.Clamp(maximum_size=400,
                                                      child=self.entry))
        self.store = Gio.ListStore.new(widgets.Item)
        self.stack = Gtk.Stack()
        self.start = Adw.StatusPage(icon_name="system-search-symbolic",
                                    title="Search Your Library")
        self._show_mode()
        self.stack.add_named(self.start, "start")
        self.stack.add_named(Adw.StatusPage(
            icon_name="system-search-symbolic", title="No Results",
            description="Try a different search"), "empty")
        self.stack.add_named(widgets.loading_page(), "loading")
        grid = widgets.CardGrid(window.images, self.store, window.show_item)
        self.stack.add_named(Gtk.ScrolledWindow(
            child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER), "results")
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        self.set_child(view)
        self.connect("shown", self._on_shown)
        self._generation = 0

    def _show_mode(self):
        """Offline the field says it searches the phone."""
        offline = self.window.offline.offline
        self.entry.set_placeholder_text("Search This Phone" if offline else "Search Library")
        self.start.set_description("Offline · Finds downloads and videos on this phone"
                                   if offline else None)

    def _on_shown(self, *_):
        self._show_mode()
        self.entry.grab_focus()

    def _on_changed(self, *_):
        self._show_mode()
        term = self.entry.get_text().strip()
        self._generation += 1
        if len(term) < 2:
            self.stack.set_visible_child_name("start")
            return
        offline = self.window.offline
        if offline.offline:
            self._show(phone_search.on_phone(offline, term, downloads=True))
            return
        self.stack.set_visible_child_name("loading")
        generation = self._generation
        jellyfin = self.window.connection.jellyfin

        def search():
            return jellyfin.items(
                search=term, recursive=True, limit=60,
                types="Movie,Series,Episode,MusicAlbum,Audio,BoxSet")

        def done(result, error):
            if generation != self._generation:
                return
            # Videos only on the phone follow the server's results; those
            # it may have are left out until it said which it has. Without
            # an answer, everything on the phone.
            alone = error is not None
            mine = phone_search.on_phone(offline, term, downloads=alone,
                                         videos=alone or offline.videos_matched)
            if error is not None:
                self.window.toast(str(error))
                if not mine:
                    self.stack.set_visible_child_name("start")
                    return
            self._show(((result or {}).get("Items") or []) + mine)

        self.window.connection.call(search, done)

    def _show(self, items):
        self.store.remove_all()
        for data in items:
            self.store.append(widgets.Item(data))
        self.stack.set_visible_child_name(
            "results" if self.store.get_n_items() else "empty")
