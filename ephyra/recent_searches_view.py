"""The last searches as rows, on the search page while nothing is typed
(docs/design.md, rule 4)."""
from gi.repository import Adw, Gtk


class RecentSearchesPage(Adw.PreferencesPage):
    """search(term) after a tap on a row, clear() after Clear."""

    def __init__(self, search, clear):
        super().__init__()
        self._search = search
        button = Gtk.Button(label="Clear", valign=Gtk.Align.CENTER,
                            css_classes=["flat", "ephyra-touch"])
        button.update_property([Gtk.AccessibleProperty.LABEL],
                               ["Clear Recent Searches"])
        button.connect("clicked", lambda *_: clear())
        self.group = Adw.PreferencesGroup(title="Recent Searches",
                                          header_suffix=button)
        self.add(self.group)
        self.terms, self.rows = [], []

    def show_terms(self, terms):
        # The same rows stay: one may be under a finger.
        if terms == self.terms:
            return
        self.terms = list(terms)
        for row in self.rows:
            self.group.remove(row)
        self.rows = [self._row(term) for term in terms]
        for row in self.rows:
            self.group.add(row)

    def _row(self, term):
        row = Adw.ActionRow(title=term, use_markup=False, title_lines=1,
                            activatable=True)
        row.add_prefix(Gtk.Image(icon_name="document-open-recent-symbolic"))
        # Not `self`: the row would keep the page that holds it.
        search = self._search
        row.connect("activated", lambda *_: search(term))
        return row
