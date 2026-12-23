"""The Downloads page: movies and series on the phone with their state,
smart downloads marked, and what is waiting or wrong
(docs/downloads.md#the-downloads-page); the uploads above them."""
from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.downloads import FOLDER

from ephyra import download_actions, images, text, widgets
from ephyra.offline import download_folder, manager, summary
from ephyra.uploads_group import UploadsGroup


class DownloadsPage(Gtk.Stack):
    def __init__(self, window):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.window = window
        self.offline = window.offline
        self.downloads = self.offline.downloads
        self._signature = None
        self._expanded = set()
        self._banner_action = None
        self._rows = {}        # item id -> the row that shows its state
        self._series_rows = {}  # series id -> the row that sums it up
        self.add_named(Adw.StatusPage(
            icon_name="folder-download-symbolic", title="No Downloads",
            description="Download movies and episodes from their pages to "
                        "watch them without a connection"), "empty")
        self.banner = Adw.Banner(button_label="Continue")
        self.banner.connect("button-clicked", self._on_banner)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24,
                                margin_top=18, margin_bottom=24, margin_start=12,
                                margin_end=12)
        # Uploads of videos only on the phone, above the downloads.
        self.uploads = UploadsGroup(window, self._rebuild)
        self.uploads.set_margin_top(18)
        self.uploads.set_margin_start(12)
        self.uploads.set_margin_end(12)
        lists = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        lists.append(self.uploads)
        lists.append(self.list_box)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self.banner)
        content.append(self.uploads.banner)
        content.append(Gtk.ScrolledWindow(
            child=Adw.Clamp(maximum_size=900, child=lists),
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        self.add_named(content, "list")
        self.uploads.follow(self)
        download_actions.follow(self.downloads, self, self._on_changed)

    def load(self):
        self._rebuild()

    # --- updating ---------------------------------------------------------

    def _on_changed(self, *_):
        signature = self._make_signature()
        if signature != self._signature:
            self._rebuild()
        else:
            self._update()

    def _make_signature(self):
        index = self.downloads.index
        return tuple((r.id, r.smart) for r in index.movies()) + tuple(
            (r.id, r.smart) for r in index.episodes()) + (
            tuple(self.offline.smart.own_series()),)

    def _jobs(self):
        return self.downloads.media_jobs()

    def _update(self):
        jobs = self._jobs()
        for item_id, row in self._rows.items():
            row.set_subtitle(GLib.markup_escape_text(
                self._subtitle(item_id, jobs)))
        for series_id, row in self._series_rows.items():
            row.set_subtitle(GLib.markup_escape_text(
                self._series_subtitle(series_id, jobs)))
        self._update_banner()

    def _update_banner(self):
        blocked = self.downloads.downloader.blocked
        problem = self.downloads.folder_problem()
        if blocked is not None:
            folder = getattr(blocked, "kind", "") == FOLDER
            self.banner.set_title(GLib.markup_escape_text(
                f"{blocked} · downloads wait until it is back" if folder
                else f"Downloads are waiting: {blocked}"))
            self.banner.set_button_label("Try Again" if folder else "Continue")
            self._banner_action = "resume"
            self.banner.set_revealed(True)
        elif problem and self.downloads.unavailable():
            self.banner.set_title(GLib.markup_escape_text(
                f"{problem} · its downloads are not available until it is back"))
            self.banner.set_button_label("Try Again")
            self._banner_action = "recheck"
            self.banner.set_revealed(True)
        elif self.offline.smart.paused() and self.offline.smart.own_series():
            self.banner.set_title("Smart downloads paused: space limit reached")
            self.banner.set_button_label("")
            self._banner_action = None
            self.banner.set_revealed(True)
        else:
            self.banner.set_revealed(False)

    def _on_banner(self, *_):
        if self._banner_action == "resume":
            self.downloads.downloader.resume()
        elif self._banner_action == "recheck":
            # A folder can come back without a mount (renamed back, made again).
            download_folder.may_be_back(self.downloads)

    # --- building ---------------------------------------------------------

    def _rebuild(self):
        self._signature = self._make_signature()
        index = self.downloads.index
        child = self.list_box.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.list_box.remove(child)
            child = following
        self._rows = {}
        self._series_rows = {}
        if not len(index):
            self.set_visible_child_name("empty" if self.uploads.empty else "list")
            self.banner.set_revealed(False)
            return
        jobs = self._jobs()
        movies = index.movies()
        if movies:
            group = Adw.PreferencesGroup(title="Movies")
            for record in sorted(movies, key=lambda r: (index.item(r.id) or {}).get("SortName", r.id)):
                group.add(self._row(record, jobs))
            self.list_box.append(group)
        series = sorted(index.series_ids(), key=self._series_sort_name)
        if series:
            group = Adw.PreferencesGroup(title="Shows")
            for series_id in series:
                group.add(self._series(series_id, jobs))
            self.list_box.append(group)
        self.set_visible_child_name("list")
        self._update_banner()

    def _series_name(self, series_id):
        index = self.downloads.index
        first = index.item(index.episodes(series_id)[0].id) or {}
        return ((index.parents.get(series_id) or {}).get("Name")
                or first.get("SeriesName") or "Series")

    def _series_sort_name(self, series_id):
        parent = self.downloads.index.parents.get(series_id) or {}
        return (parent.get("SortName") or self._series_name(series_id)).casefold()

    def _series(self, series_id, jobs):
        index = self.downloads.index
        records = index.episodes(series_id)
        parent = index.parents.get(series_id) or {"Id": series_id}
        name = self._series_name(series_id)
        expander = Adw.ExpanderRow(title=GLib.markup_escape_text(name),
                                   expanded=series_id in self._expanded)
        expander.connect("notify::expanded", self._on_expanded, series_id)
        art = widgets.Artwork(2 / 3)
        art.set_size_request(40, -1)
        art.set_valign(Gtk.Align.CENTER)
        art.set_margin_top(6)
        art.set_margin_bottom(6)
        art.show(self.window.images, images.primary(parent), 40, "video-display-symbolic")
        expander.add_prefix(art)
        expander.set_subtitle(GLib.markup_escape_text(
            self._series_subtitle(series_id, jobs)))
        self._series_rows[series_id] = expander
        for record in records:
            expander.add_row(self._row(record, jobs, episode=True))
        return expander

    def _series_subtitle(self, series_id, jobs):
        """"4 episodes · 1 of 4 done" until all are finished, then their
        size and what Smart Downloads keep."""
        records = self.downloads.index.episodes(series_id)
        parts = [f"{len(records)} episode" + ("" if len(records) == 1 else "s")]
        now = summary.summary(self.downloads.state(r.id, jobs)[0] for r in records)
        if now.state in (manager.DOWNLOADING, manager.FAILED_STATE):
            parts.append(f"{now.done} of {now.total} done")
            if now.stopped:
                parts.append(f"{now.stopped} stopped")
            return " · ".join(parts)
        total = sum(r.size for r in records)
        if total:
            parts.append(text.size(total))
        if self.offline.smart.series(series_id)["smart"]:
            done, wanted = self.offline.smart.kept(series_id)
            parts.append(f"{done} of {wanted} kept" if wanted else "Smart")
        return " · ".join(parts)

    def _on_expanded(self, expander, _pspec, series_id):
        (self._expanded.add if expander.get_expanded() else self._expanded.discard)(series_id)

    def _row(self, record, jobs, episode=False):
        item = self.downloads.index.item(record.id) or {"Id": record.id}
        name = item.get("Name", "")
        if episode:
            name = f"{text.episode_code(item)} · {name}".lstrip(" ·")
        row = Adw.ActionRow(title=GLib.markup_escape_text(name), activatable=True,
                            title_lines=2)
        row.set_subtitle(GLib.markup_escape_text(self._subtitle(record.id, jobs)))
        art = widgets.Artwork(16 / 9 if episode else 2 / 3)
        width = 96 if episode else 40
        art.set_size_request(width, -1)
        art.set_valign(Gtk.Align.CENTER)
        art.set_margin_top(6)
        art.set_margin_bottom(6)
        art.show(self.window.images, images.primary(item), width, widgets.icon_for(item))
        row.add_prefix(art)
        if record.smart:
            tag = Gtk.Label(label="Smart", valign=Gtk.Align.CENTER,
                            tooltip_text="Downloaded by Smart Downloads")
            tag.add_css_class("caption")
            tag.add_css_class("dimmed")
            row.add_suffix(tag)
        remove = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text="Remove Download")
        remove.update_property([Gtk.AccessibleProperty.LABEL],
                               [f"Remove {item.get('Name', 'download')}"])
        remove.add_css_class("flat")
        remove.add_css_class("circular")
        remove.connect("clicked", lambda *_: download_actions.remove(
            self.window, [record.id], f"Removed “{item.get('Name', 'download')}”"))
        row.add_suffix(remove)
        row.connect("activated", self._on_activated, record.id, item)
        self._rows[record.id] = row
        return row

    def _subtitle(self, item_id, jobs):
        record = self.downloads.index.get(item_id)
        state, _fraction = self.downloads.state(item_id, jobs)
        line = download_actions.status(self.window, item_id, jobs)
        item = self.downloads.index.item(item_id) or {}
        run = text.duration(item.get("RunTimeTicks"))
        if state == manager.READY and run:
            line = f"{run} · {line}"
        return line if record else ""

    def _on_activated(self, _row, item_id, item):
        state, _fraction = self.downloads.state(item_id)
        if state in (manager.FAILED_STATE, manager.PAUSED_STATE):
            download_actions.retry(self.window, item_id)
        else:
            self.window.show_item(item)
