"""Which films and episodes of the video folders the server has too
(docs/local-videos.md#matched-to-the-server): by the TMDb or IMDb id of
an `.nfo` file, else a film by title and year, a series by its name (and
year where both know it) and an episode by season and number. Pure; no
GTK, no requests."""
from ephyra.videos.scanner import series_id


def key(title):
    """A title as it is compared: letters and digits only, case folded,
    so `Harbour Tales`, `harbour.tales` and `Harbour Tales!` agree."""
    return "".join(c for c in str(title or "").casefold() if c.isalnum())


def _ids(providers):
    """{("tmdb", "603"), ("imdb", "tt0133093")} of a ProviderIds dict."""
    return {(name.casefold(), str(value).strip().casefold())
            for name, value in (providers or {}).items()
            if name.casefold() in ("tmdb", "imdb") and value}


def _local_ids(tmdb, imdb):
    return {(n, str(v).strip().casefold()) for n, v in (("tmdb", tmdb), ("imdb", imdb)) if v}


def _by_id(items):
    found = {}
    for item in items:
        for one in _ids(item.get("ProviderIds")):
            found.setdefault(one, item)
    return found


def _one(candidates):
    """The only candidate; none when the name is ambiguous."""
    return candidates[0] if len(candidates) == 1 else None


def _path_parts(item):
    """The server's path of an item as its parts, last first (a server on
    Windows writes backslashes)."""
    return str(item.get("Path") or "").replace("\\", "/").rstrip("/").split("/")[::-1]


def folder_name(item):
    """The name of the folder the server has a series in, or ""."""
    return _path_parts(item)[0]


def _by_path(items, path):
    """The item whose file Ephyra uploaded as `path` (below the
    library's folder), or None."""
    wanted = path.split("/")[::-1]
    return _one([i for i in items if _path_parts(i)[:len(wanted)] == wanted])


def movies(entries, server_movies, uploaded=None):
    """{entry id: server film} for the film entries. `uploaded` ({entry
    id: path below the library's folder}) finds a film the server names
    differently after its upload, or whose year the phone does not know."""
    uploaded = uploaded or {}
    by_id = _by_id(server_movies)
    by_title = {}
    for item in server_movies:
        if item.get("ProductionYear"):
            by_title.setdefault((key(item.get("Name")), item["ProductionYear"]), []).append(item)
    found = {}
    for entry in entries:
        if entry.get("kind") != "movie":
            continue
        item = next((by_id[i] for i in sorted(_local_ids(entry.get("tmdb"), entry.get("imdb")))
                     if i in by_id), None)
        if item is None and entry.get("year"):
            item = _one(by_title.get((key(entry["title"]), entry["year"]), []))
        if item is None and entry["id"] in uploaded:
            item = _by_path(server_movies, uploaded[entry["id"]])
        if item is not None:
            found[entry["id"]] = item
    return found


def series(entries, server_series, uploaded=None):
    """{series name of the entries: server series} for the episodes'
    series; `uploaded` as for movies()."""
    uploaded = uploaded or {}
    by_id = _by_id(server_series)
    by_name = {}
    for item in server_series:
        by_name.setdefault(key(item.get("Name")), []).append(item)
    found = {}
    for entry in entries:
        name = entry.get("series")
        if entry.get("kind") != "episode" or name in found:
            continue
        item = next((by_id[i] for i in sorted(_local_ids(entry.get("series_tmdb"),
                                                         entry.get("series_imdb")))
                     if i in by_id), None)
        if item is None:
            year = entry.get("series_year")
            candidates = [s for s in by_name.get(key(name), [])
                          if not (year and s.get("ProductionYear"))
                          or s["ProductionYear"] == year]
            item = _one(candidates)
        if item is None and entry["id"] in uploaded:
            item = _by_path(server_series, uploaded[entry["id"]].split("/")[0])
        if item is not None:
            found[name] = item
    return found


def episodes(entries, matched_series, server_episodes):
    """{entry id: server episode}. `server_episodes`: {server series id:
    [episodes]} of the series in `matched_series`."""
    found = {}
    for entry in entries:
        show = matched_series.get(entry.get("series"))
        if entry.get("kind") != "episode" or show is None:
            continue
        for item in server_episodes.get(show["Id"], []):
            if (item.get("ParentIndexNumber"), item.get("IndexNumber")) == (
                    entry.get("season"), entry.get("number")):
                found[entry["id"]] = item
                break
    return found


def whole_series(entries, matched_series, matched_episodes):
    """{local series id: server series} of the series all of whose
    episode entries are in `matched_episodes`. Until then the series is
    still listed as the phone's own, with its star."""
    found, missing = {}, set()
    for entry in entries:
        if entry.get("kind") != "episode":
            continue
        local = series_id(entry["series"])
        if entry["id"] in matched_episodes:
            found.setdefault(local, matched_series[entry["series"]])
        else:
            missing.add(local)
    return {local: show for local, show in found.items() if local not in missing}
