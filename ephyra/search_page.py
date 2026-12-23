"""The search page: the server's library, and the videos only on the
phone with it; offline, what is on the phone
(docs/local-videos.md#search). Two lines of each kind under a heading
(docs/design.md, rule 4); the last searches while nothing is typed."""
import json

from gi.repository import Adw, GObject, Gtk
from phosh_toolkit import closing

from ephyra import errors, recent_searches, search_groups, widgets
from ephyra.card_rows import CardRows
from ephyra.offline import search as phone_search
from ephyra.recent_searches_view import RecentSearchesPage
from ephyra.refresh import Fresh
from ephyra.search_group_page import SearchGroupPage

UNDO_SECONDS = 8


class SearchPage(Fresh, Adw.NavigationPage):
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
        self.empty = Adw.StatusPage(icon_name="system-search-symbolic",
                                    title="No Results")
        self.recent = RecentSearchesPage(self._search_for, self._clear_recent)
        self._show_mode()
        self.stack.add_named(self.start, "start")
        self.stack.add_named(self.recent, "recent")
        self.stack.add_named(self.empty, "empty")
        self.stack.add_named(widgets.loading_page(), "loading")
        # The results shown, as text.
        self._shown = None
        self.clamp = Adw.Clamp(maximum_size=1400)
        self.results = Gtk.ScrolledWindow(
            child=self.clamp, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(self.results, "results")
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        self.set_child(view)
        self.connect("shown", self._on_shown)
        self._generation = 0
        self.show_start()

    def show_start(self):
        """While nothing is searched for: the last searches, if any."""
        if len(self._term()) >= 2:
            return
        terms = self.window.connection.account.recent_searches
        self.recent.show_terms(terms)
        self.stack.set_visible_child_name("recent" if terms else "start")

    def _term(self):
        return self.entry.get_text().strip()

    def _show_mode(self):
        """Offline the field says it searches the phone."""
        offline = self.window.offline.offline
        self.entry.set_placeholder_text("Search This Device" if offline else "Search Library")
        self.start.set_description("Offline · Finds downloads and videos on this device"
                                   if offline else None)
        self.empty.set_description("Offline · Only this device was searched"
                                   if offline else "Try a different search")

    def _on_shown(self, *_):
        self._show_mode()
        self.show_start()
        self.entry.grab_focus()

    def _on_changed(self, *_):
        self.results.get_vadjustment().set_value(0)
        self._search()

    def refresh(self, done=None):
        """The same search again; its results stay until the answer."""
        if self.stack.get_visible_child_name() in ("results", "empty", "error"):
            self._search(again=True, told=done)
        elif done is not None:
            done(None)

    def _search(self, again=False, told=None):
        self.asked()
        self._show_mode()
        term = self._term()
        self._generation += 1
        if len(term) < 2:
            self.show_start()
            return
        offline = self.window.offline
        if offline.offline and not offline.has_local():
            self._show_error(self.window.connection.error)
            self.answered(alone=True, done=told)
            return
        if offline.offline:
            self._show(term, {}, phone_search.on_phone(offline, term, downloads=True))
            self.answered(alone=True, done=told)
            return
        if not again:
            self.stack.set_visible_child_name("loading")
        generation = self._generation
        connection = self.window.connection

        def wanted():
            return (generation == self._generation and self.window.offline is not None
                    and not closing.closed(self))

        def done(answers, error):
            if not wanted():
                return
            self.answered(error, done=told)
            if error is not None and again:
                return
            # Videos only on the phone follow the server's of their kind; those
            # it may have are left out until it said which it has. Without
            # any answer, everything on the phone.
            alone = error is not None and not answers
            mine = phone_search.on_phone(offline, term, downloads=alone,
                                         videos=alone or offline.videos_matched)
            if error is not None:
                if alone and not mine:
                    self._show_error(error)
                    return
                self.window.toast(errors.message(error))
            self._show(term, answers, mine)

        search_groups.fetch(connection.call, connection.jellyfin, term, done, wanted)

    def _search_for(self, term):
        """A tap on one of the last searches."""
        # The entry's "search-changed" follows and searches.
        self.entry.set_text(term)
        self.entry.set_position(-1)

    def _clear_recent(self):
        window, offline = self.window, self.window.offline
        terms = recent_searches.clear(window.connection)
        self.show_start()
        toast = Adw.Toast(title="Recent searches cleared", button_label="Undo",
                          timeout=UNDO_SECONDS)

        def undo(*_):
            # Not after Sign Out, nor for the account signed in after it.
            if window.offline is not offline:
                return
            recent_searches.restore(window.connection, terms)
            # Search may have been left and opened again meanwhile.
            page = window.nav.get_visible_page()
            if isinstance(page, SearchPage):
                page.show_start()
        toast.connect("button-clicked", undo)
        window.toasts.add_toast(toast)

    def _show_error(self, error):
        widgets.show_load_error(self.stack, "Can\u2019t Search", error,
                                self._try_again)

    def _try_again(self):
        """Offline, look for the server first."""
        if not self.window.offline.offline:
            self._search()
            return
        self.stack.set_visible_child_name("loading")
        self.window.connection.resolve(
            lambda _error: self.window.offline and not closing.closed(self)
            and self._search())

    def _show(self, term, answers, phone):
        self.groups = search_groups.grouped(answers, phone)
        if not self.groups:
            self.stack.set_visible_child_name("empty")
            return
        shown = json.dumps([term, [[g.title, g.items, g.total] for g in self.groups]],
                           sort_keys=True)
        if shown != self._shown:
            self._shown = shown
            # Margins as on Home.
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=30,
                          margin_top=18, margin_bottom=24, margin_start=12,
                          margin_end=12)
            for group in self.groups:
                box.append(self._section(term, group))
            widgets.keep_place(self.clamp)
            self.clamp.set_child(box)
        self.stack.set_visible_child_name("results")

    def _section(self, term, group):
        # A term is kept once it led to something, not at every keystroke.
        def show_item(item):
            recent_searches.keep(self.window.connection, term)
            self.window.show_item(item)

        def show_all():
            recent_searches.keep(self.window.connection, term)
            self.window.nav.push(SearchGroupPage(self.window, term, group))
        rows = CardRows(self.window.images, group.items, show_item,
                        group.shape, width=widgets.shown_width(self.clamp))
        section = widgets.section(group.title, rows, show_all)
        if group.complete:
            rows.bind_property("more", section.show_all, "visible",
                               GObject.BindingFlags.SYNC_CREATE)
        return section
