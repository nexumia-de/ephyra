"""The first lines of a Home section's cards (docs/design.md, rule 4)."""
from gi.repository import GLib, GObject, Gtk

from ephyra import widgets

LINES = 2


class CardRows(widgets.CardFlow):
    """Two lines of cards, however many the width puts on a line; at
    least `at_least` cards. `more` is true while items are left out.
    `width`: of the rows these replace, 0 without any; with fewer cards
    than those the page would shrink for a moment and lose its place."""

    more = GObject.Property(type=bool, default=False)

    def __init__(self, images, items, on_activate, shape="poster", at_least=0,
                 width=0):
        super().__init__(images, on_activate, shape)
        self.items = items
        self.at_least = at_least
        self.shown = 0
        self._fitting = 0
        # Two per line until the first allocation tells the width.
        self._fit(2)
        if width:
            self._fit(self._columns(width))

    def do_size_allocate(self, width, height, baseline):
        widgets.CardFlow.do_size_allocate(self, width, height, baseline)
        columns = self._columns(width)
        # Cards cannot come or go during an allocation; the idle source
        # runs before the next frame.
        if self._count(columns) != self.shown and not self._fitting:
            self._fitting = GLib.idle_add(self._fit_now,
                                          priority=GLib.PRIORITY_HIGH_IDLE)

    def _fit_now(self):
        self._fitting = 0
        self._fit(self._columns(self.get_width()))
        return GLib.SOURCE_REMOVE

    def _columns(self, width):
        """How many cards GtkFlowBox puts on a line: by natural width."""
        first = self.get_child_at_index(0)
        if first is None:
            return 2
        natural = first.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        spacing = self.get_column_spacing()
        fitting = (width + spacing) // (natural + spacing)
        return min(max(fitting, self.get_min_children_per_line()),
                   self.get_max_children_per_line())

    def _count(self, columns):
        return min(len(self.items), max(LINES * columns, self.at_least))

    def _fit(self, columns):
        count = self._count(columns)
        for item in self.items[self.shown:count]:
            self.add_item(item)
        for index in range(self.shown - 1, count - 1, -1):
            self.remove(self.get_child_at_index(index))
        self.shown = count
        self.more = count < len(self.items)
