"""The home network on the first page: optional, so it is one row that
unfolds the connection form's group below it (docs/connection.md)."""
import weakref

from gi.repository import Adw, GLib, Gtk


class HomeNetworkSection:
    """`groups` go onto the page below Connect. Unfolded from the start
    when the form has a home network already, and as soon as something is
    wrong with the local address: Connect checks that one too."""

    def __init__(self, form):
        self.form = form
        self.row = Adw.ActionRow(
            title="Home Network", activatable=True,
            subtitle="Optional, can be set later in Preferences")
        self.arrow = Gtk.Image()
        self.row.add_suffix(self.arrow)
        # The rows know it only weakly, as it holds them
        # (docs/closed-pages.md).
        me = weakref.ref(self)
        self.row.connect("activated", lambda *_: me()._on_activated())
        header = Adw.PreferencesGroup()
        header.add(self.row)
        # The row above is its heading.
        form.home.set_title("")
        self.groups = [header, form.home]
        self.set_expanded(bool(form.local.get_text() or form.networks))

        def marked(*_):
            section = me()
            if section is not None:     # the page may be going
                section._on_local_marked()
        form.local.connect("notify::css-classes", marked)

    @property
    def expanded(self):
        return self.form.home.get_visible()

    def set_expanded(self, expanded):
        self.form.home.set_visible(expanded)
        self.arrow.set_from_icon_name(
            "pan-up-symbolic" if expanded else "pan-down-symbolic")
        # An int: the state is true, false or undefined.
        self.row.update_state([Gtk.AccessibleState.EXPANDED], [int(expanded)])

    def _on_local_marked(self):
        if self.form.local.has_css_class("error") and not self.expanded:
            self.set_expanded(True)

    def _on_activated(self):
        self.set_expanded(not self.expanded)
        if self.expanded:
            # Most of it would unfold below the screen's edge.
            self.row.add_tick_callback(self._scroll_to_home)

    def _scroll_to_home(self, _row, _clock):
        home = self.form.home
        if self.expanded and home.get_height() == 0:
            return GLib.SOURCE_CONTINUE     # not laid out yet
        viewport = home.get_ancestor(Gtk.Viewport)
        if self.expanded and viewport is not None:
            viewport.scroll_to(home, None)
        return GLib.SOURCE_REMOVE
