"""A library grid, a page at a time, with its sort order and filters kept
per library in the account file (docs/design.md, "Libraries")."""
from gi.repository import Adw, Gio, GLib, Gtk
from phosh_toolkit.widgets import weakly

from ephyra import errors, widgets
from ephyra.refresh import Fresh

# Item types a library grid lists, by the library's collection type.
LIBRARY_TYPES = {"movies": "Movie", "tvshows": "Series",
                 "music": "MusicAlbum", "boxsets": "BoxSet"}
PAGE = 60

# Jellyfin's ItemSortBy values with the menu label and the order a new
# choice starts with: names A to Z, the newest and best rated first.
SORTS = (("SortName", "Name", "Ascending"),
         ("DateCreated", "Date Added", "Descending"),
         ("PremiereDate", "Release Date", "Descending"),
         ("CommunityRating", "Rating", "Descending"))
# Libraries of shows, after Date Added, which is the day the show itself
# was added: the day of its newest episode (docs/design.md, rule 4).
LAST_EPISODE = ("DateLastContentAdded", "Last Episode Added", "Descending")
# Jellyfin's ItemFilter values with the menu label.
FILTERS = (("IsUnplayed", "Unplayed"), ("IsFavorite", "Favorites"))
DEFAULT = {"sort": "SortName", "order": "Ascending", "filters": [], "genre": ""}


def sorts(view):
    """The entries of SORTS a library offers, with LAST_EPISODE for shows."""
    if view.get("CollectionType") != "tvshows":
        return SORTS
    return SORTS[:2] + (LAST_EPISODE,) + SORTS[2:]


def natural_order(sort):
    return next(o for s, _, o in (*SORTS, LAST_EPISODE) if s == sort)


def latest(view):
    """The options for "Show All" of a "Latest …" section on Home: the same
    items first, without the library's own filters. Never saved by itself."""
    shows = view.get("CollectionType") == "tvshows"
    return dict(DEFAULT, sort=LAST_EPISODE[0] if shows else "DateCreated",
                order="Descending")


def options(account, view):
    """The sort order and filters of a library; unknown values from an
    older or edited account file fall back to the defaults."""
    stored = account.library_options.get(view["Id"]) or {}
    sort = stored.get("sort")
    if sort not in {s for s, _, _ in sorts(view)}:
        sort = DEFAULT["sort"]
    order = stored.get("order")
    if order not in ("Ascending", "Descending"):
        order = natural_order(sort)
    known = {f for f, _ in FILTERS}
    filters = [f for f in stored.get("filters") or [] if f in known]
    genre = stored.get("genre")
    return {"sort": sort, "order": order, "filters": filters,
            "genre": genre if isinstance(genre, str) else ""}


def filtered(opts):
    """Whether something is left out."""
    return bool(opts["filters"] or opts["genre"])


def query(opts):
    """sortBy, sortOrder and filters for GET /Items. SortName second keeps
    items with the same date or rating in a stable order; the one sortOrder
    applies to both (RequestHelpers.GetOrderBy)."""
    sort = opts["sort"]
    if sort != "SortName":
        sort += ",SortName"
    return sort, opts["order"], ",".join(opts["filters"]) or None


class SortSection(Gio.Menu):
    """The menu section with what the library on screen can be sorted by."""

    def __init__(self):
        super().__init__()
        self._sorts = None

    def show(self, view):
        if sorts(view) == self._sorts:
            return
        self._sorts = sorts(view)
        self.remove_all()
        for value, label, _ in self._sorts:
            self.append(label, f"library.sort::{value}")


def sort_menu(sort_by, genres):
    """`sort_by`: a SortSection; `genres`: the section with the Genre
    submenu (genres.GenreSection)."""
    menu = Gio.Menu()
    menu.append_section("Sort By", sort_by)
    order = Gio.Menu()
    order.append("Ascending", "library.order::Ascending")
    order.append("Descending", "library.order::Descending")
    menu.append_section(None, order)
    show = Gio.Menu()
    for value, label in FILTERS:
        show.append(label, f"library.{value}")
    menu.append_section("Show Only", show)
    menu.append_section(None, genres)
    return menu


class SortActions(Gio.SimpleActionGroup):
    """library.sort, library.order, one toggle per filter, library.genre
    ("" for all) and library.show-all (all filters off), for the library
    on screen (`view_id`). A change is saved together with the rest of
    what the menu shows (`opts`), then on_changed(view_id, opts)."""

    def __init__(self, conn, on_changed):
        super().__init__()
        self.conn, self.on_changed = conn, on_changed
        self.view_id = None
        self.opts = DEFAULT
        self._setting = False
        # Weakly: the group holds its actions (docs/closed-pages.md).
        on_change = weakly(self._on_change)
        string = GLib.VariantType("s")
        for name in ("sort", "order", "genre"):
            action = Gio.SimpleAction.new_stateful(name, string,
                                                   GLib.Variant("s", ""))
            action.connect("change-state", on_change)
            self.add_action(action)
        for value, _ in FILTERS:
            action = Gio.SimpleAction.new_stateful(value, None,
                                                   GLib.Variant("b", False))
            action.connect("change-state", on_change)
            self.add_action(action)
        show_all = Gio.SimpleAction.new("show-all", None)
        show_all.connect("activate", weakly(self._show_all))
        self.add_action(show_all)

    def show(self, view_id, opts):
        """Show `opts`, the options of `view_id`, in the menu."""
        self.view_id, self.opts = view_id, opts
        self._setting = True
        self.lookup_action("sort").set_state(GLib.Variant("s", opts["sort"]))
        self.lookup_action("order").set_state(GLib.Variant("s", opts["order"]))
        self.lookup_action("genre").set_state(GLib.Variant("s", opts["genre"]))
        for value, _ in FILTERS:
            self.lookup_action(value).set_state(
                GLib.Variant("b", value in opts["filters"]))
        self._setting = False

    def _on_change(self, action, value):
        if self._setting or self.view_id is None:
            return
        opts = dict(self.opts)
        name = action.get_name()
        if name == "sort":
            opts["sort"] = value.get_string()
            opts["order"] = natural_order(opts["sort"])
        elif name in ("order", "genre"):
            opts[name] = value.get_string()
        else:
            filters = [f for f in opts["filters"] if f != name]
            if value.get_boolean():
                filters.append(name)
            opts["filters"] = [f for f, _ in FILTERS if f in filters]
        self._save(opts)

    def _show_all(self, *_):
        if self.view_id is None:
            return
        self._save(dict(self.opts, filters=[], genre=""))

    def _save(self, opts):
        self.conn.account.library_options[self.view_id] = opts
        self.conn.save()
        self.show(self.view_id, opts)
        self.on_changed(self.view_id, opts)


class LibraryView(Fresh, Gtk.Stack):
    """All items of a library, a page at a time, in the order and with
    the filters of `opts` (options()). A `view` without an id stands for
    all libraries of its kind (library_page.py)."""

    def __init__(self, window, view, opts):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.window, self.view, self.opts = window, view, opts
        self.store = Gio.ListStore.new(widgets.Item)
        self.total = None
        self.loading = False
        # The cards are being loaded again; the end was reached meanwhile.
        self._refreshing = self._more = False
        # Answers to an earlier sort order are dropped.
        self._generation = 0
        # The cards' own 3 px padding makes the 15 px of Home's sections.
        grid = widgets.CardGrid(window.images, self.store, window.show_item)
        grid.set_margin_start(12)
        grid.set_margin_end(12)
        self.scrolled = Gtk.ScrolledWindow(
            child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER)
        # Weakly: pages are closed (docs/closed-pages.md).
        self.scrolled.connect("edge-reached", weakly(self._on_edge))
        self.add_named(widgets.loading_page(), "loading")
        self.add_named(self.scrolled, "content")
        self.load_more()

    def show_options(self, opts):
        """Load again in another order or with other filters."""
        if opts != self.opts:
            self.opts = opts
            self.reload()

    def reload(self):
        """From the start, after the sort order or a filter changed."""
        self._generation += 1
        self.loading = self._refreshing = self._more = False
        self.total = None
        self.store.remove_all()
        self.scrolled.get_vadjustment().set_value(0)
        self.set_visible_child_name("loading")
        self.load_more()

    def _on_edge(self, _scrolled, position):
        if position == Gtk.PositionType.BOTTOM:
            self._more = self._refreshing
            self.load_more()

    def refresh(self, done=None):
        """Load what is there again, in one request."""
        if self.window.offline.offline and self.store.get_n_items():
            self.answered(alone=True, done=done)
            return
        # The answer with the next page is dropped: ask for it after this.
        if self.loading and not self._refreshing:
            self._more = self.store.get_n_items() > 0
        self._generation += 1
        self.loading = self._refreshing = True
        count = self.store.get_n_items()
        # A new item may be the last one: with all cards there, nothing
        # else would ask for it.
        self._ask(0, count + PAGE if count == self.total else max(count, PAGE), done)

    def load_more(self):
        if self.loading or (self.total is not None
                            and self.store.get_n_items() >= self.total):
            return
        self.loading = True
        self._ask(self.store.get_n_items(), PAGE)

    def _ask(self, start, limit, done=None):
        if not start:
            self.asked()
        types = LIBRARY_TYPES.get(self.view.get("CollectionType"))
        sort, order, filters = query(self.opts)
        genre = self.opts["genre"] or None
        jellyfin = self.window.connection.jellyfin
        generation = self._generation
        self.window.connection.call(
            lambda: jellyfin.items(self.view["Id"], start, limit, types, bool(types),
                                   sort=sort, order=order, filters=filters,
                                   genres=genre),
            lambda result, error: self._on_loaded(generation, start, result,
                                                  error, done))

    def _on_loaded(self, generation, start, result, error, done):
        if generation != self._generation:
            return
        self.loading = self._refreshing = False
        if error is not None:
            if start:
                self.window.toast(errors.message(error))
                return
            self.answered(error, done=done)
            if self.store.get_n_items():
                return          # What is there stays.
            widgets.show_load_error(self, "Can\u2019t Load the Library", error,
                                    weakly(self.load_more))
            return
        self.total = result.get("TotalRecordCount", 0)
        items = result.get("Items", [])
        if start:
            self.store.splice(start, 0, [widgets.Item(data) for data in items])
        else:
            widgets.update_store(self.store, items)
            self.answered(done=done)
        if self.store.get_n_items():
            self.set_visible_child_name("content")
            if self._more:
                self._more = False
                self.load_more()
            return
        old = self.get_child_by_name("empty")
        if old:
            self.remove(old)
        page = Adw.StatusPage(icon_name=widgets.icon_for(self.view),
                              title="Empty Library")
        if filtered(self.opts):
            page.set_title("No Matching Items")
        if filtered(self.opts) and self.view["Id"]:
            page.set_description("No item matches the Show Only filters")
            button = Gtk.Button(label="Show All Items", halign=Gtk.Align.CENTER,
                                action_name="library.show-all")
            button.add_css_class("pill")
            page.set_child(button)
        self.add_named(page, "empty")
        self.set_visible_child_name("empty")
