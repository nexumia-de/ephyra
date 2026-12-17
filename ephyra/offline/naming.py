"""Readable names for downloads in a folder the user chose, as Jellyfin
and Kodi name local media, so other players and a local Jellyfin
recognise them (docs/downloads.md#a-folder-of-your-own). Pure functions
over server data; no GTK, no file access except through `taken`.

    Movies/<Title> (<Year>)/<Title> (<Year>).<ext>
    Shows/<Series> (<Year>)/Season <NN>/<Series> S<NN>E<NN> <Episode>.<ext>
    <video name>.<language>[.forced].srt   beside the video
"""
import os
import re
from collections import namedtuple

from phosh_toolkit.download_storage import NAME_LIMIT, safe_name, unique_name

# Where a record's media file and its subtitles (stream index -> path)
# go, relative to the download folder.
Targets = namedtuple("Targets", "media subtitles")

MOVIES, SHOWS = "Movies", "Shows"
# Room for ".<language>.forced.srt" after a stem cut by safe_name().
_TAIL = 24
_TOKEN = re.compile(r"[A-Za-z0-9]{2,8}")


def _titled(name, year):
    return f"{name} ({year})" if year else name


def _number(value):
    return f"{int(value or 0):02d}"


def _episode_label(item):
    """`S01E02`, `S01E02-E03` for a double episode."""
    label = f"S{_number(item.get('ParentIndexNumber'))}E{_number(item.get('IndexNumber'))}"
    end = item.get("IndexNumberEnd")
    if end and end != item.get("IndexNumber"):
        label += f"-E{_number(end)}"
    return label


def series_year(parents):
    """The production year of the series among `parents` (the series
    and season items the manager fetched), or None."""
    for parent in parents or ():
        if parent.get("Type") == "Series" and parent.get("ProductionYear"):
            return parent["ProductionYear"]
    return None


def location(item, year=None):
    """(folder parts, file stem) of a movie or an episode; `year` is the
    series' production year for an episode."""
    if item.get("Type") == "Episode":
        series = item.get("SeriesName") or "Unknown Series"
        season = int(item.get("ParentIndexNumber") or 0)
        stem = f"{series} {_episode_label(item)}"
        if item.get("Name"):
            stem += f" {item['Name']}"
        folders = (SHOWS, _titled(series, year), f"Season {_number(season)}")
    else:
        stem = _titled(item.get("Name") or "Unknown", item.get("ProductionYear"))
        folders = (MOVIES, stem)
    return tuple(safe_name(part) for part in folders), safe_name(stem, limit=NAME_LIMIT - _TAIL)


def _subtitle_name(stem, stream, with_index=False):
    language = str(stream.get("Language") or "").lower()
    parts = [language if _TOKEN.fullmatch(language) else "und"]
    if stream.get("IsForced"):
        parts.append("forced")
    if with_index:
        parts.append(str(stream.get("Index", 0)))
    return ".".join([stem, *parts, "srt"])


def targets(item, container, parents, subtitles, taken):
    """The `Targets` of `item`: `container` is the media file's
    extension, `subtitles` the text subtitle streams to download and
    `taken(rel)` says whether a path is used already (by another
    download or a file that is there); a name that is taken gets
    " (2)", the subtitles follow the video's final name."""
    folders, stem = location(item, series_year(parents))
    directory = "/".join(folders)
    suffix = container if re.fullmatch(r"[A-Za-z0-9]{1,8}", container or "") else "mkv"
    media = unique_name(f"{stem}.{suffix.lower()}",
                        lambda name: taken(f"{directory}/{name}"))
    stem = os.path.splitext(media)[0]
    names = {}
    for stream in subtitles:
        name = _subtitle_name(stem, stream)
        if taken(f"{directory}/{name}") or f"{directory}/{name}" in names.values():
            name = _subtitle_name(stem, stream, with_index=True)
        names[stream["Index"]] = f"{directory}/" + unique_name(
            name, lambda n: taken(f"{directory}/{n}") or f"{directory}/{n}" in names.values())
    return Targets(f"{directory}/{media}", names)
