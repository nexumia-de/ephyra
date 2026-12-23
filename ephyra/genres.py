"""Finding things by genre: the Genre submenu of a library's Sort and
Filter menu and the genre buttons of a detail page (docs/design.md,
rules 4 and 6)."""
from gi.repository import Gio, GLib, Gtk

from ephyra.wrap_layout import WrapLayout

ALL = "All Genres"
# The libraries (CollectionType) a genre of an item opens: an episode's
# genre finds shows, a song's albums.
LIBRARY_KINDS = {"Movie": "movies", "BoxSet": "movies",
                 "Series": "tvshows", "Season": "tvshows", "Episode": "tvshows",
                 "MusicAlbum": "music", "Audio": "music"}


def library_kind(item):
    """The kind of library to look in for the item's genres, or None."""
    return LIBRARY_KINDS.get(item.get("Type"))


class GenreSection(Gio.Menu):
    """The menu section with the Genre submenu of the library on screen;
    empty until its genres are known, or when it has none. Asked for once
    per library."""

    def __init__(self, conn):
        super().__init__()
        self.conn = conn
        self._known = {}        # library id -> names
        self._view_id = None

    def forget(self):
        """Ask again on the next visit: new films bring new genres."""
        self._known = {}

    def show(self, view_id, types, chosen):
        """`types`: the item types the library lists; `chosen`: the genre
        kept for it, in the submenu even when nothing has it any more."""
        self._view_id = view_id
        self._fill(self._known.get(view_id, []), chosen)
        if view_id in self._known:
            return
        jellyfin = self.conn.jellyfin

        def loaded(names, error):
            # After an error the next visit asks again.
            if error is None:
                self._known[view_id] = names
                if view_id == self._view_id:
                    self._fill(names, chosen)
        self.conn.call(lambda: jellyfin.genres(view_id, types), loaded)

    def _fill(self, names, chosen):
        self.remove_all()
        if chosen and chosen not in names:
            names = sorted([*names, chosen], key=str.casefold)
        if not names:
            return
        submenu, every, each = Gio.Menu(), Gio.Menu(), Gio.Menu()
        every.append_item(_choice(ALL, ""))
        for name in names:
            each.append_item(_choice(name, name))
        submenu.append_section(None, every)
        submenu.append_section(None, each)
        self.append_submenu("Genre", submenu)


def _choice(label, genre):
    # A menu label takes _ as the mark of its mnemonic.
    item = Gio.MenuItem.new(label.replace("_", "__"), None)
    item.set_action_and_target_value("library.genre", GLib.Variant("s", genre))
    return item


def buttons(window, kind, genres):
    """A button per genre, wrapping, 44 px high for a finger; each opens
    everything of that genre in the libraries of `kind`."""
    box = Gtk.Box(layout_manager=WrapLayout())
    for genre in genres:
        button = Gtk.Button(label=genre, height_request=44, can_shrink=True,
                            tooltip_text=f"Show All in {genre}")
        button.connect("clicked", lambda _b, name=genre: window.show_genre(kind, name))
        box.append(button)
    return box
