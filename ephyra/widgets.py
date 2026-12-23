"""Shared widgets: poster cards and card grids; spinner, loading and error
pages come from phosh_toolkit."""
from difflib import SequenceMatcher

from gi.repository import Adw, GObject, Gtk, Pango
from phosh_toolkit.widgets import (Ratio, error_page, loading_page,  # noqa: F401
                                   spinner)

from ephyra import errors, images, text

POSTER_WIDTH = 150      # two columns at 360 px
LANDSCAPE_WIDTH = 150   # two per row at 360 px: 2 × (150 + 6 padding) + 12 + 24
# A FlowBox fills its lines by natural width: with room, 16:9 cards are
# wider than posters, as in Jellyfin's clients (#91): three above four
# posters at 1000 px (1.4 times a poster's width), four above five in
# Home's clamp on wider windows (1.3 times); still two per row at 360 px.
LANDSCAPE_NATURAL_WIDTH = 210


class Item(GObject.Object):
    """A Jellyfin item (its JSON dict) in a Gio.ListStore; the card on
    screen follows when `data` is set again."""

    data = GObject.Property(type=object)

    def __init__(self, data):
        super().__init__()
        self.data = data


def update_store(store, items):
    """Show `items` (JSON dicts) in a store of Items. What stays is the
    same Item as before, so the grid keeps its place."""
    old = [store.get_item(i).data["Id"] for i in range(store.get_n_items())]
    changes = SequenceMatcher(None, old, [item["Id"] for item in items],
                              autojunk=False).get_opcodes()
    # From the end: the positions before a change stay right.
    for kind, start, end, first, last in reversed(changes):
        if kind == "equal":
            for i in range(end - start):
                store.get_item(start + i).data = items[first + i]
        else:
            store.splice(start, end - start, [Item(d) for d in items[first:last]])


def icon_for(item):
    kind = item.get("Type")
    if kind in ("MusicAlbum", "Audio") or item.get("CollectionType") == "music":
        return "folder-music-symbolic"
    if kind in ("Series", "Season", "Episode") or item.get("CollectionType") == "tvshows":
        return "video-display-symbolic"
    if kind == "CollectionFolder" or kind == "Folder" or kind == "BoxSet":
        return "folder-videos-symbolic"
    return "video-x-generic-symbolic"


class Artwork(Gtk.Overlay):
    """An image of fixed aspect ratio, rounded, with a placeholder icon
    until it loads."""

    def __init__(self, ratio, css="ephyra-poster", natural_width=0,
                 max_height=0, icon_size=48):
        super().__init__()
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER,
                                   can_shrink=True)
        self.placeholder = Gtk.Image(pixel_size=icon_size, css_classes=["dimmed"])
        box = Gtk.Overlay(overflow=Gtk.Overflow.HIDDEN)
        box.add_css_class(css)
        box.set_child(self.picture)
        box.add_overlay(self.placeholder)
        self.frame = Ratio(ratio, box, natural_width, max_height)
        self.set_child(self.frame)
        self._key = None
        self.progress = None

    def show_progress(self, item):
        """The resume position of a started item along the bottom edge
        (docs/design.md, rule 5)."""
        started = text.is_started(item)
        if self.progress is None:
            if not started:
                return
            self.progress = Gtk.ProgressBar(valign=Gtk.Align.END)
            self.progress.add_css_class("osd")
            self.progress.add_css_class("ephyra-poster-progress")
            self.add_overlay(self.progress)
        self.progress.set_fraction(text.played_fraction(item))
        self.progress.set_visible(started)

    def show(self, images_, ref, width, icon):
        """ref: (item id, kind, tag) or None."""
        if ref is not None and ref == self._key and self.picture.get_paintable():
            return          # The same item again, with a new mark.
        self.placeholder.set_from_icon_name(icon)
        self.placeholder.set_visible(True)
        self.picture.set_paintable(None)
        self._key = ref
        if ref is None or not ref[0]:
            return
        def done(texture, key=ref):
            if texture is not None and key == self._key:
                self.picture.set_paintable(texture)
                self.placeholder.set_visible(False)
        images_.load(ref[0], ref[1], ref[2], width, done)


def thumbnail(images_, item, landscape=False, icon=None):
    """The small picture at the start of a list row: 40 px wide posters,
    96 px wide episode stills."""
    width = 96 if landscape else 40
    # The usual 48 px icon is wider than a poster of this size (#120).
    art = Artwork(16 / 9 if landscape else 2 / 3, icon_size=48 if landscape else 24)
    art.set_size_request(width, -1)
    art.set_valign(Gtk.Align.CENTER)
    art.set_margin_top(6)
    art.set_margin_bottom(6)
    art.show(images_, images.primary(item), width, icon or icon_for(item))
    return art


ONLY_HERE = "Only on this device"


class Card(Gtk.Box):
    """Poster (2:3), square (albums) or landscape (16:9) card with title,
    subtitle, played badge, the mark of a video only on this device and
    resume progress, as on Jellyfin's home."""

    def __init__(self, images_, shape="poster"):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.images = images_
        self.shape = shape
        width = LANDSCAPE_WIDTH if shape == "landscape" else POSTER_WIDTH
        self.set_size_request(width, -1)
        ratio = 16 / 9 if shape == "landscape" else 2 / 3
        natural = LANDSCAPE_NATURAL_WIDTH if shape == "landscape" else width
        self.art = Artwork(ratio, natural_width=natural)
        self.badge = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.badge.add_css_class("ephyra-badge")
        self.badge.add_css_class("caption-heading")
        self.check = Gtk.Image(icon_name="object-select-symbolic",
                               halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.check.add_css_class("ephyra-badge")
        # A video only in a video folder, not on the server (issue #73).
        self.phone = Gtk.Image(icon_name="phone-symbolic", halign=Gtk.Align.START,
                               valign=Gtk.Align.START, tooltip_text=ONLY_HERE)
        self.phone.update_property([Gtk.AccessibleProperty.LABEL], [ONLY_HERE])
        self.phone.add_css_class("ephyra-badge")
        for widget in (self.badge, self.check, self.phone):
            self.art.add_overlay(widget)
        self.append(self.art)
        self.title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=1, hexpand=True)
        self.title.add_css_class("heading")
        self.subtitle = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                  max_width_chars=1)
        self.subtitle.add_css_class("caption")
        self.subtitle.add_css_class("dimmed")
        self.append(self.title)
        self.append(self.subtitle)

    def set_item(self, item):
        self.item = item
        square = item.get("Type") in ("MusicAlbum", "Audio")
        self.art.frame.set_ratio(16 / 9 if self.shape == "landscape"
                                 else 1 if square else 2 / 3)
        if self.shape == "landscape":
            ref = images.landscape(item)
            width = LANDSCAPE_NATURAL_WIDTH
        else:
            ref = images.primary(item)
            width = POSTER_WIDTH
        if item.get("Type") == "CollectionFolder":
            self.art.frame.set_ratio(16 / 9)
        self.art.show(self.images, ref, width, icon_for(item))
        self.title.set_label(text.title(item))
        self.subtitle.set_label(text.subtitle(item))
        self.subtitle.set_visible(bool(self.subtitle.get_label()))
        data = item.get("UserData") or {}
        unplayed = data.get("UnplayedItemCount") or 0
        self.badge.set_label(str(unplayed))
        self.badge.set_visible(item.get("Type") == "Series" and unplayed > 0)
        self.check.set_visible(bool(data.get("Played")) and not self.badge.get_visible())
        self.phone.set_visible(bool(item.get("LocalOnly")))
        self.art.show_progress(item)
        label = f"{text.title(item)} {self.subtitle.get_label()}".strip()
        if item.get("LocalOnly"):
            label = f"{label}, {ONLY_HERE.lower()}"
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])


class CardFlow(Gtk.FlowBox):
    """Wrapping lines of cards, for short lists."""

    def __init__(self, images_, on_activate, shape="poster"):
        super().__init__(homogeneous=True, min_children_per_line=2,
                         max_children_per_line=12, row_spacing=18,
                         column_spacing=12,
                         selection_mode=Gtk.SelectionMode.NONE,
                         activate_on_single_click=True, valign=Gtk.Align.START)
        self.images, self.shape = images_, shape
        self.connect("child-activated",
                     lambda f, child: on_activate(child.get_child().item))

    def add_item(self, item):
        card = Card(self.images, self.shape)
        card.set_item(item)
        self.append(card)


def keep_place(holder):
    """Before the content of `holder` is replaced on a page that loads
    again: GTK would move the focus of a card that goes away, the one
    tapped last, to the page's first one and scroll there. The page
    itself takes it."""
    root = holder.get_root()
    focus = root.get_focus() if root else None
    if focus is not None and focus.is_ancestor(holder):
        root.set_focus(holder.get_ancestor(Gtk.ScrolledWindow))


def shown_width(clamp):
    """The width of what `clamp` holds, 0 while it is empty."""
    child = clamp.get_child()
    return child.get_width() if child else 0


def card_box(images_, items, on_activate, shape="poster"):
    """A CardFlow with all of `items`."""
    flow = CardFlow(images_, on_activate, shape)
    for item in items:
        flow.add_item(item)
    return flow


class CardGrid(Gtk.GridView):
    """A recycling grid of cards for whole libraries."""

    def __init__(self, images_, store, on_activate, shape="poster"):
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda f, li: li.set_child(Card(images_, shape)))
        factory.connect("bind", self._bind)
        factory.connect("unbind", self._unbind)
        super().__init__(model=Gtk.NoSelection(model=store), factory=factory,
                         min_columns=2, max_columns=12,
                         single_click_activate=True)
        if shape == "landscape":
            # Columns by natural width, as in a CardFlow (#91).
            self.set_hscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        self.add_css_class("ephyra-grid")
        self.connect("activate", lambda grid, pos: on_activate(
            store.get_item(pos).data))

    @staticmethod
    def _bind(_factory, list_item):
        card, item = list_item.get_child(), list_item.get_item()
        card.set_item(item.data)
        card.following = item.connect(
            "notify::data", lambda item, _p: card.set_item(item.data))

    @staticmethod
    def _unbind(_factory, list_item):
        list_item.get_item().disconnect(list_item.get_child().following)


def section(title, child, action=None):
    """Heading with an optional "Show All" button (`show_all`, else None)
    above `child`."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    header = Gtk.Box(spacing=6)
    label = Gtk.Label(label=title, xalign=0, hexpand=True,
                      ellipsize=Pango.EllipsizeMode.END)
    label.add_css_class("title-4")
    header.append(label)
    box.show_all = None
    if action:
        button = Gtk.Button(label="Show All", valign=Gtk.Align.CENTER)
        button.add_css_class("flat")
        button.connect("clicked", lambda *_: action())
        header.append(button)
        box.show_all = button
    box.append(header)
    box.append(child)
    return box


def show_load_error(stack, title, error, retry):
    """Show the "error" page of `stack`: `title`, what `error` means for the
    user, Try Again and, for a connection error, the technical message
    behind Details."""
    page = error_page(title, errors.message(error), retry)
    technical = errors.details(error)
    if technical:
        button = page.get_child()
        page.set_child(None)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.append(button)
        box.append(details_toggle(technical))
        page.set_child(box)
    old = stack.get_child_by_name("error")
    if old:
        stack.remove(old)
    stack.add_named(page, "error")
    stack.set_visible_child_name("error")


def details_toggle(details):
    """A "Details" button that shows a selectable caption line, for
    technical details under an error page (they can be copied into an
    issue). The button stays centred when the line opens, unlike a
    GtkExpander, whose title moves to the start once its child is wider.
    The button is 44 px high for a finger."""
    label = Gtk.Label(label=details, wrap=True, selectable=True,
                      justify=Gtk.Justification.CENTER)
    label.add_css_class("caption")
    label.add_css_class("dimmed")
    revealer = Gtk.Revealer(child=label,
                            transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
    content = Adw.ButtonContent(label="Details", icon_name="pan-end-symbolic")
    button = Gtk.ToggleButton(child=content, halign=Gtk.Align.CENTER,
                              height_request=44)
    button.add_css_class("flat")
    # EXPANDED may also be "undefined", so GTK reads it as an int: a
    # Python bool would be read as 0 (with a warning) and stay "collapsed".
    button.update_state([Gtk.AccessibleState.EXPANDED], [0])

    def toggled(button):
        shown = button.get_active()
        revealer.set_reveal_child(shown)
        content.set_icon_name("pan-down-symbolic" if shown else "pan-end-symbolic")
        button.update_state([Gtk.AccessibleState.EXPANDED], [int(shown)])
    button.connect("toggled", toggled)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.append(button)
    box.append(revealer)
    return box
