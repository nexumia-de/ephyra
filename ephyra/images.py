"""Item images: fetched through the connection, cached on disk and as
textures in memory (phosh_toolkit.images)."""
from gi.repository import Gdk
from phosh_toolkit import tasks
from phosh_toolkit.images import ImageCache

from ephyra import settings


class Images:
    def __init__(self, connection):
        self.connection = connection
        self._cache = ImageCache(settings.cache_dir() / "images", connection.call)
        # Set by the window: local(item id, kind) is the path of a
        # downloaded image or None. Those are read from where they are,
        # also without the server (docs/downloads.md).
        self.local = None

    def load(self, item_id, kind, tag, width, done):
        """done(texture or None) on the main loop. `width` in logical
        pixels; the server scales to twice that for HiDPI screens."""
        path = self.local(item_id, kind) if self.local else None
        if path is not None:
            tasks.run(lambda: Gdk.Texture.new_from_filename(str(path)),
                      lambda texture, error: done(texture if error is None else None))
            return
        name = f"{item_id}-{kind}-{tag or 'none'}-{width}.jpg"
        self._cache.load(name, lambda: self.connection.jellyfin.image(
            item_id, kind, tag, width * 2), done)


def primary(item):
    """(item id, kind, tag) of the image a card shows: the item's own
    poster, else its series' or album's."""
    tags = item.get("ImageTags") or {}
    if tags.get("Primary"):
        return item["Id"], "Primary", tags["Primary"]
    if item.get("SeriesPrimaryImageTag"):
        return item["SeriesId"], "Primary", item["SeriesPrimaryImageTag"]
    if item.get("AlbumPrimaryImageTag"):
        return item["AlbumId"], "Primary", item["AlbumPrimaryImageTag"]
    return None


def landscape(item):
    """A 16:9 image for "Continue Watching": the episode's own still, a
    thumb or the backdrop."""
    tags = item.get("ImageTags") or {}
    if item.get("Type") == "Episode" and tags.get("Primary"):
        return item["Id"], "Primary", tags["Primary"]
    if tags.get("Thumb"):
        return item["Id"], "Thumb", tags["Thumb"]
    if item.get("BackdropImageTags"):
        return item["Id"], "Backdrop", item["BackdropImageTags"][0]
    if item.get("ParentBackdropImageTags"):
        return (item.get("ParentBackdropItemId"), "Backdrop",
                item["ParentBackdropImageTags"][0])
    return primary(item)


def detail_backdrop(item):
    """The 16:9 picture at the top of a detail page: an episode's own
    still, else the item's backdrop or its series'."""
    tags = item.get("ImageTags") or {}
    if item.get("Type") == "Episode" and tags.get("Primary"):
        return item["Id"], "Primary", tags["Primary"]
    return backdrop(item)


def backdrop(item):
    if item.get("BackdropImageTags"):
        return item["Id"], "Backdrop", item["BackdropImageTags"][0]
    if item.get("ParentBackdropImageTags"):
        return (item.get("ParentBackdropItemId"), "Backdrop",
                item["ParentBackdropImageTags"][0])
    return None
