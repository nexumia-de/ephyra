"""What the upload buttons do (docs/uploads.md): the first time they ask
for the address and the library, then the videos go into the queue."""
from gi.repository import Adw

from ephyra import text
from ephyra.upload_library import LibraryDialog
from ephyra.videos import uploads


def upload(window, item):
    """Upload a film, an episode, or what the server lacks of a season or
    series."""
    uploads_ = window.offline.uploads
    ids = uploads_.ids(item["Id"])
    if not uploads_.configured:
        _ask_address(window)
        return
    kind = "movies" if item.get("Type") == "Movie" else "tvshows"

    def add():
        uploads_.add(ids, lambda error: error is not None and window.toast(
            f"Can’t upload: {uploads.describe(error)}"))

    if uploads_.library(kind) is None:
        LibraryDialog(window, kind, add, action="Upload").present(window)
    else:
        add()


def _ask_address(window):
    dialog = Adw.AlertDialog(
        heading="Set Up Uploads",
        body="Home Cinema copies videos into a folder on your server over WebDAV. "
             "Enter the folder’s address in the preferences first.")
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("open", "Open Preferences")
    dialog.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("open")
    dialog.set_close_response("cancel")

    def answered(_dialog, response):
        if response == "open":
            from ephyra.preferences import PreferencesDialog
            preferences = PreferencesDialog(window)
            preferences.show_uploads()
            preferences.present(window)
    dialog.connect("response", answered)
    dialog.present(window)


def status(window, entry_id, jobs=None):
    """The line under an upload: progress or what is wrong; `jobs`:
    Uploads.jobs()."""
    uploads_ = window.offline.uploads
    state, fraction = uploads_.state(entry_id, jobs)
    if state == uploads.UPLOADING:
        size = (uploads_.videos.entries.get(entry_id) or {}).get("size")
        parts = ["Uploading", f"{int(fraction * 100)} %" if fraction else "",
                 text.size(size) if size else ""]
        return " · ".join(p for p in parts if p)
    if state == uploads.STOPPED:
        problem = uploads_.problem(entry_id, jobs)
        return f"Failed{': ' + problem if problem else ''} · tap to try again"
    if not uploads_.login_known:
        return "Waiting for the keyring"
    if not uploads_.uploader.allowed:
        return "Waiting for a network that is allowed"
    return "Waiting"


def finished_text(names):
    """The toast when the queue is through."""
    if len(names) == 1:
        return f"Uploaded “{names[0]}”"
    return f"Uploaded {len(names)} videos"
