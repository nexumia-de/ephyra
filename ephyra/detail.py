"""An item's page: backdrop, facts, Play/Resume, overview, and its seasons,
episodes, tracks or children."""
import json
from datetime import datetime

from gi.repository import Adw, GLib, Gtk, Pango
from phosh_toolkit.http import HttpError

from ephyra import (
    album_header,
    detail_downloads,
    detail_marks,
    detail_uploads,
    genres,
    images,
    series_header,
    text,
    widgets,
)
from ephyra.overview import Overview
from ephyra.refresh import Fresh
from ephyra.track_queue import album_tracks, queue_from

CONTAINERS = ("BoxSet", "Folder", "CollectionFolder", "Playlist")


def _label(css=(), **props):
    label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                      **props)
    for c in css:
        label.add_css_class(c)
    return label


def _dimmed(label):
    label.add_css_class("dimmed")
    return label


class DetailPage(Fresh, Adw.NavigationPage):
    def __init__(self, window, item):
        super().__init__(title=item.get("Name", ""))
        self.window = window
        self.item = item
        self._requests = 0
        # What the page was built from, as text.
        self._shown = None
        self.tracks = []
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(widgets.loading_page(), "loading")
        # The content is replaced in here, so that it keeps its place.
        self.content = Adw.Bin()
        self.stack.add_named(Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.content), "content")
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.load()

    def refresh(self, done=None):
        self.load(done)

    def load(self, done=None):
        conn = self.window.connection
        offline = self.window.offline
        self.asked()
        self._requests += 1
        request = self._requests
        if offline.offline or offline.watching.local_only(self.item["Id"]):
            # No server, or an item the server does not know: the pages
            # are made from what is on the phone.
            self._load_local(done)
            return
        conn.call(self._fetch, lambda result, error: self._on_loaded(
            result, error, request, done), conn.jellyfin)

    def _fetch(self, source):
        """The item, its children and Next Up from `source`: the server
        (a worker) or the catalog of downloads (ephyra/offline/catalog.py)."""
        item_id = self.item["Id"]
        kind = self.item.get("Type")
        local = not hasattr(source, "views")
        item = source.item(item_id)
        children = []
        if kind == "Series":
            children = source.seasons(item_id)
        elif kind == "Season":
            children = source.episodes(item["SeriesId"], item_id)
        elif local:
            children = []
        elif kind == "MusicAlbum":
            # Disc by disc, track by track (ItemSortBy).
            children = source.items(item_id, limit=200,
                                    sort="ParentIndexNumber,IndexNumber,SortName")["Items"]
        elif kind in CONTAINERS or item.get("IsFolder"):
            children = source.items(item_id, limit=200)["Items"]
        next_up = source.next_up(1, item_id) if kind == "Series" else []
        if kind == "Season" and children:
            # "6 episodes" as the list below shows them.
            item = {**item, "ChildCount": len(children)}
        return item, children, next_up

    def _load_local(self, done=None):
        alone = not self.window.offline.watching.local_only(self.item["Id"])
        try:
            result = self._fetch(self.window.offline.catalog_for(self.item["Id"]))
        except HttpError as e:
            self._show(None, e)
            self.answered(e, done=done)
        else:
            self._show(result, None)
            self.answered(alone=alone, done=done)

    def _on_loaded(self, result, error, request, done):
        offline = self.window.offline
        if request != self._requests or offline is None:
            return
        if error is not None and offline.offline and offline.has_local():
            # The server went away meanwhile.
            self._load_local(done)
            return
        self._show(result, error)
        self.answered(error, done=done)

    def _show(self, result, error):
        if error is not None:
            if self._shown is not None:
                return          # What is there stays.
            old = self.stack.get_child_by_name("error")
            if old:
                self.stack.remove(old)
            self.stack.add_named(widgets.error_page(
                "Can\u2019t Load This", str(error), self.load), "error")
            self.stack.set_visible_child_name("error")
            return
        self.item, children, next_up = result
        self.window.offline.watching.learn([self.item, *children, *next_up])
        self.set_title(self.item.get("Name", ""))
        # Without the server some buttons are off.
        shown = json.dumps([*result, self.window.offline.offline], sort_keys=True)
        if shown != self._shown:
            self._shown = shown
            widgets.keep_place(self.content)
            self.content.set_child(self._build(children, next_up))
        self.stack.set_visible_child_name("content")

    # --- layout --------------------------------------------------------

    def _build(self, children, next_up):
        item = self.item
        kind = item.get("Type")
        album = kind == "MusicAlbum"
        self.tracks = album_tracks(item, children) if album else []
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ref = images.detail_backdrop(item)
        if ref and not album:
            art = widgets.Artwork(16 / 9, max_height=360)
            fade = Gtk.Box()
            fade.add_css_class("ephyra-backdrop-fade")
            art.add_overlay(fade)
            art.show(self.window.images, ref, 960, widgets.icon_for(item))
            clamp = Adw.Clamp(maximum_size=1100, child=art, tightening_threshold=1100)
            outer.append(clamp)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_start=12, margin_end=12, margin_top=12,
                      margin_bottom=24)
        outer.append(Adw.Clamp(maximum_size=900, child=box))

        if album:
            # The square cover albums have, where a movie has its backdrop.
            box.append(album_header.cover(self.window, item))
        title = _label(("title-1",), label=series_header.title(item))
        if kind == "Episode" and item.get("SeriesName"):
            # The link's 44 px already space it from the title.
            title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            title.append(series_header.series_link(self.window, item))
            title.append(_label(("title-1",), label=item.get("Name", "")))
        box.append(title)
        facts = text.facts(item)
        if facts:
            box.append(_dimmed(_label(label=facts)))
        if item.get("MediaType") in ("Video", "Audio"):
            box.append(self._play_buttons(item))
        elif self.tracks:
            box.append(album_header.play_buttons(self.window, self.tracks))
        elif kind in ("Series", "Season"):
            box.append(series_header.buttons(self.window, item, children, next_up))
        if item.get("Taglines"):
            box.append(_label(("heading",), label=item["Taglines"][0]))
        if item.get("Overview"):
            box.append(Overview(item["Overview"]))
        local = self.window.offline.watching.local_only(item["Id"])
        if item.get("Genres"):
            library = genres.library_kind(item)
            if library and not local and not self.window.offline.offline:
                box.append(genres.buttons(self.window, library, item["Genres"]))
            else:
                box.append(_dimmed(_label(("caption",),
                                          label=", ".join(item["Genres"]))))
        if kind == "Series":
            if local:
                box.append(detail_uploads.button(self.window, item))
            if next_up:
                box.append(self._section("Next Up", self._rows(next_up, episode=True)))
            if children:
                box.append(self._section("Seasons", self._rows(children)))
            if not local:
                # A setting: below what the page is opened for.
                smart = detail_downloads.smart_group(self.window, item)
                smart.set_margin_top(12)
                box.append(smart)
        elif kind == "Season" and children:
            box.append(detail_uploads.button(self.window, item) if local
                       else detail_downloads.season_button(self.window, children))
            box.append(self._section("Episodes", self._rows(children, episode=True)))
        elif kind == "MusicAlbum" and children:
            box.append(self._section("Tracks", self._rows(children, track=True)))
        elif children:
            flow = widgets.card_box(self.window.images, children,
                                    self.window.show_item)
            box.append(self._section("Items", flow))
        return outer

    def _play_buttons(self, item):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        row = Gtk.Box(spacing=8, css_classes=["ephyra-play-row"])
        resume = text.resume_seconds(item)
        play = Gtk.Button(halign=Gtk.Align.START)
        play.add_css_class("pill")
        play.add_css_class("suggested-action")
        content = Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                    can_shrink=True,
                                    label=f"Resume {text.clock(resume)}"
                                    if resume else "Play")
        play.set_child(content)
        play.connect("clicked", lambda *_: self.window.play(self.item, resume))
        row.append(play)
        if resume:
            restart = Gtk.Button(icon_name="media-skip-backward-symbolic",
                                 valign=Gtk.Align.CENTER,
                                 tooltip_text="Play from Start")
            restart.update_property([Gtk.AccessibleProperty.LABEL],
                                    ["Play from Start"])
            restart.add_css_class("circular")
            restart.add_css_class("ephyra-touch")
            restart.connect("clicked", lambda *_: self.window.play(self.item, 0))
            row.append(restart)
        only = self.window.offline.watching.local_only(item["Id"])
        for button in detail_marks.buttons(self.window, item):
            row.append(button)
        box.append(row)
        if item.get("MediaType") == "Video" and not only:
            box.append(detail_downloads.item_controls(self.window, item))
        elif only and item.get("MediaType") == "Video":
            box.append(detail_uploads.button(self.window, item))
            box.append(detail_uploads.phone_mark(self.window, item))
        if resume:
            bar = Gtk.ProgressBar(fraction=text.played_fraction(item))
            box.append(bar)
        ends = text.ends_at(item, datetime.now(), resume)
        if ends and item.get("MediaType") == "Video":
            box.append(_dimmed(_label(("caption",), label=ends)))
        return box

    def _section(self, title, child):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=12)
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("title-4")
        box.append(label)
        box.append(child)
        return box

    def _rows(self, items, episode=False, track=False):
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        rows = [(child, self._row(child, episode, track)) for child in items]
        for _child, row in rows:
            listbox.append(row)
        if episode:
            detail_downloads.show_states(self.window, listbox, rows)
        return listbox

    def _row(self, child, episode, track):
        name = child.get("Name", "")
        if (episode or track) and child.get("IndexNumber") is not None:
            name = f"{child['IndexNumber']}. {name}"
        if episode and child.get("SeriesName") and self.item.get("Type") == "Series":
            name = f"{text.episode_code(child)} · {child.get('Name', '')}"
        row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                            activatable=True, title_lines=2)
        sub = text.length(child) if episode \
            else text.duration(child.get("RunTimeTicks")) if track \
            else text.subtitle(child)
        if sub:
            row.set_subtitle(GLib.markup_escape_text(sub))
        if not track:
            art = widgets.thumbnail(self.window.images, child, landscape=episode)
            if episode:
                art.show_progress(child)
            row.add_prefix(art)
        data = child.get("UserData") or {}
        if data.get("Played"):
            check = Gtk.Image(icon_name="object-select-symbolic",
                              tooltip_text="Played")
            check.update_property([Gtk.AccessibleProperty.LABEL], ["Played"])
            check.add_css_class("accent")
            row.add_suffix(check)
        if episode or track:
            verb = "Resume" if text.resume_seconds(child) else "Play"
            play = Gtk.Button(icon_name="media-playback-start-symbolic",
                              valign=Gtk.Align.CENTER, tooltip_text=verb)
            play.update_property([Gtk.AccessibleProperty.LABEL], [f"{verb} {name}"])
            play.add_css_class("flat")
            play.add_css_class("circular")
            play.add_css_class("ephyra-touch")
            play.connect("clicked", lambda *_: self._play(
                child, text.resume_seconds(child)))
            row.add_suffix(play)
        if track:
            row.connect("activated", lambda *_: self._play(child, 0))
        else:
            row.connect("activated", lambda *_: self.window.show_item(child))
        return row

    def _play(self, child, start):
        """A track plays the rest of the album after it."""
        if self.tracks:
            queue = queue_from(self.tracks, child)
            self.window.play(queue.current, start, queue=queue)
        else:
            self.window.play(child, start)
