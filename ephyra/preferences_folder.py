"""Preferences → Downloads → Download Folder: the folder for videos and
subtitles, and the offer to move what is downloaded already
(docs/downloads.md#a-folder-of-your-own)."""
from gi.repository import Adw
from phosh_toolkit.folder_row import FolderRow

from ephyra import text


def build(window, dialog):
    """The group; `dialog` shows the toasts."""
    downloads = window.offline.downloads
    group = Adw.PreferencesGroup(
        title="Download Folder",
        description="Videos and subtitles go to this folder, named as other "
                    "players expect, for example on the memory card. Without "
                    "one, downloads stay in the app. Posters always do.")
    row = FolderRow("Folder", downloads.folder or None,
                    choose_title="Choose Download Folder")
    group.add(row)

    def changed(row):
        elsewhere = downloads.set_folder(row.path)
        if elsewhere:
            _offer_move(window, dialog, elsewhere, row)

    row.connect("changed", changed)
    return group


def _offer_move(window, dialog, count, row):
    downloads = window.offline.downloads
    size = sum(r.size for r in downloads.index.records.values()
               if r.complete and r.home != downloads.folder)
    dialog_ = Adw.AlertDialog(
        heading="Move Downloads?",
        body=(
            f"{count} download{'' if count == 1 else 's'} ({text.size(size)}) "
            "are in the previous place. Move them to the new folder? Each "
            "file is copied first and removed there afterwards. Keep them "
            "where they are and they stay available."))
    dialog_.add_response("keep", "Keep Them")
    dialog_.add_response("move", "Move Downloads")
    dialog_.set_response_appearance("move", Adw.ResponseAppearance.SUGGESTED)
    dialog_.set_default_response("move")
    dialog_.set_close_response("keep")

    def answered(_dialog, response):
        if response == "move":
            dialog.toast("Moving downloads…")
            downloads.move_downloads(lambda moved, error: dialog.toast(
                error or f"Moved {moved} download{'' if moved == 1 else 's'}"))

    dialog_.connect("response", answered)
    dialog_.present(dialog)
