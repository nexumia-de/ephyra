""""Show All" of Continue Watching, Next Up and On This Device: a page
with all of a Home section's cards (docs/design.md, rule 4)."""
import json

from gi.repository import Adw, Gio, Gtk

from ephyra import download_actions, widgets
from ephyra.refresh import Fresh
from ephyra.videos.catalog import CONTINUE_WATCHING, NEXT_UP, ON_THIS_DEVICE

# More than anyone has under way; the server sorts, so what a longer list
# leaves out was watched longest ago.
LIMIT = 200
SHAPES = {CONTINUE_WATCHING: "landscape", NEXT_UP: "landscape", ON_THIS_DEVICE: "poster"}


class ShelfPage(Fresh, Adw.NavigationPage):
    def __init__(self, window, title, shape=None):
        super().__init__(title=title, tag="shelf")
        self.window = window
        self.store = Gio.ListStore.new(widgets.Item)
        self._shown = None
        self._requests = 0
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(widgets.loading_page(), "loading")
        self.stack.add_named(Adw.StatusPage(
            icon_name="folder-videos-symbolic", title="Nothing Here Now"), "empty")
        # The same 12 px side margins as a library's grid.
        grid = widgets.CardGrid(window.images, self.store, window.show_item,
                                shape or SHAPES[title])
        grid.set_margin_start(12)
        grid.set_margin_end(12)
        self.stack.add_named(Gtk.ScrolledWindow(
            child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER), "content")
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        if title == ON_THIS_DEVICE:
            # Loads now, and again after a scan of the video folders.
            download_actions.follow(window.offline.videos, self, self.refresh)
        else:
            self.refresh()

    def refresh(self, done=None):
        """Load the cards, also after watching something."""
        self.asked()
        self._requests += 1
        request = self._requests
        items = self.on_phone()
        if items is not None:
            self._show(items)
            self.answered(alone=self.window.offline.offline, done=done)
            return
        self.window.connection.call(
            self.fetch,
            lambda items, error: self._on_loaded(items, error, request, done))

    def on_phone(self):
        """The items when the server is not asked, else None."""
        if self.get_title() == ON_THIS_DEVICE:
            return self.window.offline.video_catalog.row(None)
        return None

    def fetch(self):
        """The server's items (in a worker)."""
        jellyfin = self.window.connection.jellyfin
        if self.get_title() == CONTINUE_WATCHING:
            return jellyfin.resume(LIMIT)
        return jellyfin.next_up(LIMIT)

    def with_phone(self, items):
        """The server's `items` and those only on the phone."""
        section = (self.get_title(), items, None, None)
        return self.window.offline.video_catalog.with_home([section])[0][1]

    def _on_loaded(self, items, error, request, done):
        offline = self.window.offline
        if request != self._requests or offline is None:
            return
        if error is None:
            offline.watching.learn(items)
            self._show(self.with_phone(items))
        elif self._shown is None:   # Else what is there stays.
            old = self.stack.get_child_by_name("error")
            if old:
                self.stack.remove(old)
            title = f"Can\u2019t Load {self.get_title()}"
            self.stack.add_named(widgets.error_page(title, str(error), self.refresh),
                                 "error")
            self.stack.set_visible_child_name("error")
        self.answered(error, done=done)

    def _show(self, items):
        # As text: the video folders' items change in place. Unchanged
        # cards stay, and with them the scroll position.
        shown = json.dumps(items, sort_keys=True)
        if shown != self._shown:
            self._shown = shown
            widgets.update_store(self.store, items)
        self.stack.set_visible_child_name("content" if items else "empty")
