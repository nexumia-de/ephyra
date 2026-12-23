"""The rows of Preferences → Library → Video Folders
(docs/local-videos.md): the toolkit's group, with a switch and a remove
button on every folder, `~/Videos` included."""
from gi.repository import Adw, Gtk
from phosh_toolkit.folder_group import FolderGroup, toast_target
from phosh_toolkit.widgets import weakly


class VideoFolderGroup(FolderGroup):
    """`folders` is a VideoFolders."""

    def rebuild(self):
        super().rebuild()
        for folder in self.folders.folders():
            self._add_switch(self.row_for(folder.path), folder)

    def _add_switch(self, row, folder):
        switch = Gtk.Switch(active=folder.enabled, valign=Gtk.Align.CENTER)
        switch.update_property([Gtk.AccessibleProperty.LABEL], [f"Use {folder.name}"])
        # docs/closed-pages.md
        switch.connect("notify::active", weakly(self._on_folder_switch), folder.path)
        # The switch first, the remove button at the end of the row.
        row.remove(row.remove_button)
        row.add_suffix(switch)
        row.add_suffix(row.remove_button)
        row.set_activatable_widget(switch)
        row.switch = switch

    def _on_folder_switch(self, switch, _pspec, path):
        self.folders.set_on(path, switch.get_active())
        self.emit("changed")

    def add_paths(self, paths):
        """As the toolkit's, but says so when nothing new was chosen."""
        added = super().add_paths(paths)
        target = toast_target(self)
        if not added and target is not None:
            target.add_toast(Adw.Toast(title="Already in the list"))
        return added
