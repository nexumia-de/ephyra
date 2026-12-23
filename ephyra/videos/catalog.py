"""The server's answers for pages, made from the video folders: the same
dicts as `Jellyfin.item()`, `seasons()`, `episodes()` and `next_up()`
(like ephyra/offline/catalog.py for downloads). No GTK."""
from phosh_toolkit.http import NETWORK, HttpError

# Sections of Home with videos of the folders (ephyra/home.py).
CONTINUE_WATCHING = "Continue Watching"
NEXT_UP = "Next Up"
ON_THIS_DEVICE = "On This Device"


def _order(item):
    return (item.get("ParentIndexNumber") or 0, item.get("IndexNumber") or 0)


def _played(item):
    return bool((item.get("UserData") or {}).get("Played"))


def _not_started(item):
    return not (item.get("UserData") or {}).get("PlaybackPositionTicks")


class VideoCatalog:
    def __init__(self, videos):
        self.videos = videos

    def item(self, item_id):
        found = self.videos.by_id.get(item_id)
        if found is None:
            raise HttpError(NETWORK, "This video is not in a video folder now")
        return dict(found)

    def seasons(self, series_id):
        found = [s for s in self.videos.season_items.values() if s["SeriesId"] == series_id]
        return sorted(found, key=lambda s: s["IndexNumber"])

    def episodes(self, series_id, season_id=None):
        return self.videos.episodes(series_id, season_id)

    def next_up(self, limit=12, series_id=None):
        """The first unwatched episode after the last watched one of each
        series (of one series)."""
        found = []
        for sid in ([series_id] if series_id else sorted(self.videos.episodes_by_series)):
            episodes = self.episodes(sid)
            last = max((i for i, e in enumerate(episodes) if _played(e)), default=-1)
            following = [e for e in episodes[last + 1:] if not _played(e)]
            if following:
                found.append(following[0])
        return found[:limit]

    def following(self, episode):
        """The episode after `episode` in its series, or None."""
        later = [e for e in self.episodes(episode.get("SeriesId"))
                 if _order(e) > _order(episode)]
        return later[0] if later else None

    def movies(self):
        return sorted(self.videos.movies.values(), key=lambda m: m["SortName"])

    def series(self):
        return sorted(self.videos.series_items.values(), key=lambda s: s["SortName"])

    def row(self, limit=24):
        """"On This Device" on Home: films and series, started ones
        first; not those the server has (they are on the server's rows).
        All of them with `limit` None (its Show All page)."""
        started = [m for m in self.movies() if not _not_started(m)]
        started += [e for e in self.next_up(limit) if not _not_started(e)]
        rest = [m for m in self.movies() if _not_started(m)] + self.series()
        return [i for i in started + rest if not self.videos.matched(i["Id"])][:limit]

    def resume(self):
        """Started films and episodes only on the phone, last watched
        first: for Continue Watching on Home."""
        found = [i for i in list(self.videos.movies.values()) + [
            e for episodes in self.videos.episodes_by_series.values() for e in episodes]
            if not _not_started(i) and not _played(i) and not self.videos.matched(i["Id"])]
        return sorted(found, key=lambda i: i["UserData"].get("LastPlayedDate") or "",
                      reverse=True)

    def waiting(self):
        """The next episodes of series only on the phone that were
        started: for Next Up on Home."""
        return [e for e in self.next_up(None) if not self.videos.matched(e["Id"])
                and any(_played(o) for o in self.episodes(e["SeriesId"]))]

    def with_home(self, sections):
        """The server's Home sections [(title, items, shape, view id)]
        with the videos only on the phone added to Continue Watching (by
        when they were watched) and Next Up."""
        added = {CONTINUE_WATCHING: self.resume(), NEXT_UP: self.waiting()}
        out = []
        for title, found, *rest in sections:
            mine = added.get(title)
            if mine:
                found = list(found) + mine
                if title == CONTINUE_WATCHING:
                    found.sort(key=lambda i: (i.get("UserData") or {}).get(
                        "LastPlayedDate") or "", reverse=True)
            out.append((title, found, *rest))
        return out
