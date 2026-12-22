"""What an upload of a local video sends and under which names
(docs/uploads.md): the video, its subtitles and its `.nfo`, named as
downloads in a folder are (ephyra/offline/naming.py), below the folder
of the library the user chose. Pure; no GTK, no requests."""
import os
from collections import namedtuple

from phosh_toolkit import webdav
from phosh_toolkit.download_storage import safe_name

from ephyra.offline import naming

# One file to send: `role` is "video", "nfo", "series-nfo" or "sub<n>".
File = namedtuple("File", "role source target")
VIDEO, NFO, SERIES_NFO, SUBTITLE = "video", "nfo", "series-nfo", "sub"


def clean_folder(text):
    """The typed folder of a library below the upload folder, "" for the
    upload folder itself; raises UploadError for `..` and the like."""
    folder = (text or "").strip().strip("/")
    return webdav.check_target(folder) if folder else ""


def _item(entry):
    """The scanned entry as far as naming.location() reads an item."""
    if entry["kind"] == "movie":
        return {"Type": "Movie", "Name": entry["title"], "ProductionYear": entry.get("year")}
    return {"Type": "Episode", "Name": entry.get("title"), "SeriesName": entry["series"],
            "ParentIndexNumber": entry["season"], "IndexNumber": entry["number"],
            "IndexNumberEnd": entry.get("number_end")}


def files(entry, folder, series_folder=""):
    """The `File`s of a scanned entry, the video last, so that a scan of
    the server that sees the video sees its `.nfo` too. `folder`: the
    library's folder ("" for the upload folder itself); `series_folder`:
    the name of the folder the server has the series in already."""
    folders, stem = naming.location(_item(entry), entry.get("series_year"))
    # naming's first folder is Movies or Shows; here it is the library's.
    parts = list(folders[1:])
    if series_folder and entry["kind"] == "episode":
        parts[0] = series_folder
    top = [folder] if folder else []
    beside = "/".join(top + parts) + "/"
    found = []
    if entry.get("series_nfo"):
        found.append(File(SERIES_NFO, entry["series_nfo"],
                          "/".join([*top, parts[0], "tvshow.nfo"])))
    if entry.get("nfo"):
        found.append(File(NFO, entry["nfo"], beside + stem + ".nfo"))
    own, suffix = os.path.splitext(os.path.basename(entry["path"]))
    for n, subtitle in enumerate(entry.get("subtitles") or ()):
        # ".eng.forced" of "<video>.eng.forced.srt", "" of "<video>.srt"
        tail = os.path.basename(subtitle["path"])[len(own):-len(".srt")]
        found.append(File(f"{SUBTITLE}{n}", subtitle["path"],
                          beside + safe_name(stem + tail, "srt")))
    found.append(File(VIDEO, entry["path"], beside + safe_name(stem, suffix.lower())))
    return found


def below(target, folder):
    """`target` without the library's folder: how the server's path of
    the uploaded file ends (matching.uploaded)."""
    return target[len(folder) + 1:] if folder else target
