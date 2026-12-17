"""Kodi's `.nfo` files next to films, series and episodes: title, year,
plot, runtime and the TMDb and IMDb ids. Files are read as the user's
data and never trusted: size capped, entity declarations refused, bad
XML ignored."""
import logging
import re
import xml.etree.ElementTree as ET

log = logging.getLogger("ephyra.videos")
MAX_BYTES = 1_000_000
_IMDB = re.compile(r"tt\d{5,}")


def _text(root, *names):
    for name in names:
        found = root.find(name)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def _number(text):
    try:
        return int(float(text))
    except ValueError:
        return 0


def read(path):
    """The fields of the `.nfo` at `path` as a dict (title, year, plot,
    runtime in minutes, tmdb, imdb; absent when the file has none), or
    {} when there is no usable file."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return {}
    if len(data) > MAX_BYTES or b"<!ENTITY" in data:
        return {}
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        # A URL after the XML (Kodi's scraper link) is common: try the XML alone.
        end = data.rfind(b">")
        try:
            root = ET.fromstring(data[:end + 1]) if end > 0 else None
        except ET.ParseError:
            root = None
        if root is None:
            return {}
    found = {"title": _text(root, "title", "originaltitle"),
             "plot": _text(root, "plot", "outline"),
             "year": _number(_text(root, "year")) or _number(
                 _text(root, "premiered", "releasedate", "aired")[:4]),
             "runtime": _number(_text(root, "runtime")),
             "tmdb": _text(root, "tmdbid"), "imdb": _text(root, "imdbid", "imdb_id")}
    for unique in root.findall("uniqueid"):
        kind = (unique.get("type") or "").lower()
        value = (unique.text or "").strip()
        if kind in ("tmdb", "imdb") and value and not found[kind]:
            found[kind] = value
    plain = _text(root, "id")
    if plain and not found["imdb"] and _IMDB.fullmatch(plain):
        found["imdb"] = plain
    return {k: v for k, v in found.items() if v}
