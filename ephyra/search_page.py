"""The search page: the server's library, and the videos only on the
phone with it; offline, what is on the phone
(docs/local-videos.md#search). Two lines of each kind under a heading
(docs/design.md, rule 4)."""
from gi.repository import Adw, GObject, Gtk

from ephyra import search_groups, widgets
from ephyra.card_rows import CardRows
from ephyra.offline import search as phone_search
from ephyra.search_group_page import SearchGroupPage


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
        self.groups = []
        self.stack = Gtk.Stack()
        self.start = Adw.StatusPage(icon_name="system-search-symbolic",
                                    title="Search Your Library")
        self._show_mode()
        self.stack.add_named(self.start, "start")
        self.stack.add_named(Adw.StatusPage(
            icon_name="system-search-symbolic", title="No Results",
            description="Try a different search"), "empty")
        self.stack.add_named(widgets.loading_page(), "loading")
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        self.set_child(view)
        self.connect("shown", self._on_shown)
        self._generation = 0

    def _show_mode(self):
        """Offline the field says it searches the phone."""
        offline = self.window.offline.offline
        self.entry.set_placeholder_text("Search This Device" if offline else "Search Library")
        self.start.set_description("Offline · Finds downloads and videos on this device"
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
            self._show(term, {}, phone_search.on_phone(offline, term, downloads=True))
            return
        self.stack.set_visible_child_name("loading")
        generation = self._generation
        jellyfin = self.window.connection.jellyfin
        answers = {}

        def search():
            return search_groups.fetch(
                jellyfin, term, answers, lambda: generation == self._generation)

        def done(_result, error):
            if generation != self._generation:
                return
            # Videos only on the phone follow the server's of their kind; those
            # it may have are left out until it said which it has. Without
            # any answer, everything on the phone.
            alone = error is not None and not answers
            mine = phone_search.on_phone(offline, term, downloads=alone,
                                         videos=alone or offline.videos_matched)
            if error is not None:
                self.window.toast(str(error))
                if alone and not mine:
                    self.stack.set_visible_child_name("start")
                    return
            self._show(term, answers, mine)

        self.window.connection.call(search, done)

    def _show(self, term, answers, phone):
        self.groups = search_groups.grouped(answers, phone)
        old = self.stack.get_child_by_name("results")
        if old:
            self.stack.remove(old)
        if not self.groups:
            self.stack.set_visible_child_name("empty")
            return
        # Margins and clamp as on Home.
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=30,
                      margin_top=18, margin_bottom=24, margin_start=12,
                      margin_end=12)
        for group in self.groups:
            box.append(self._section(term, group))
        self.stack.add_named(Gtk.ScrolledWindow(
            child=Adw.Clamp(maximum_size=1400, child=box),
            hscrollbar_policy=Gtk.PolicyType.NEVER), "results")
        self.stack.set_visible_child_name("results")

    def _section(self, term, group):
        rows = CardRows(self.window.images, group.items, self.window.show_item,
                        group.shape)
        section = widgets.section(group.title, rows, lambda: self.window.nav.push(
            SearchGroupPage(self.window, term, group)))
        if group.complete:
            rows.bind_property("more", section.show_all, "visible",
                               GObject.BindingFlags.SYNC_CREATE)
        return section
