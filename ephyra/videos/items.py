"""Scanned entries as the server's item dicts, so the home row, the
detail pages and the player run on them like on `Jellyfin` answers
(`LocalOnly` marks them). Pure; no GTK."""
from ephyra.videos import scanner

TICKS = 10_000_000
LOCAL_TAG = "local"


def _data(state, ticks):
    data = {"Played": False, "PlaybackPositionTicks": 0, "IsFavorite": False,
            **(state or {})}
    if ticks and data["PlaybackPositionTicks"]:
        data["PlayedPercentage"] = min(100.0, data["PlaybackPositionTicks"] * 100 / ticks)
    return data


def _ticks(entry, state):
    return (entry.get("runtime") or 0) * 60 * TICKS or (state or {}).get("RunTimeTicks", 0)


def sort_name(text):
    return text.casefold()


def movie(entry, state):
    ticks = _ticks(entry, state)
    return {"Id": entry["id"], "Type": "Movie", "MediaType": "Video", "LocalOnly": True,
            "Name": entry["title"], "SortName": sort_name(entry["title"]),
            "ProductionYear": entry["year"] or None, "Overview": entry["plot"],
            "RunTimeTicks": ticks or None, "UserData": _data(state, ticks),
            "ImageTags": {"Primary": LOCAL_TAG} if entry["poster"] else {},
            "BackdropImageTags": [LOCAL_TAG] if entry["backdrop"] else [],
            "ProviderIds": _providers(entry)}


def episode(entry, state):
    ticks = _ticks(entry, state)
    series, season = scanner.series_id(entry["series"]), scanner.season_id(entry["series"], entry["season"])
    thumb = entry.get("thumb")
    return {"Id": entry["id"], "Type": "Episode", "MediaType": "Video", "LocalOnly": True,
            "Name": entry["title"] or f"Episode {entry['number']}",
            "SortName": sort_name(entry["title"]), "Overview": entry["plot"],
            "SeriesId": series, "SeriesName": entry["series"], "SeasonId": season,
            "ParentId": season, "ParentIndexNumber": entry["season"],
            "IndexNumber": entry["number"],
            "IndexNumberEnd": entry.get("number_end") or None,
            "RunTimeTicks": ticks or None, "UserData": _data(state, ticks),
            "ImageTags": {"Primary": LOCAL_TAG} if thumb else {},
            "SeriesPrimaryImageTag": LOCAL_TAG if entry.get("series_poster") else None,
            "ParentBackdropItemId": series if entry.get("series_backdrop") else None,
            "ParentBackdropImageTags": [LOCAL_TAG] if entry.get("series_backdrop") else [],
            "ProviderIds": _providers(entry)}


def series(first, episodes, state=None):
    """The series item from its first entry and all its episode items;
    of its own `state` only the star counts, the rest is its episodes'."""
    played = sum(1 for e in episodes if e["UserData"].get("Played"))
    return {"Id": scanner.series_id(first["series"]), "Type": "Series", "LocalOnly": True,
            "Name": first["series"], "SortName": sort_name(first["series"]),
            "ProductionYear": first.get("series_year") or None,
            "Overview": first.get("series_plot", ""), "IsFolder": True,
            "ChildCount": len({e["ParentIndexNumber"] for e in episodes}),
            "ImageTags": {"Primary": LOCAL_TAG} if first.get("series_poster") else {},
            "BackdropImageTags": [LOCAL_TAG] if first.get("series_backdrop") else [],
            "ProviderIds": {k: v for k, v in (("Tmdb", first.get("series_tmdb")),
                                              ("Imdb", first.get("series_imdb"))) if v},
            "UserData": {"Played": played == len(episodes),
                         "IsFavorite": bool((state or {}).get("IsFavorite")),
                         "UnplayedItemCount": len(episodes) - played}}


def season(name, number, episodes):
    return {"Id": scanner.season_id(name, number), "Type": "Season", "LocalOnly": True,
            "Name": "Specials" if number == 0 else f"Season {number}",
            "IndexNumber": number, "SeriesId": scanner.series_id(name), "SeriesName": name,
            "ChildCount": len(episodes), "IsFolder": True,
            "UserData": {"Played": all(e["UserData"].get("Played") for e in episodes),
                         "UnplayedItemCount": sum(1 for e in episodes
                                                  if not e["UserData"].get("Played"))}}


def _providers(entry):
    return {k: v for k, v in (("Tmdb", entry.get("tmdb")), ("Imdb", entry.get("imdb"))) if v}
