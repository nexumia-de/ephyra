"""The uploads on the Downloads page (docs/uploads.md): a banner for what
keeps them waiting, and a row for each video in the queue."""
from gi.repository import Adw, GLib, Gtk

from ephyra import download_actions, images, text, upload_actions, widgets
from ephyra.videos import uploads


class UploadsGroup(Adw.PreferencesGroup):
    """`changed()` is called when the group got its first or lost its
    last row."""

    def __init__(self, window, changed):
        super().__init__(title="Uploads", visible=False)
        self.window, self.uploads = window, window.offline.uploads
        self.changed = changed
        self.banner = Adw.Banner(button_label="Continue")
        self.banner.connect("button-clicked", lambda *_: self.uploads.uploader.resume())
        self._rows = {}

    def follow(self, page):
        """Update while `page` is on screen."""
        download_actions.follow(self.uploads, page, self.update)

    @property
    def empty(self):
        return not self._rows

    def update(self):
        jobs = self.uploads.jobs()
        ids = list(jobs)
        if ids != list(self._rows):
            was = self.empty
            for row in self._rows.values():
                self.remove(row)
            self._rows = {i: self._row(i) for i in ids}
            for row in self._rows.values():
                self.add(row)
            self.set_visible(bool(ids))
            if was != self.empty:
                self.changed()
        for entry_id, row in self._rows.items():
            row.set_subtitle(GLib.markup_escape_text(
                upload_actions.status(self.window, entry_id, jobs)))
        problem = self.uploads.blocked()
        self.banner.set_title(GLib.markup_escape_text(f"Uploads are waiting: {problem}"))
        self.banner.set_button_label("Continue" if self.uploads.configured else "")
        self.banner.set_revealed(bool(problem))

    def _row(self, entry_id):
        item = self.uploads.videos.by_id.get(entry_id) or {"Id": entry_id}
        episode = item.get("Type") == "Episode"
        name = self.uploads.name(entry_id)
        title = f"{item['SeriesName']} {text.episode_code(item)} · {name}" if episode else name
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), activatable=True,
                            title_lines=2)
        art = widgets.Artwork(16 / 9 if episode else 2 / 3)
        width = 96 if episode else 40
        art.set_size_request(width, -1)
        art.set_valign(Gtk.Align.CENTER)
        art.set_margin_top(6)
        art.set_margin_bottom(6)
        art.show(self.window.images, images.primary(item), width, widgets.icon_for(item))
        row.add_prefix(art)
        cancel = Gtk.Button(icon_name="process-stop-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text="Cancel Upload")
        cancel.update_property([Gtk.AccessibleProperty.LABEL], [f"Cancel upload of {name}"])
        cancel.add_css_class("flat")
        cancel.add_css_class("circular")
        cancel.connect("clicked", lambda *_: self.uploads.cancel([entry_id]))
        row.add_suffix(cancel)
        row.connect("activated", self._on_activated, entry_id)
        return row

    def _on_activated(self, _row, entry_id):
        if self.uploads.state(entry_id)[0] == uploads.STOPPED:
            self.uploads.retry([entry_id])
        elif entry_id in self.uploads.videos.by_id:
            self.window.show_item(self.uploads.videos.by_id[entry_id])
