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


def retry(window, item_id):
    """Run a paused or failed download again."""
    downloads = window.offline.downloads
    job = downloads.media_jobs().get(item_id)
    if job is not None:
        downloads.downloader.resume(job.id)


def status(window, item_id, jobs=None):
    """The line under a download: size, progress or what is wrong."""
    from ephyra import text
    downloads = window.offline.downloads
    state, fraction = downloads.state(item_id, jobs)
    record = downloads.index.get(item_id)
    percent = f"{int(fraction * 100)} %" if fraction else ""
    if state == manager.READY:
        return text.size(record.size) if record and record.size else "On this phone"
    if state == manager.DOWNLOADING:
        return f"Downloading · {percent}".rstrip(" ·")
    if state == manager.PAUSED_STATE:
        return "Paused · tap to continue"
    if state == manager.FAILED_STATE:
        problem = downloads.problem(item_id, jobs)
        return f"Failed{': ' + problem if problem else ''} · tap to try again"
    if not downloads.downloader.allowed:
        return "Waiting for a network that is allowed"
    return "Waiting"
