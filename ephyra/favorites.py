"""What the user gave a star, by kind (docs/design.md, rule 4). No GTK."""
from dataclasses import dataclass

# More than the two lines a group shows on the page: two of eight
# posters are the most in its 1400 px clamp.
FIRST = 24


@dataclass(frozen=True)
class Group:
    title: str
    types: tuple    # Jellyfin's item types
    shape: str      # of the cards


GROUPS = (Group("Movies", ("Movie",), "poster"),
          Group("Shows", ("Series",), "poster"),
          Group("Episodes", ("Episode",), "landscape"),
          Group("Videos", ("Video", "MusicVideo"), "poster"),
          Group("Albums", ("MusicAlbum",), "poster"),
          Group("Songs", ("Audio",), "poster"))


def fetch(jellyfin, group, limit=None):
    """The server's favourites of a group, by name."""
    return jellyfin.favorites(",".join(group.types), limit)


def of_group(items, group):
    return [i for i in items if i.get("Type") in group.types]
