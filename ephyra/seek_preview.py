"""The picture above the seek bar's time while it is dragged, from the
server's trickplay tiles (docs/player-controls.md#preview-picture)."""
import logging
from collections import OrderedDict

from gi.repository import Gdk, GLib, Graphene, Gtk

from ephyra import trickplay

log = logging.getLogger("ephyra.player")

WIDTH, HEIGHT = 160, 120    # px the picture fits into
KEEP = 3                    # tiles in memory
MEMORY = 96_000_000         # bytes they may take together; one of the
                            # server's default size takes about 23 MB


class SeekPreview:
    """`picture` is the widget; the seek bar places it. Without trickplay
    images it never shows."""

    def __init__(self, call, jellyfin):
        # Called when a picture goes away by itself: its tile did not come.
        self.on_gone = lambda: None
        self._call = call
        self._jellyfin = jellyfin
        self._tiles = None
        self._textures = OrderedDict()    # tile index: texture
        self._failed = set()      # not asked for again during this drag
        self._loading = False     # one request at a time
        self._wanted = None       # (tile index, column, row) under the thumb
        self.size = (0, 0)
        self.picture = Gtk.Picture(halign=Gtk.Align.START,
                                   valign=Gtk.Align.END, can_target=False,
                                   visible=False,
                                   overflow=Gtk.Overflow.HIDDEN)
        for css in ("osd", "ephyra-seek-preview"):
            self.picture.add_css_class(css)

    def load(self, item, source_id):
        """Find out which pictures the server has. A detail page's item
        already says so, one from a list does not."""
        if "Trickplay" in item:
            self._use(item["Trickplay"], source_id)
            return

        def arrived(found, error):
            if error is not None:
                log.info("trickplay: %s", error)
                return
            self._use(found.get("Trickplay"), source_id)
        self._call(self._jellyfin.item, arrived, item["Id"])

    def _use(self, manifest, source_id):
        self._tiles = tiles = trickplay.parse(manifest, source_id)
        log.debug("trickplay: %s", tiles)
        if tiles is not None:
            scale = min(WIDTH / tiles.width, HEIGHT / tiles.height)
            self.size = (max(1, round(tiles.width * scale)),
                         max(1, round(tiles.height * scale)))

    def show(self, seconds, duration):
        """Show the picture for `seconds`: an empty frame until its tile
        is there, nothing when the server does not send it."""
        if self._tiles is None:
            return
        self._wanted = self._tiles.at(seconds, duration)
        self._update()

    def hide(self):
        """The bar was let go; an answer still on its way shows nothing."""
        self._wanted = None
        # A new set: the answer still on its way adds to the old one.
        self._failed = set()
        self.picture.set_visible(False)

    def stop(self):
        """The player was left. Its page may stay in memory for longer; the
        tiles do not."""
        self.hide()
        self._tiles = None
        self._textures.clear()
        self.picture.set_paintable(None)

    def _update(self):
        index, column, row = self._wanted
        texture = self._textures.get(index)
        if texture is not None:
            self._textures.move_to_end(index)
            self.picture.set_paintable(self._cut(texture, column, row))
        else:
            self.picture.set_paintable(Gdk.Paintable.new_empty(*self.size))
            if not self._loading and index not in self._failed:
                self._fetch(index)
        self.picture.set_visible(index not in self._failed)

    def _fetch(self, index):
        tiles, jellyfin, failed = self._tiles, self._jellyfin, self._failed
        self._loading = True

        def work():
            data = jellyfin.trickplay_tile(tiles.source_id, tiles.width, index)
            return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))

        def arrived(texture, error):
            self._loading = False
            if self._tiles is None:
                return      # stopped
            if error is not None:
                log.info("trickplay tile %s: %s", index, error)
                failed.add(index)
            else:
                self._textures[index] = texture
                self._drop_old()
            # The thumb may be elsewhere by now: its tile is next.
            if self._wanted is not None:
                self._update()
                if not self.picture.get_visible():
                    self.on_gone()
        self._call(work, arrived)

    def _drop_old(self):
        """Keep the tiles used last, always the newest."""
        def size():
            return sum(t.get_width() * t.get_height() * 4
                       for t in self._textures.values())
        while len(self._textures) > 1 and (len(self._textures) > KEEP
                                           or size() > MEMORY):
            self._textures.popitem(last=False)

    def _cut(self, texture, column, row):
        """The one picture out of its tile, at the size it is shown,
        without its outermost pixels: scaling mixes the neighbours into
        them."""
        tiles, (width, height) = self._tiles, self.size
        across = width / max(1, tiles.width - 2)
        down = height / max(1, tiles.height - 2)
        snapshot = Gtk.Snapshot()
        snapshot.push_clip(Graphene.Rect().init(0, 0, width, height))
        snapshot.append_texture(texture, Graphene.Rect().init(
            -(column * tiles.width + 1) * across,
            -(row * tiles.height + 1) * down,
            tiles.columns * tiles.width * across,
            tiles.rows * tiles.height * down))
        snapshot.pop()
        return snapshot.to_paintable(Graphene.Size().init(width, height))
