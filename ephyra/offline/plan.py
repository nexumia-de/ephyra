"""What to fetch for an item and where to put it. A download's files are
engine jobs whose id says what to request, so the queue saved by the
engine is enough to go on after a restart; the request is made from the
id alone (docs/downloads.md). No GTK."""
import hashlib
from urllib.parse import quote, urlencode

from phosh_toolkit import download_storage

from ephyra.offline import quality

MEDIA, IMAGE, SUBTITLE = "media", "image", "subtitle"
IMAGE_WIDTHS = {"Primary": 480, "Thumb": 480, "Backdrop": 960}
SEP = "|"


def job_id(kind, item_id, *detail):
    return SEP.join((kind, item_id, *map(str, detail)))


def parse(job):
    """(kind, item id, detail list) of a job id."""
    kind, item_id, *detail = job.split(SEP)
    return kind, item_id, detail


def item_dir(item_id):
    return "items/" + download_storage.file_name(item_id)


def media_target(item_id, container):
    suffix = "mp4" if container == "mp4" else (container or "mkv")
    return f"{item_dir(item_id)}/{download_storage.file_name('media', suffix)}"


def subtitle_target(item_id, index):
    return f"{item_dir(item_id)}/{download_storage.file_name(f'sub-{index}', 'srt')}"


def image_target(item_id, kind, tag):
    return "images/" + download_storage.file_name(f"{item_id}-{kind}-{tag}", "jpg")


def play_session(job):
    """The play session id of a converted download, so its encoder can
    be stopped on the server when the download is cancelled."""
    return "dl-" + hashlib.sha256(job.encode()).hexdigest()[:24]


def path(job, device_id=""):
    """The server path (with query) the job requests."""
    kind, item_id, detail = parse(job)
    item = quote(item_id)
    if kind == IMAGE:
        image, tag = detail[0], (detail[1] if len(detail) > 1 else "")
        query = {"maxWidth": IMAGE_WIDTHS.get(image, 480), "quality": 90}
        if tag:
            query["tag"] = tag
        return f"/Items/{item}/Images/{quote(image)}?{urlencode(query)}"
    if kind == SUBTITLE:
        source, index = detail
        return (f"/Videos/{item}/{quote(source)}/Subtitles/{int(index)}/0/"
                "Stream.srt")
    preset = detail[0] if detail else quality.ORIGINAL
    if preset not in quality.PRESETS:
        return f"/Items/{item}/Download"
    _name, height, bitrate = quality.PRESETS[preset]
    query = {"mediaSourceId": detail[1] if len(detail) > 1 else item_id,
             "deviceId": device_id, "playSessionId": play_session(job),
             "videoCodec": "h264", "audioCodec": "aac",
             "videoBitRate": bitrate, "audioBitRate": quality.AUDIO_BITRATE,
             "maxHeight": height, "maxAudioChannels": 2,
             "subtitleMethod": "Drop"}
    return f"/Videos/{item}/stream.mp4?{urlencode(query)}"


def is_converted(job):
    kind, _item, detail = parse(job)
    return kind == MEDIA and bool(detail) and detail[0] in quality.PRESETS


def files(item, preset, segments=None):
    """The jobs for `item` (a full BaseItemDto with MediaSources) at
    quality `preset`: [(job id, target, size, estimate, resumable, kind)].
    Text subtitles as SRT, the item's images, and for an episode its
    series' images."""
    item_id = item["Id"]
    source = (item.get("MediaSources") or [{}])[0]
    source_id = source.get("Id") or item_id
    converted = preset in quality.PRESETS
    container = "mp4" if converted else source.get("Container", "mkv").split(",")[0]
    media = job_id(MEDIA, item_id, preset, source_id)
    out = [(media, media_target(item_id, container),
            None if converted else source.get("Size"),
            quality.estimate(preset, item.get("RunTimeTicks")),
            not converted, MEDIA)]
    for stream in source.get("MediaStreams") or []:
        if (stream.get("Type") == "Subtitle" and stream.get("IsTextSubtitleStream")
                and not stream.get("IsExternalUrl") and "Index" in stream):
            out.append((job_id(SUBTITLE, item_id, source_id, stream["Index"]),
                        subtitle_target(item_id, stream["Index"]),
                        None, None, True, SUBTITLE))
    return out + images(item)


def images(item):
    """Image jobs for what the cards and detail pages of `item` show
    (ephyra/images.py picks the same ones): its poster, thumb and
    backdrop, and for an episode its series' poster and backdrop."""
    out = []

    def add(owner, kind, tag):
        if owner and tag:
            out.append((job_id(IMAGE, owner, kind, tag),
                        image_target(owner, kind, tag), None, None, True, IMAGE))

    tags = item.get("ImageTags") or {}
    add(item["Id"], "Primary", tags.get("Primary"))
    add(item["Id"], "Thumb", tags.get("Thumb"))
    add(item["Id"], "Backdrop", (item.get("BackdropImageTags") or [None])[0])
    if item.get("SeriesId"):
        add(item["SeriesId"], "Primary", item.get("SeriesPrimaryImageTag"))
    add(item.get("ParentBackdropItemId"), "Backdrop",
        (item.get("ParentBackdropImageTags") or [None])[0])
    return out
