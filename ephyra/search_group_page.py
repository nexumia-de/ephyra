""""Show All" of a group of search results: a page with all its hits,
loaded a page at a time (docs/design.md, rule 4)."""
from gi.repository import Adw, Gio, Gtk

from ephyra import search_groups, widgets

PAGE = 100


class SearchGroupPage(Adw.NavigationPage):
    def __init__(self, window, term, group):
        super().__init__(title=group.title, tag="search-group")
        self.window, self.term, self.group = window, term, group
        self.store = Gio.ListStore.new(widgets.Item)
        self.loading = False
        self._asked = len(group.found)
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
        self.set_child(view)
        self._add(group.found)
        # A tall window may show all of the first hits without scrolling.
        self.load_more()

    def _on_edge(self, _scrolled, position):
        if position == Gtk.PositionType.BOTTOM:
            self.load_more()

    def _complete(self):
        return self._asked >= self.group.total

    def _add(self, items):
        """More of the server's hits; after its last one, the phone's."""
        if self._complete():
            items = items + self.group.phone
        self.store.splice(self.store.get_n_items(), 0,
                          [widgets.Item(data) for data in items])

    def load_more(self):
        if self.loading or self._complete():
            return
        self.loading = True
        jellyfin, start = self.window.connection.jellyfin, self._asked
        self.window.connection.call(
            lambda: search_groups.ask(jellyfin, self.term, self.group.kind,
                                      start, PAGE),
            self._on_loaded)

    def _on_loaded(self, result, error):
        self.loading = False
        if error is not None:
            self.window.toast(str(error))
            return
        items = (result or {}).get("Items") or []
        # Nothing more although the total promised it: the library changed.
        self._asked = self._asked + len(items) if items else self.group.total
        self._add(items)
