"""Home: what to go on with, what is on the phone and the newest items of
each library, a few lines of each (docs/design.md, rule 4)."""
import json
import logging

from gi.repository import Adw, GObject, Gtk

from ephyra import download_actions, widgets
from ephyra.card_rows import CardRows
from ephyra.refresh import Fresh
from ephyra.videos.catalog import CONTINUE_WATCHING, NEXT_UP, ON_THIS_DEVICE

DOWNLOADED = "Downloaded"
# What is asked of the server for a section: two lines of eight posters,
# the most in the 1400 px clamp. Fewer of the wider 16:9 cards fit, so an
# answer this long always has more than is shown.
LIMIT = 16
# Three lines on the phone: the section most visits start for.
CONTINUE_AT_LEAST = 6

log = logging.getLogger("ephyra.home")


class HomeView(Fresh, Gtk.Stack):
    """Continue Watching, Next Up, Downloaded, On This Device and the
    newest items of each library; offline what is on the phone."""

    def __init__(self, window, main):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.window, self.main = window, main
        self.add_named(widgets.loading_page(), "loading")
        self.add_named(Adw.StatusPage(
            icon_name="folder-videos-symbolic", title="Nothing Here Yet",
            description="Add media to your Jellyfin libraries to see it here"),
            "empty")
        self.clamp = Adw.Clamp(maximum_size=1400)
        self.add_named(Gtk.ScrolledWindow(
            child=self.clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "content")
        # (title, library id) -> (its items as text, its widget)
        self._sections = {}
        self._requests = 0
        self._phone = []
        self.load()
        # A scan of the video folders that ends later adds its row.
        download_actions.follow(window.offline.videos, self, self._on_videos)

    def _on_videos(self):
        catalog = self.window.offline.video_catalog
        if [i["Id"] for i in catalog.row()] != self._phone and self.get_mapped():
            self.load()

    def refresh(self, done=None):
        self.load(done)

    def load(self, done=None):
        jellyfin = self.window.connection.jellyfin
        views = self.main.views
        self._requests += 1
        request = self._requests
        self.asked()
        log.debug("home: request %d for %d libraries", request, len(views))
        offline = self.window.offline
        if offline.offline and offline.has_local():
            # Nothing to ask: what is on the phone. Without downloads the
            # request fails and the error page offers to try again.
            self._on_loaded([], None, request, done, alone=True)
            return

        def fetch():
            sections = [(CONTINUE_WATCHING, jellyfin.resume(LIMIT), "landscape", None),
                        (NEXT_UP, jellyfin.next_up(LIMIT), "landscape", None)]
            for view in views:
                if view.get("CollectionType") in ("movies", "tvshows", "music"):
                    sections.append((f"Latest {view['Name']}",
                                     jellyfin.latest(view["Id"], LIMIT), "poster",
                                     view["Id"]))
            return sections

        self.window.connection.call(
            fetch, lambda sections, error: self._on_loaded(sections, error,
                                                           request, done))

    def _on_loaded(self, sections, error, request, done=None, alone=False):
        log.debug("home: answer %d: %s", request,
                  "error" if error is not None else f"{len(sections)} sections")
        offline = self.window.offline
        if request != self._requests or offline is None:
            return
        local = offline.catalog.row() if offline.downloads.has_downloads() else []
        phone = offline.video_catalog.row() if offline.videos.has_videos() else []
        if error is not None and (local or phone) and offline.offline:
            sections, error, alone = [], None, True
        elif error is None:
            offline.watching.learn([i for _t, items, *_ in sections for i in items])
            sections = offline.video_catalog.with_home(sections)
        if error is None:
            # After what to go on with, before the libraries (P10).
            going_on = [s for s in sections if s[3] is None]
            latest = [s for s in sections if s[3] is not None]
            sections = going_on + [(DOWNLOADED, local, "landscape", None),
                                   (ON_THIS_DEVICE, phone, "poster", None)] + latest
        self._phone = [i["Id"] for i in phone]
        if error is None:
            self._show([s for s in sections if s[1]])
        elif self.get_visible_child_name() in ("loading", "error"):
            old = self.get_child_by_name("error")
            if old:
                self.remove(old)
            self.add_named(widgets.error_page("Can\u2019t Load Home", str(error),
                                              self.load), "error")
            self.set_visible_child_name("error")
        self.answered(error, alone, done)

    def _show(self, sections):
        """Sections with the same cards as before stay as they are, and
        with them the pictures and the scroll position."""
        before, self._sections = self._sections, {}
        for title, items, shape, view_id in sections:
            # As text: the video folders' items change in place.
            shown = json.dumps(items, sort_keys=True)
            old = before.get((title, view_id))
            self._sections[title, view_id] = old if old and old[0] == shown \
                else (shown, self._section(title, items, shape, view_id))
        if list(before.values()) != list(self._sections.values()):
            widgets.keep_place(self.clamp)
            for _shown, section in before.values():
                section.get_parent().remove(section)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=30,
                          margin_top=18, margin_bottom=24, margin_start=12,
                          margin_end=12)
            for _shown, section in self._sections.values():
                box.append(section)
            self.clamp.set_child(box)
        self.set_visible_child_name("content" if sections else "empty")

    def _section(self, title, items, shape, view_id):
        rows = CardRows(self.window.images, items, self.window.show_item, shape,
                        CONTINUE_AT_LEAST if title == CONTINUE_WATCHING else 0,
                        widgets.shown_width(self.clamp))
        section = widgets.section(title, rows,
                                  lambda: self._show_all(title, view_id))
        if view_id is None:
            # A library always has its button: there is more in it than new.
            rows.bind_property("more", section.show_all, "visible",
                               GObject.BindingFlags.SYNC_CREATE)
        return section

    def _show_all(self, title, view_id):
        if view_id is not None:
            self.main.show(view_id, latest=True)
        elif title == DOWNLOADED:
            self.main.show("downloads")
        else:
            self.window.show_shelf(title)
