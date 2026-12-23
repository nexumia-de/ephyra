"""An item's description on its page: four lines, then "Show More", so a
long one does not push the episodes off the screen (docs/design.md,
rule 6)."""
from gi.repository import Gdk, Gtk, Pango
from phosh_toolkit.widgets import unparent_children_on_destroy

LINES = 4


class Overview(Gtk.Widget):
    """The description and its button. Whether the text needs the button
    depends on the width it gets, so it is decided while measuring: a
    description that fits in a wide window has none."""

    def __init__(self, description):
        super().__init__()
        self.expanded = False
        self.label = Gtk.Label(label=description, xalign=0, wrap=True,
                               wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.button = Gtk.Button(halign=Gtk.Align.START)
        self.button.add_css_class("ephyra-show-more")
        self.button.connect("clicked", lambda *_: self.set_expanded(not self.expanded))
        for child in (self.label, self.button):
            child.set_parent(self)
        unparent_children_on_destroy(self)
        self.set_expanded(False)

    def set_expanded(self, expanded):
        self.expanded = expanded
        self.label.set_lines(-1 if expanded else LINES)
        self.label.set_ellipsize(Pango.EllipsizeMode.NONE if expanded
                                 else Pango.EllipsizeMode.END)
        self.button.set_label("Show Less" if expanded else "Show More")
        # An int, as in widgets.details_toggle().
        self.button.update_state([Gtk.AccessibleState.EXPANDED], [int(expanded)])

    def _is_long(self, width):
        layout = self.label.create_pango_layout(self.label.get_label())
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_width(width * Pango.SCALE)
        return layout.get_line_count() > LINES

    def _button_height(self):
        return self.button.measure(Gtk.Orientation.VERTICAL, -1)[1]

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            sizes = [c.measure(orientation, -1) for c in (self.label, self.button)]
            return max(s[0] for s in sizes), max(s[1] for s in sizes), -1, -1
        height = self.label.measure(orientation, for_size)[1]
        if for_size > 0 and self._is_long(for_size):
            height += self._button_height()
        return height, height, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        long = self._is_long(width)
        self.button.set_child_visible(long)
        if not long:
            self.label.allocate(width, height, -1, None)
            return
        below = self._button_height()
        self.label.allocate(width, max(0, height - below), -1, None)
        place = Gdk.Rectangle()
        place.x, place.y = 0, height - below
        place.width = min(width, self.button.measure(Gtk.Orientation.HORIZONTAL, -1)[1])
        place.height = below
        self.button.size_allocate(place, -1)
