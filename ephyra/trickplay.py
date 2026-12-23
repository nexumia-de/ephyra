"""Jellyfin's trickplay images: small pictures of a video at a fixed
interval, many of them in one JPEG, a tile
(docs/player-controls.md#preview-picture). No GTK."""
from dataclasses import dataclass
from math import prod

WANTED = 320    # px: the preview is 160 px wide, twice that for HiDPI
# Pixels in one tile. It is decoded as a whole, 4 bytes each: 1280 px
# pictures, 10 x 10 in a tile, would take 370 MB.
LARGEST = 25_000_000


@dataclass(frozen=True)
class Tiles:
    """The pictures of one width of one media source. `source_id` is also
    the id of the item they belong to: each version of a film is one."""
    source_id: str
    width: int        # of one picture, in px
    height: int
    columns: int      # pictures side by side in a tile
    rows: int
    count: int        # pictures in all tiles
    interval: int     # ms from one picture to the next

    def at(self, seconds, duration):
        """(tile index, column, row) of the picture for `seconds`."""
        number = int(max(0, seconds) * 1000) // self.interval
        # The last picture stands for the rest: behind it the tile is
        # black. A server that found its tiles on disk counts those
        # instead of the pictures; that number is far too low to use.
        if self.count * self.interval >= duration * 1000 / 2:
            number = min(number, self.count - 1)
        index, place = divmod(number, self.columns * self.rows)
        row, column = divmod(place, self.columns)
        return index, column, row


def parse(manifest, source_id):
    """The Tiles to show for a media source, or None. `manifest` is an
    item's Trickplay field: {media source id: {width: info}}."""
    found = []
    for info in ((manifest or {}).get(source_id) or {}).values():
        numbers = [info.get(key) for key in (
            "Width", "Height", "TileWidth", "TileHeight", "ThumbnailCount",
            "Interval")]
        if (all(isinstance(n, int) and n > 0 for n in numbers)
                and prod(numbers[:4]) <= LARGEST):
            found.append(Tiles(source_id, *numbers))
    if not found:
        return None
    sharp = [tiles for tiles in found if tiles.width >= WANTED]
    return (min(sharp, key=lambda t: t.width) if sharp
            else max(found, key=lambda t: t.width))
