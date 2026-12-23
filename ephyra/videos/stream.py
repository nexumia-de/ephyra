"""Playing a file from a video folder: a LocalStream (the downloads'
`file://` stream) with the `.srt` files beside the video as subtitles.
No media proxy, no PlaybackInfo, nothing asked of the server."""
from ephyra.offline.local import LocalStream


def subtitle_streams(entry):
    """([stream dicts], {index: path}) for the subtitles of an entry."""
    streams, files = [], {}
    for number, sub in enumerate(entry.get("subtitles") or [], start=1):
        streams.append({"Type": "Subtitle", "Index": number, "Codec": "srt",
                        "Language": sub["language"] or None, "IsForced": sub["forced"],
                        "IsTextSubtitleStream": True, "DeliveryMethod": "External",
                        "DisplayTitle": _title(sub)})
        files[number] = sub["path"]
    return streams, files


def _title(sub):
    language = (sub["language"] or "Subtitles").upper()
    return f"{language} (Forced)" if sub["forced"] else language


def stream_for(videos, item):
    """A LocalStream if `item` is a video of a video folder and its file
    is there, else None."""
    path = videos.path(item["Id"])
    if path is None:
        return None
    entry = videos.entry(item["Id"])
    streams, files = subtitle_streams(entry)
    source = {"Id": item["Id"], "RunTimeTicks": item.get("RunTimeTicks"),
              "MediaStreams": streams, "SupportsDirectPlay": True,
              "DefaultSubtitleStreamIndex": -1}
    stream = LocalStream(item, source, path, files)
    stream.details = "from a video folder"
    return stream
