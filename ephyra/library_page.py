"""A genre's items as a page of their own, opened from a detail page: the
filters kept for the libraries stay as they are (docs/design.md, rule 6)."""
from gi.repository import Adw

from ephyra.library import DEFAULT, LibraryView

NAMES = {"movies": "Movies", "tvshows": "Shows", "music": "Albums"}


class LibraryPage(Adw.NavigationPage):
    """Everything of `genre` in all libraries of `kind` (CollectionType),
    by name."""

    def __init__(self, window, kind, genre):
        # No tag: a genre's film leads on to another genre, and a
        # navigation view takes a tag only once.
        super().__init__(title=genre)
        name = NAMES[kind]
        self.library = LibraryView(
            window, {"Id": None, "Type": "CollectionFolder", "Name": name,
                     "CollectionType": kind}, dict(DEFAULT, genre=genre))
        view = Adw.ToolbarView(content=self.library)
        view.add_top_bar(Adw.HeaderBar(
            title_widget=Adw.WindowTitle(title=genre, subtitle=name)))
        self.set_child(view)
