"""Search what is on the phone (docs/local-videos.md#search): films,
series and episodes of the video folders that the server does not have,
and, without the server, the downloads too; by name or by their star.
The same item dicts as the server's search; pure, no GTK."""
from phosh_toolkit.http import HttpError

from ephyra.videos.matching import key

_RANK = {"Series": 1, "Episode": 2}       # films and other videos first


def _hit(item, wanted):
    return wanted in key(item.get("Name"))


def favorites(offline, downloads=False):
    """Items on the phone with a star, by name; `downloads` as in
    on_phone()."""
    found = _videos(offline) + (_downloads(offline) if downloads else [])
    return sorted((i for i in found if (i.get("UserData") or {}).get("IsFavorite")),
                  key=lambda i: str(i.get("SortName") or i.get("Name") or "").casefold())


def _videos(offline):
    videos = offline.videos
    found = list(videos.movies.values()) + list(videos.series_items.values())
    found += [e for episodes in videos.episodes_by_series.values() for e in episodes]
    return [i for i in found if not videos.matched(i["Id"])]


def _downloads(offline):
    catalog = offline.catalog
    found = catalog.movies()
    for series_id in offline.index.series_ids():
        try:
            found.append(catalog.item(series_id))
        except HttpError:
            pass        # only its episodes are known
        found += catalog.episodes(series_id)
    return found


def on_phone(offline, term, downloads=False, videos=True):
    """Items on the phone whose name contains `term` (letters and digits,
    case folded, as matching compares titles): films (and other videos)
    first, then series, then episodes, each by name. `downloads` adds
    the downloads, which the server's search finds itself when it can be
    reached; `videos=False` leaves out the video folders."""
    wanted = key(term)
    if not wanted:
        return []
    found = ((_videos(offline) if videos else [])
             + (_downloads(offline) if downloads else []))
    seen, hits = set(), []
    for item in found:
        if item["Id"] not in seen and _hit(item, wanted):
            seen.add(item["Id"])
            hits.append(item)
    hits.sort(key=lambda i: (_RANK.get(i.get("Type"), 0),
                             str(i.get("SortName") or i.get("Name") or "").casefold()))
    return hits
