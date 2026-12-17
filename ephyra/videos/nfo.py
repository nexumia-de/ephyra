"""Kodi's `.nfo` files next to films, series and episodes: title, year,
plot, runtime and the TMDb and IMDb ids. Files are read as the user's
data and never trusted: size capped, any DOCTYPE refused by the parser, bad
XML ignored, any declared encoding decoded here first."""
import codecs
import logging
import re
import xml.etree.ElementTree as ET
from xml.parsers import expat

log = logging.getLogger("ephyra.videos")
MAX_BYTES = 1_000_000
_IMDB = re.compile(r"tt\d{5,}")
_DECLARED = re.compile(rb"""^\s*<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._:-]+)["']""")
_BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"),
         (codecs.BOM_UTF16_BE, "utf-16"))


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


class _Doctype(Exception):
    pass


def _decode(data):
    """`data` as text, or None. Expat knows only a few encodings (Shift_JIS,
    Big5 and UTF-16 without a BOM make it raise), so Python decodes first;
    the text is then parsed without regard to the declaration."""
    for bom, name in _BOMS:
        if data.startswith(bom):
            names = [name]
            break
    else:
        if data[:4] in (b"<\0?\0", b"\0<\0?"):
            names = ["utf-16-le" if data[:1] == b"<" else "utf-16-be"]
        else:
            found = _DECLARED.match(data[:300])
            names = [found.group(1).decode("ascii")] if found else ["utf-8"]
    try:
        return data.decode(codecs.lookup(names[0]).name)
    except (LookupError, UnicodeError, ValueError):
        return None


def _parse(data):
    """Parse `data`, refusing any DOCTYPE in the parser itself, so the
    encoding (UTF-16 has no `<!ENTITY` bytes) does not matter. The first
    pass only looks for a declaration and expands nothing."""
    probe = expat.ParserCreate()

    def refuse(*args):
        raise _Doctype

    probe.StartDoctypeDeclHandler = refuse
    try:
        probe.Parse(data, True)
    except expat.ExpatError:
        pass  # the real parse below reports it
    return ET.fromstring(data)


def read(path):
    """The fields of the `.nfo` at `path` as a dict (title, year, plot,
    runtime in minutes, tmdb, imdb; absent when the file has none), or
    {} when there is no usable file."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return {}
    if len(data) > MAX_BYTES:
        return {}
    data = _decode(data)
    if data is None:
        return {}
    try:
        root = _parse(data)
    except _Doctype:
        return {}
    except (ET.ParseError, ValueError):
        # A URL after the XML (Kodi's scraper link) is common: try the XML alone.
        end = data.rfind(">")
        try:
            root = _parse(data[:end + 1]) if end > 0 else None
        except (ET.ParseError, ValueError, _Doctype):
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
