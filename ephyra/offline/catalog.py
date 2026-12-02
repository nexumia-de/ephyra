"""The server's answers for the pages, made from what is on the phone:
the same dicts as `Jellyfin.item()`, `seasons()`, `episodes()` and
`next_up()`, so home and detail pages run on either
(docs/downloads.md#offline-pages). No GTK."""
from phosh_toolkit.http import NETWORK, HttpError

from ephyra.offline.smart import order


class Catalog:
    def __init__(self, index):
        self.index = index

    def downloaded(self, item_id):
        return self.index.playable(item_id) is not None

    def _items(self, records):
        return [item for item in (self.index.item(r.id) for r in records
                                  if self.downloaded(r.id)) if item]

    def item(self, item_id):
        item = self.index.item(item_id)
        if item is not None:
            return item
        parent = self.index.parents.get(item_id)
        if parent is None:
            raise HttpError(NETWORK, "This is not available offline")
        parent = dict(parent)
        if parent.get("Type") == "Series":
            parent["ChildCount"] = len(self.seasons(item_id))
        return parent

    def seasons(self, series_id):
        """Seasons that have a downloaded episode, counting those."""
        found, counts = {}, {}
        for episode in self.episodes(series_id):
            season = episode.get("SeasonId") or episode.get("ParentId")
            number = episode.get("ParentIndexNumber")
            counts[season] = counts.get(season, 0) + 1
            if season not in found:
                found[season] = dict(self.index.parents.get(season) or {
                    "Id": season, "Type": "Season", "SeriesId": series_id,
                    "Name": f"Season {number}" if number is not None else "Season",
                    "IndexNumber": number})
        for season, base in found.items():
            base["ChildCount"] = counts[season]
        return sorted(found.values(), key=lambda s: s.get("IndexNumber") or 0)

    def episodes(self, series_id, season_id=None):
        return [e for e in self._items(self.index.episodes(series_id))
                if season_id is None
                or (e.get("SeasonId") or e.get("ParentId")) == season_id]

    def next_up(self, limit=12, series_id=None):
        """The first unwatched downloaded episode of each series (of one
        series), after the last watched one."""
        found = []
        for sid in ([series_id] if series_id else self.index.series_ids()):
            episodes = self.episodes(sid)
            last = max((i for i, e in enumerate(episodes)
                        if (e.get("UserData") or {}).get("Played")), default=-1)
            following = [e for e in episodes[last + 1:]
                         if not (e.get("UserData") or {}).get("Played")]
            if following:
                found.append(following[0])
        return found[:limit]

    def following(self, episode):
        """The downloaded episode after `episode` in its series, or None:
        offline the next episode only counts when it is on the phone."""
        series = episode.get("SeriesId")
        if not series:
            return None
        episodes = self.episodes(series)
        ids = [e["Id"] for e in episodes]
        if episode["Id"] not in ids:
            return None
        later = [e for e in episodes if order(e) > order(episode)]
        return later[0] if later else None

    def movies(self):
        return [m for m in self._items(self.index.movies())]

    def row(self, limit=24):
        """"Downloaded" on Home: the movies and the next unwatched
        downloaded episode of each series, started ones first."""
        items = self.movies() + self.next_up(limit)

        def started(item):
            return not (item.get("UserData") or {}).get("PlaybackPositionTicks")
        return sorted(items, key=started)[:limit]
