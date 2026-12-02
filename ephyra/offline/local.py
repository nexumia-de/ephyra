"""Playing a downloaded video: a Stream whose "URL" is the file on the
phone, with the tracks and subtitles that were downloaded
(docs/downloads.md#playing-downloads). No media proxy, no PlaybackInfo."""
import uuid

from gi.repository import Gio

from ephyra import playback
from ephyra.offline import plan, quality


def local_source(item, record, subtitle_indexes):
    """The media source of `item` as the player sees it: the file's
    tracks, and as subtitles only the ones that were downloaded as SRT.
    A converted copy holds the one audio track the server chose."""
    source = dict((item.get("MediaSources") or [{}])[0])
    streams = []
    audio_index = source.get("DefaultAudioStreamIndex")
    for stream in source.get("MediaStreams") or []:
        kind = stream.get("Type")
        if kind == "Subtitle":
            if stream.get("Index") in subtitle_indexes:
                stream = dict(stream, DeliveryMethod="External", DeliveryUrl=None)
                streams.append(stream)
        elif kind == "Audio" and record.quality in quality.PRESETS:
            first = [s for s in source.get("MediaStreams") or []
                     if s.get("Type") == "Audio"]
            keep = audio_index if audio_index is not None else (first[0].get("Index") if first else None)
            if stream.get("Index") == keep:
                streams.append(stream)
        else:
            streams.append(stream)
    source["MediaStreams"] = streams
    default = source.get("DefaultSubtitleStreamIndex")
    source["DefaultSubtitleStreamIndex"] = default if default in subtitle_indexes else -1
    source.setdefault("RunTimeTicks", item.get("RunTimeTicks"))
    source["SupportsDirectPlay"] = True
    return source


class LocalStream(playback.Stream):
    """A downloaded file; `subtitle_files` maps a subtitle's stream index
    to its SRT file."""
    local = True

    def __init__(self, item, source, path, subtitle_files):
        super().__init__(item["Id"], source, playback.DIRECT_PLAY, "",
                         uuid.uuid4().hex)
        self.uri = Gio.File.new_for_path(str(path)).get_uri()
        self.subtitle_files = subtitle_files
        self.details = "downloaded"

    @property
    def subtitle_file(self):
        """The SRT file of the chosen subtitle, or None."""
        return self.subtitle_files.get(self.subtitle_index)


def stream_for(downloads, item):
    """A LocalStream if `item` is downloaded, else None."""
    index = downloads.index
    path = index.playable(item["Id"])
    if path is None:
        return None
    record = index.get(item["Id"])
    snapshot = index.item(item["Id"]) or item
    files = {}
    for rel, kind in record.files.items():
        if kind == plan.SUBTITLE and rel in record.done:
            number = _subtitle_index(snapshot, rel)
            if number is not None:
                files[number] = index.path(rel)
    return LocalStream(snapshot, local_source(snapshot, record, set(files)), path, files)


def _subtitle_index(item, rel):
    """The stream index a subtitle file belongs to (its name is made
    from it by plan.subtitle_target)."""
    for stream in (item.get("MediaSources") or [{}])[0].get("MediaStreams") or []:
        if stream.get("Type") == "Subtitle" and "Index" in stream \
                and plan.subtitle_target(item["Id"], stream["Index"]) == rel:
            return stream["Index"]
    return None
