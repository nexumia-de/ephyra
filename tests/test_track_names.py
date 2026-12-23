"""Track names in Playback Settings (ephyra/track_names.py). The
DisplayTitles are what Jellyfin 10.10's MediaStream.DisplayTitle makes of
the other fields, not answers recorded from a server."""
import pytest

from ephyra import track_names


def audio(title, **fields):
    return dict({"Index": 1, "Type": "Audio", "DisplayTitle": title}, **fields)


def subtitle(title, **fields):
    return dict({"Index": 1, "Type": "Subtitle", "Codec": "subrip",
                 "DisplayTitle": title}, **fields)


@pytest.mark.parametrize("stream, expected", [
    (audio("English - AAC - Stereo - Default", Language="eng", Codec="aac",
           Profile="LC", ChannelLayout="stereo", IsDefault=True), ("English", "Stereo")),
    (audio("German - Dolby Digital - 5.1", Language="deu", Codec="ac3",
           ChannelLayout="5.1"), ("German", "5.1")),
    (audio("English - DTS-HD MA - 5.1(side)", Language="eng", Codec="dts",
           Profile="DTS-HD MA", ChannelLayout="5.1(side)"), ("English", "5.1")),
    (audio("English - AAC - 2 ch", Language="eng", Codec="aac", Channels=2),
     ("English", "Stereo")),
    # A 639-2/B code Jellyfin has no name for.
    (audio("Ger - AAC", Language="ger", Codec="aac"), ("German", "")),
    # The track's own title in front.
    (audio("Commentary - English - AAC - Stereo", Title="Commentary", Language="eng",
           Codec="aac", ChannelLayout="stereo"), ("English", "Commentary · Stereo")),
    # It has the language, or the channels, already.
    (audio("English Commentary - AAC - Stereo", Title="English Commentary",
           Language="eng", Codec="aac", ChannelLayout="stereo"),
     ("English Commentary", "Stereo")),
    (audio("Surround 5.1 - English - Dolby Digital", Title="Surround 5.1", Language="eng",
           Codec="ac3", ChannelLayout="5.1"), ("English", "Surround 5.1")),
    # No language.
    (audio("AAC - Stereo - Default", Codec="aac", ChannelLayout="stereo"),
     ("Unknown Language", "Stereo")),
    # Jellyfin after 10.11 sends the name by itself.
    (audio("Deutsch - AAC", Language="deu", LocalizedLanguage="deutsch", Codec="aac"),
     ("Deutsch", "")),
    (audio(None, Codec="aac"), ("Unknown Language", "")),
])
def test_an_audio_track(stream, expected):
    assert track_names.audio([stream]) == [(1, *expected)]


@pytest.mark.parametrize("stream, expected", [
    (subtitle("English - SUBRIP", Language="eng"), ("English", "")),
    (subtitle("German - Forced - SUBRIP", Language="deu", IsForced=True),
     ("German (Forced)", "")),
    (subtitle("German - Erzwungen - SUBRIP", Language="deu", IsForced=True,
              LocalizedForced="Erzwungen", Title="Forced"), ("German (Forced)", "")),
    (subtitle("English - Hearing Impaired - SUBRIP", Language="eng", IsHearingImpaired=True),
     ("English", "Hearing impaired")),
    (subtitle("English - PGSSUB", Language="eng", Codec="PGSSUB", DeliveryMethod="Encode"),
     ("English", "Converted on the server")),
    (subtitle("Und - SUBRIP"), ("Unknown Language", "")),
    (subtitle("Unbestimmt - SUBRIP", LocalizedUndefined="Unbestimmt"),
     ("Unknown Language", "")),
    # A file from a video folder (videos/stream.py).
    (subtitle("DE (Forced)", Codec="srt", Language="de", IsForced=True), ("DE (Forced)", "")),
])
def test_a_subtitle(stream, expected):
    assert track_names.subtitles([stream]) == [(1, *expected)]


def test_tracks_that_look_the_same_are_told_apart():
    english = dict(Language="eng", ChannelLayout="5.1")
    found = track_names.audio([
        audio("English - TRUEHD - 5.1", Index=1, Codec="truehd", **english),
        audio("English - Dolby Digital - 5.1", Index=2, Codec="ac3", **english),
        audio("German - Dolby Digital - 5.1", Index=3, Codec="ac3", ChannelLayout="5.1")])
    assert found == [(1, "English", "5.1 · TRUEHD"), (2, "English", "5.1 · Dolby Digital"),
                     (3, "German", "5.1")]
    found = track_names.subtitles([
        subtitle("English - SUBRIP", Index=4), subtitle("English - SUBRIP", Index=5),
        subtitle("German - SUBRIP", Index=6)])
    assert found == [(4, "English", "Track 1"), (5, "English", "Track 2"),
                     (6, "German", "")]
