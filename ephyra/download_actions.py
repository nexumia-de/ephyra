"""What the buttons and rows of the download pages do: removing with an
Undo toast, retrying, cancelling (docs/downloads.md). Removing acts at
once; the files go when the toast has gone."""
from gi.repository import Adw, GLib

from ephyra.offline import manager


def remove(window, item_ids, title, add_toast=None):
    """Take downloads away; the toast offers Undo (`add_toast`: where to
    show it, the window's by default)."""
    downloads = window.offline.downloads
    removals = [r for r in (downloads.remove(i) for i in item_ids) if r is not None]
    if removals:
        _undo_toast(window, removals, title, add_toast)
    return removals


def remove_all(window, add_toast=None):
    removals = window.offline.downloads.remove_all()
    if removals:
        _undo_toast(window, removals, "All downloads removed", add_toast)
    return removals


def _undo_toast(window, removals, title, add_toast=None):
    downloads = window.offline.downloads
    toast = Adw.Toast(title=GLib.markup_escape_text(title), button_label="Undo",
                      timeout=8)
    undone = []

    def undo(*_):
        undone.append(True)
        for removal in removals:
            downloads.undo(removal)

    def dismissed(*_):
        if not undone:
            for removal in removals:
                downloads.commit(removal)

    toast.connect("button-clicked", undo)
    toast.connect("dismissed", dismissed)
    (add_toast or window.toasts.add_toast)(toast)


def follow(downloads, widget, update):
    """Call update() now, and whenever the downloads change while
    `widget` is on screen (again when it comes back). A handler kept
    until "destroy" would keep a closed page alive: the long-lived
    Downloads holds it, so GTK never destroys it."""
    handler = 0

    def mapped(*_):
        nonlocal handler
        if not handler:
            handler = downloads.connect("changed", lambda *_: update())
        update()

    def unmapped(*_):
        nonlocal handler
        if handler:
            downloads.disconnect(handler)
            handler = 0

    widget.connect("map", mapped)
    widget.connect("unmap", unmapped)
    update()


def retry(window, item_id):
    """Run a paused or failed download again, with its subtitles and
    images."""
    downloads = window.offline.downloads
    if downloads.name_taken(item_id):
        _ask_new_name(window, item_id)
        return
    for job_id in downloads.job_ids(item_id):
        downloads.downloader.resume(job_id)


def _ask_new_name(window, item_id):
    """A file with the download's name is in the folder; it is never
    replaced. Offer a free name (the old file stays)."""
    dialog = Adw.AlertDialog(
        heading="File Already There",
        body="The download folder already has a file with this name. "
             "Home Cinema did not replace it.")
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("rename", "Save Under a New Name")
    dialog.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("rename")
    dialog.set_close_response("cancel")

    def answered(_dialog, response):
        if response == "rename":
            window.offline.downloads.save_under_new_name(
                item_id, lambda error: error is not None
                and window.toast(f"Can\u2019t download: {error}"))
    dialog.connect("response", answered)
    dialog.present(window)


def status(window, item_id, jobs=None):
    """The line under a download: size, progress or what is wrong."""
    from ephyra import text
    downloads = window.offline.downloads
    state, fraction = downloads.state(item_id, jobs)
    record = downloads.index.get(item_id)
    percent = f"{int(fraction * 100)} %" if fraction else ""
    if state == manager.READY:
        return text.size(record.size) if record and record.size else "On this phone"
    if state == manager.UNAVAILABLE:
        return ("Not available · the download folder is not there"
                if downloads.index.folder_problem(record) else "Not available · file is missing")
    if state == manager.DOWNLOADING:
        return f"Downloading · {percent}".rstrip(" ·")
    if state == manager.PAUSED_STATE:
        return "Paused · tap to continue"
    if state == manager.FAILED_STATE:
        if downloads.name_taken(item_id):
            return "Failed: a file with this name is already there · tap to choose"
        problem = downloads.problem(item_id, jobs)
        return f"Failed{': ' + problem if problem else ''} · tap to try again"
    if not downloads.downloader.allowed:
        return "Waiting for a network that is allowed"
    return "Waiting"
