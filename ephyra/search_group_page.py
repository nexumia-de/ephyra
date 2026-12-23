""""Show All" of a group of search results: a page with all its hits,
loaded a page at a time (docs/design.md, rule 4)."""
from gi.repository import Adw, Gio, Gtk
from phosh_toolkit import closing

from ephyra import errors, search_groups, widgets
from ephyra.refresh import Fresh

PAGE = 100


class SearchGroupPage(Fresh, Adw.NavigationPage):
    def __init__(self, window, term, group):
        super().__init__(title=group.title, tag="search-group")
        self.window, self.term, self.group = window, term, group
        self.store = Gio.ListStore.new(widgets.Item)
        self.loading = False
        self._asked, self._total = len(group.found), group.total
        # The same 12 px side margins as a library's grid.
        grid = widgets.CardGrid(window.images, self.store, window.show_item,
                                group.shape)
        grid.set_margin_start(12)
        grid.set_margin_end(12)
        scrolled = Gtk.ScrolledWindow(child=grid,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        scrolled.connect("edge-reached", self._on_edge)
        view = Adw.ToolbarView(content=scrolled)
        view.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(
            title=group.title, subtitle=f"“{term}”")))
        # Without it a window that shows all cards so far, and so cannot
        # scroll, could not ask again.
        self.banner = Adw.Banner(button_label="Try Again", use_markup=False)
        self.banner.connect("button-clicked", lambda *_: self.load_more())
        view.add_top_bar(self.banner)
        self.set_child(view)
        self._generation = 0
        self.asked()
        self._add(group.found)
        # A tall window may show all of the first hits without scrolling.
        self.load_more()

    def _on_edge(self, _scrolled, position):
        if position == Gtk.PositionType.BOTTOM:
            self.load_more()

    def _complete(self):
        return self._asked >= self._total

    def _add(self, items):
        """More of the server's hits; after its last one, the phone's."""
        if self._complete():
            items = items + self.group.phone
        self.store.splice(self.store.get_n_items(), 0,
                          [widgets.Item(data) for data in items])

    def refresh(self, done=None):
        """The hits shown so far again, in one request."""
        if self.window.offline.offline:
            self.answered(alone=True, done=done)
            return
        self.asked()
        self._generation += 1
        generation = self._generation
        self.loading = True
        jellyfin = self.window.connection.jellyfin

        def loaded(result, error):
            if generation != self._generation or closing.closed(self):
                return
            self.loading = False
            if error is None:
                items = result.get("Items") or []
                self._asked = len(items)
                self._total = result.get("TotalRecordCount", 0) if items else 0
                phone = self.group.phone if self._complete() else []
                widgets.update_store(self.store, items + phone)
            self.answered(error, done=done)
        self.window.connection.call(
            lambda: search_groups.ask(jellyfin, self.term, self.group.kind,
                                      0, max(self._asked, PAGE)) or {}, loaded)

    def load_more(self):
        if self.loading or self._complete():
            return
        self.loading = True
        self.banner.set_revealed(False)
        jellyfin, start = self.window.connection.jellyfin, self._asked
        generation = self._generation
        self.window.connection.call(
            lambda: search_groups.ask(jellyfin, self.term, self.group.kind,
                                      start, PAGE),
            lambda result, error: self._on_loaded(generation, result, error))

    def _on_loaded(self, generation, result, error):
        if generation != self._generation or closing.closed(self):
            return
        self.loading = False
        if error is not None:
            self.banner.set_title(errors.message(error))
            self.banner.set_revealed(True)
            return
        result = result or {}
        items = result.get("Items") or []
        self._asked += len(items)
        # Nothing more although the total promised it: the library changed.
        self._total = result.get("TotalRecordCount", self._total) if items else self._asked
        self._add(items)
