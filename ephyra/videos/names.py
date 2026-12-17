"""What a video file's name says: title and year of a film, series,
season and episode of an episode, as Jellyfin and Kodi name them
(`Title (Year)`, `S01E02`, `1x02`), also scene style names
(`Title.2019.1080p.WEB-DL.mkv`). Pure functions, no file access."""
import re

EXTENSIONS = (".mkv", ".mp4", ".m4v", ".webm", ".mov", ".avi", ".ts")
# Folders that hold extras, not the film or series itself.
SKIPPED_FOLDERS = {"extras", "trailers", "featurettes", "behind the scenes",
                   "sample", "samples", "subs", "subtitles", "scenes", "shorts"}

# A last episode needs an E or a dash (`S01E01E02`, `S01E01-02`), so a
# quality tag after the number (`S03E05.720p`) is not one.
_EPISODE = re.compile(r"(?<![A-Za-z0-9])[Ss](\d{1,3})[ ._-]*[Ee](\d{1,3})"
                      r"(?:(?:[ ._]*-[ ._]*[Ee]?|[ ._-]*[Ee])(\d{1,3})(?![A-Za-z0-9]))?")
_ALT = re.compile(r"(?<![A-Za-z0-9])(\d{1,2})x(\d{2,3})(?!\d)")
_YEAR_BRACKET = re.compile(r"^(.+?)[ ._]*[(\[]((?:19|20)\d{2})[)\]]")
_YEAR_DOTTED = re.compile(r"^(.+?)[ ._]((?:19|20)\d{2})(?=[ ._-]|$)")
_TAGS = re.compile(r"(?i)[ ._\[(-]*(\d{3,4}[pi]|web[ .-]?(?:dl|rip)|blu-?ray|brrip|"
                   r"dvdrip|hdtv|x26[45]|h26[45]|hevc|remux|uhd|hdr)\b")
SEASON_FOLDER = re.compile(r"(?i)^(?:season|staffel|saison|series|s)[ ._-]*(\d{1,3})$")
_SPECIALS = re.compile(r"(?i)^specials?$")


def tidy(text):
    """A title from file name parts: dots and underscores become spaces."""
    text = re.sub(r"\[[^\]]*\]", " ", text)
    if " " not in text.strip():
        text = text.replace(".", " ")
    text = text.replace("_", " ")
    return re.sub(r"\s+", " ", text).strip(" -.")


def is_video(name):
    return name.lower().endswith(EXTENSIONS) and not name.startswith(".")


def season_of_folder(name):
    """The season number a folder name means (`Season 02`, `S2`,
    `Specials` is 0), or None."""
    if _SPECIALS.match(name):
        return 0
    match = SEASON_FOLDER.match(name)
    return int(match.group(1)) if match else None


def movie(stem):
    """(title, year or None) of a film file name without extension."""
    for pattern in (_YEAR_BRACKET, _YEAR_DOTTED):
        match = pattern.match(stem)
        if match and tidy(match.group(1)):
            return tidy(match.group(1)), int(match.group(2))
    cut = _TAGS.search(stem)
    return tidy(stem[:cut.start()] if cut else stem) or tidy(stem), None


def episode(stem):
    """(series part, season, number, last number or None, title) of an
    episode file name, or None when the name has no episode number. The
    series part is "" when the name starts with the number."""
    match = _EPISODE.search(stem) or _ALT.search(stem)
    if match is None:
        return None
    before, after = stem[:match.start()], stem[match.end():]
    end = match.group(3) if match.re is _EPISODE else None
    cut = _TAGS.search(after)
    title = tidy(after[:cut.start()] if cut else after)
    return (before.strip(" -._"), int(match.group(1)), int(match.group(2)),
            int(end) if end and int(end) > int(match.group(2)) else None, title)


def series_title(text):
    """(name, year or None) of `Series (2019)` or `Series`."""
    match = _YEAR_BRACKET.match(text) or _YEAR_DOTTED.match(text)
    if match and tidy(match.group(1)):
        return tidy(match.group(1)), int(match.group(2))
    return tidy(text), None
