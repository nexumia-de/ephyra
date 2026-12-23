"""Children side by side at their natural width, wrapping onto new lines
like words. GtkFlowBox aligns its children in columns, and AdwWrapBox
needs libadwaita 1.7, which CI and the previews do not have."""
from gi.repository import Gdk, Gtk


class WrapLayout(Gtk.LayoutManager):
    def __init__(self, spacing=6):
        super().__init__()
        self.spacing = spacing

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            widths = [child.measure(orientation, -1)[:2] for child in _shown(widget)]
            minimum = max((least for least, _ in widths), default=0)
            natural = sum(n for _, n in widths) + self.spacing * max(0, len(widths) - 1)
            return minimum, natural, -1, -1
        if for_size < 0:
            # The height for the least width: enough for any.
            for_size = self.do_measure(widget, Gtk.Orientation.HORIZONTAL, -1)[0]
        height = max((y + h for _c, _x, y, _w, h in self._places(widget, for_size)),
                     default=0)
        return height, height, -1, -1

    def do_allocate(self, widget, width, _height, _baseline):
        rtl = widget.get_direction() == Gtk.TextDirection.RTL
        for child, x, y, w, h in self._places(widget, width):
            place = Gdk.Rectangle()
            place.x, place.y = width - x - w if rtl else x, y
            place.width, place.height = w, h
            child.size_allocate(place, -1)

    def _places(self, widget, width):
        """(child, x, y, width, height) of every child."""
        found, x, y, line = [], 0, 0, 0
        for child in _shown(widget):
            least, natural = child.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
            w = max(least, min(natural, width))
            h = child.measure(Gtk.Orientation.VERTICAL, w)[1]
            if x and x + w > width:
                x, y, line = 0, y + line + self.spacing, 0
            found.append((child, x, y, w, h))
            x += w + self.spacing
            line = max(line, h)
        return found


def _shown(widget):
    child = widget.get_first_child()
    while child is not None:
        if child.should_layout():
            yield child
        child = child.get_next_sibling()
