"""Downloads for the demo library, made without a server: what the store
screenshots and the offline UI tests show (EPHYRA_DEMO_DOWNLOADS=1, or
EPHYRA_DEMO_OFFLINE=1 for the server that cannot be reached). The media
files are placeholders; nothing is played from them. No GTK."""
import shutil
import time
from pathlib import Path

from ephyra.offline import plan
from ephyra.offline.index import Index, Record

MOVIES = ("97ad993bf16905897954eb9e2fcd41cb",)     # The Lighthouse Keeper
SERIES = "3005f49a4acf9e2325113a48321293a9"        # Harbour Tales


def seed(root, directory, library):
    """Fill `root` (a downloads directory) from the recorded library in
    `directory`; returns the Index."""
    index = Index(root)
    items = {i["Id"]: i for i in library["items"]}
    wanted = list(MOVIES)
    episodes = [i for i in library["items"] if i["Type"] == "Episode"
                and i.get("SeriesId") == SERIES]
    episodes.sort(key=lambda i: (i["ParentIndexNumber"], i["IndexNumber"]))
    wanted += [e["Id"] for e in episodes if not e["UserData"]["Played"]][:3]
    for position, item_id in enumerate(wanted):
        item = dict(items[item_id])
        record = Record(
            id=item_id, type=item["Type"], series_id=item.get("SeriesId", ""),
            season=item.get("ParentIndexNumber") or 0,
            number=item.get("IndexNumber") or 0, smart=item["Type"] == "Episode",
            added=time.time() + position, user_data=dict(item.get("UserData") or {}),
            next_id="", size=4000)
        media = plan.media_target(item_id, "mkv")
        index.path(media).parent.mkdir(parents=True, exist_ok=True)
        index.path(media).write_bytes(b"demo" * 1000)
        record.files[media] = plan.MEDIA
        record.done.append(media)
        _images(index, record, item, items, Path(directory) / "images")
        index.add(record, item, [items[i] for i in (item.get("SeriesId"),
                                                    item.get("SeasonId")) if i in items])
    index.views = [i for i in library["items"] if i["Type"] == "CollectionFolder"]
    index.series[SERIES] = {"smart": True, "count": 3}
    index.save()
    return index


def _images(index, record, item, items, source):
    """The posters and backdrops of the item and its series, copied."""
    for owner, kinds in ((item["Id"], ("Primary", "Backdrop")),
                         (item.get("SeriesId"), ("Primary", "Backdrop"))):
        for kind in kinds:
            file = source / f"{owner}-{kind}.jpg"
            if not owner or not file.is_file():
                continue
            rel = plan.image_target(owner, kind, "demo")
            index.path(rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, index.path(rel))
            record.files[rel] = plan.IMAGE
            record.images[f"{owner}|{kind}"] = rel
            record.done.append(rel)
