"""Favorites: what the user gave a star in all libraries and on the phone,
two lines of each kind, and the page with all of a kind
(docs/design.md, rule 4)."""
import json

from gi.repository import Adw, GObject, Gtk

from ephyra import favorites, widgets
from ephyra.card_rows import CardRows
from ephyra.offline import search
from ephyra.refresh import Fresh
from ephyra.shelf_page import ShelfPage

HOW = "Tap the star on the page of a movie, show or episode to find it here"
HOW_OFFLINE = "Favorites that are not on this device show again with the server"


def _alone(offline):
    """Whether only what is on the phone can be shown. Without anything
    there the request fails, and its error page offers to try again."""
    return offline.offline and offline.has_local()


class FavoritesView(Fresh, Gtk.Stack):
    def __init__(self, window):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.window = window
        self._requests = 0
        self._shown = None
        self.add_named(widgets.loading_page(), "loading")
        self.empty = Adw.StatusPage(icon_name="starred-symbolic", title="No Favorites")
        self.add_named(self.empty, "empty")
        self.clamp = Adw.Clamp(maximum_size=1400)
        self.add_named(Gtk.ScrolledWindow(
            child=self.clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "content")

    def refresh(self, done=None):
        self.load(done)

    def load(self, done=None):
        """Each time the page is opened, and after a star changed."""
        self.asked()
        self._requests += 1
        request = self._requests
        if _alone(self.window.offline):
            self._show([[] for _ in favorites.GROUPS], alone=True)
            self.answered(alone=True, done=done)
            return
        jellyfin = self.window.connection.jellyfin
        self.window.connection.call(
            lambda: [favorites.fetch(jellyfin, group, favorites.FIRST)
                     for group in favorites.GROUPS],
            lambda found, error: self._on_loaded(found, error, request, done))

    def _on_loaded(self, found, error, request, done):
        if request != self._requests or self.window.offline is None:
            return
        if error is None:
            self.window.offline.watching.learn([i for items in found for i in items])
            self._show(found)
        elif self._shown is None:   # Else what is there stays.
            old = self.get_child_by_name("error")
            if old:
                self.remove(old)
            self.add_named(widgets.error_page("Can\u2019t Load Favorites", str(error),
                                              self.load), "error")
            self.set_visible_child_name("error")
        self.answered(error, done=done)

    def _show(self, found, alone=False):
        """`found`: the server's items per group; those only on the phone
        follow. `alone`: the server was not asked."""
        phone = search.favorites(self.window.offline, downloads=alone)
        sections = [(group, items + favorites.of_group(phone, group))
                    for group, items in zip(favorites.GROUPS, found)]
        sections = [(group, items) for group, items in sections if items]
        self.empty.set_description(HOW_OFFLINE if alone else HOW)
        # Unchanged cards stay, and with them the scroll position.
        shown = json.dumps([items for _group, items in sections], sort_keys=True)
        if shown != self._shown:
            self._shown = shown
            # Margins and clamp as on Home.
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=30,
                          margin_top=18, margin_bottom=24, margin_start=12,
                          margin_end=12)
            for group, items in sections:
                box.append(self._section(group, items))
            widgets.keep_place(self.clamp)
            self.clamp.set_child(box)
        self.set_visible_child_name("content" if sections else "empty")

    def _section(self, group, items):
        rows = CardRows(self.window.images, items, self.window.show_item, group.shape,
                        width=widgets.shown_width(self.clamp))
        section = widgets.section(group.title, rows,
                                  lambda: self.window.show_favorites(group))
        rows.bind_property("more", section.show_all, "visible",
                           GObject.BindingFlags.SYNC_CREATE)
        return section


class FavoritesShelf(ShelfPage):
    """Show All of a group."""

    def __init__(self, window, group):
        self.group = group
        super().__init__(window, f"Favorite {group.title}", group.shape)

    def on_phone(self):
        offline = self.window.offline
        if not _alone(offline):
            return None
        return favorites.of_group(search.favorites(offline, downloads=True), self.group)

    def fetch(self):
        return favorites.fetch(self.window.connection.jellyfin, self.group)

    def with_phone(self, items):
        return items + favorites.of_group(search.favorites(self.window.offline),
                                          self.group)
