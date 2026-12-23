"""Names for audio and subtitle tracks: the language as the title and what
tells the track apart below it, instead of Jellyfin's DisplayTitle
"English - AAC - Stereo - Default" (docs/player-controls.md#track-names).
No GTK."""

UNKNOWN = "Unknown Language"
CONVERTED = "Converted on the server"

# Jellyfin's AudioCodec.GetFriendlyName; others are the codec in capitals.
CODECS = {"ac3": "Dolby Digital", "eac3": "Dolby Digital+", "dca": "DTS"}
CHANNELS = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}

# The ISO 639-2/B codes that differ from the /T ones. Jellyfin 10.10 finds
# no name for them and shows the code itself.
BIBLIOGRAPHIC = {
    "alb": "Albanian", "arm": "Armenian", "baq": "Basque", "bur": "Burmese",
    "chi": "Chinese", "cze": "Czech", "dut": "Dutch", "fre": "French",
    "geo": "Georgian", "ger": "German", "gre": "Greek", "ice": "Icelandic",
    "mac": "Macedonian", "mao": "Maori", "may": "Malay", "per": "Persian",
    "rum": "Romanian", "slo": "Slovak", "tib": "Tibetan", "wel": "Welsh"}


def _codec(stream):
    """As Jellyfin writes it: the profile ("DTS-HD MA") or the codec."""
    codec, profile = stream.get("Codec") or "", stream.get("Profile") or ""
    if stream.get("Type") == "Audio" and profile and profile.lower() != "lc":
        return profile
    return CODECS.get(codec.lower(), codec.upper())


def _language(stream):
    """The language's name, "" when unknown. The server has it in
    LocalizedLanguage (Jellyfin after 10.11) or only inside DisplayTitle:
    the track's own title, then the language, codec, channels and flags,
    without those the title has already."""
    name = stream.get("LocalizedLanguage") or ""
    if not name:
        shown, own = stream.get("DisplayTitle") or "", stream.get("Title") or ""
        if own and shown.startswith(own):
            shown = shown[len(own):].removeprefix(" - ")
        name = shown.split(" - ")[0]
        others = [_codec(stream), stream.get("Codec"), stream.get("ChannelLayout"),
                  f"{stream.get('Channels')} ch", "Und", "Default", "Forced",
                  "External", "Hearing Impaired", "Original"]
        others += [stream.get(f"Localized{key}") for key in (
            "Undefined", "Default", "Forced", "External", "HearingImpaired",
            "Original")]
        if name.casefold() in {o.casefold() for o in others if o}:
            return ""
    return BIBLIOGRAPHIC.get(name.casefold(), name[:1].upper() + name[1:])


def _channels(stream):
    """"Stereo", "5.1"; the layout may be "5.1(side)"."""
    layout = (stream.get("ChannelLayout") or "").split("(")[0]
    count = stream.get("Channels")
    if layout:
        return layout[:1].upper() + layout[1:]
    return CHANNELS.get(count, f"{count} channels") if count else ""


def _row(stream, parts):
    """[title, detail]. The track's own title ("Commentary") is part of the
    detail, or the title when the language is not known; left out when it
    says nothing new."""
    own, language = stream.get("Title") or "", _language(stream)
    title = language or own or UNKNOWN
    if stream.get("IsForced") and "forced" not in title.casefold():
        title += " (Forced)"
    said = (title.casefold(), _codec(stream).casefold(),
            (stream.get("Codec") or "").casefold())
    if own and own.casefold() not in said and own.casefold() not in title.casefold():
        parts = [own] + [p for p in parts if p.casefold() not in own.casefold()]
    return [title, " · ".join(p for p in parts if p)]


def _tell_apart(rows, hints):
    """Append its hint to every row that looks like another one."""
    seen = [tuple(row) for row in rows]
    for row, hint in zip(rows, hints):
        if seen.count(tuple(row)) > 1 and hint:
            row[1] = f"{row[1]} · {hint}" if row[1] else hint


def _named(streams, parts, codecs):
    rows = [_row(s, p) for s, p in zip(streams, parts)]
    if codecs:
        _tell_apart(rows, [_codec(s) for s in streams])
    _tell_apart(rows, [f"Track {n}" for n in range(1, len(rows) + 1)])
    return [(s["Index"], *row) for s, row in zip(streams, rows)]


def audio(streams):
    """[(Jellyfin index, title, detail)]: ("English", "Stereo"); the codec
    only where two tracks would look the same."""
    return _named(streams, [[_channels(s)] for s in streams], codecs=True)


def subtitles(streams):
    """The same for subtitles: ("German (Forced)", ""). Burning in means
    the server converts the whole video, so those say so."""
    return _named(streams, [
        ["Hearing impaired" if s.get("IsHearingImpaired") else "",
         CONVERTED if s.get("DeliveryMethod") == "Encode" else ""]
        for s in streams], codecs=False)
