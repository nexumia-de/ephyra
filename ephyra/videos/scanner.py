"""Finding films and episodes in the video folders: the file names, the
`.nfo` files, posters and subtitles beside the files. A plain walk with
the standard library; nothing is read from the video files themselves
and nothing is looked up online. Runs in a worker thread. No GTK."""
import hashlib
import logging
import os

from ephyra.videos import ID_PREFIX, names, nfo

log = logging.getLogger("ephyra.videos")
POSTERS = ("poster", "folder", "cover")
BACKDROPS = ("fanart", "backdrop", "background")
IMAGES = (".jpg", ".jpeg", ".png", ".webp")


def entry_id(*key):
    return ID_PREFIX + hashlib.sha256("|".join(map(str, key)).casefold().encode()).hexdigest()[:24]


def series_id(name):
    return entry_id("series", name)


def season_id(name, season):
    return entry_id("season", name, season)


def _image(directory, files, stems):
    """The first file called one of `stems` (any image extension)."""
    for stem in stems:
        for ext in IMAGES:
            for name in (stem + ext, stem.title() + ext):
                if name in files:
                    return os.path.join(directory, name)
    return ""


def _nfo(directory, files, name):
    """(fields, path) of an `.nfo` file; ({}, "") without a usable one."""
    path = os.path.join(directory, name)
    info = nfo.read(path) if name in files else {}
    return info, path if info else ""


def _subtitles(directory, files, stem):
    """`<stem>.<language>[.forced].srt` beside the video."""
    found = []
    for name in sorted(files):
        if not name.lower().endswith(".srt") or not name.startswith(stem):
            continue
        rest = name[len(stem):-4]
        if rest and not rest.startswith("."):
            continue
        tokens = [t for t in rest.lower().split(".") if t]
        forced = "forced" in tokens
        language = next((t for t in tokens if t.isalpha() and t not in ("forced", "sdh", "default")), "")
        found.append({"path": os.path.join(directory, name), "language": language,
                      "forced": forced})
    return found


def _series_dir(directory, root):
    """The folder of the series an episode in `directory` belongs to:
    above a `Season 01` folder, else the folder itself; None directly in
    the scan root."""
    if names.season_of_folder(os.path.basename(directory)) is not None:
        directory = os.path.dirname(directory)
    return directory if os.path.normpath(directory) != os.path.normpath(root) \
        and os.path.normpath(root) in os.path.normpath(directory) else None


def _episode(root, directory, files, name, stem, parsed):
    before, season, number, end, title = parsed
    series_folder = _series_dir(directory, root)
    folder_name, year = names.series_title(os.path.basename(series_folder)) if series_folder else ("", None)
    series = names.series_title(before)[0] if before else folder_name
    if before and names.series_title(before)[1]:
        year = names.series_title(before)[1]
    series = series or "Unknown Series"
    info, info_path = _nfo(directory, files, stem + ".nfo")
    show, show_path = {}, ""
    posters = backdrop = ""
    if series_folder:
        listing = set(os.listdir(series_folder))
        show, show_path = _nfo(series_folder, listing, "tvshow.nfo")
        posters = _image(series_folder, listing, POSTERS)
        backdrop = _image(series_folder, listing, BACKDROPS)
    series = show.get("title") or series
    return {
        "id": entry_id("episode", series, season, number), "kind": "episode",
        "title": info.get("title") or title, "plot": info.get("plot", ""),
        "runtime": info.get("runtime", 0), "year": info.get("year", 0),
        "series": series, "series_year": show.get("year") or year or 0,
        "series_plot": show.get("plot", ""), "series_tmdb": show.get("tmdb", ""),
        "series_imdb": show.get("imdb", ""), "series_poster": posters,
        "series_backdrop": backdrop, "season": season, "number": number,
        "number_end": end or 0, "tmdb": info.get("tmdb", ""), "imdb": info.get("imdb", ""),
        "nfo": info_path, "series_nfo": show_path, "poster": "", "backdrop": "",
        "thumb": _image(directory, files, [stem + "-thumb", stem]),
    }


def _movie(root, directory, files, stem, siblings):
    title, year = names.movie(stem)
    own_folder = os.path.normpath(directory) != os.path.normpath(root) and siblings == 1
    info, info_path = _nfo(directory, files, stem + ".nfo")
    if not info and own_folder:
        info, info_path = _nfo(directory, files, "movie.nfo")
    title = info.get("title") or title
    year = info.get("year") or year or 0
    poster = _image(directory, files, [stem + "-poster", stem])
    backdrop = _image(directory, files, [stem + "-fanart", stem + "-backdrop"])
    if own_folder:
        poster = poster or _image(directory, files, POSTERS)
        backdrop = backdrop or _image(directory, files, BACKDROPS)
    return {"id": entry_id("movie", title, year), "kind": "movie", "title": title,
            "year": year, "plot": info.get("plot", ""), "runtime": info.get("runtime", 0),
            "tmdb": info.get("tmdb", ""), "imdb": info.get("imdb", ""),
            "nfo": info_path, "poster": poster, "backdrop": backdrop}


def scan_folder(root, cancelled=lambda: False):
    """Every film and episode below `root`: a list of entry dicts (JSON
    friendly: what the library keeps), the first file for each id."""
    found = {}
    for directory, folders, files in os.walk(root, followlinks=False):
        if cancelled():
            break
        folders[:] = sorted(f for f in folders if not f.startswith(".")
                            and f.casefold() not in names.SKIPPED_FOLDERS)
        listing = set(files)
        videos = sorted(f for f in files if names.is_video(f)
                        and not os.path.splitext(f)[0].lower().endswith("-trailer"))
        for name in videos:
            stem = os.path.splitext(name)[0]
            path = os.path.join(directory, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            parsed = names.episode(stem)
            entry = (_episode(root, directory, listing, name, stem, parsed) if parsed
                     else _movie(root, directory, listing, stem, len(videos)))
            entry.update(path=path, folder=str(root), size=stat.st_size,
                         mtime=int(stat.st_mtime),
                         subtitles=_subtitles(directory, listing, stem))
            found.setdefault(entry["id"], entry)
    return list(found.values())


def scan(folders, cancelled=lambda: False):
    """The entries of every folder; a file in two folders counts once."""
    found = {}
    for root in folders:
        for entry in scan_folder(root, cancelled):
            found.setdefault(entry["id"], entry)
    return list(found.values())
