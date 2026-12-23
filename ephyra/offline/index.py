"""What is on the phone: one record per downloaded movie or episode in
`index.json`, its metadata snapshot in `items/<id>/item.json`, and the
parents (series, seasons) and library list the offline pages need. The
engine's queue only knows files in progress; this is the intent and the
result (docs/downloads.md). Used from the main loop only. No GTK."""
import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from phosh_toolkit import download_fetch, download_storage

from ephyra.offline import plan

log = logging.getLogger("ephyra.offline")
VERSION = 1

MEDIA, ITEM_JSON = plan.MEDIA, "item.json"


@dataclass
class Record:
    id: str
    type: str = "Movie"             # Movie, Episode or another video
    series_id: str = ""
    season: int = 0
    number: int = 0
    quality: str = "original"
    smart: bool = False             # fetched by the smart rule: it may delete it
    added: float = 0
    watched_at: float = 0           # when it was first seen as watched
    files: dict = field(default_factory=dict)    # relative path -> kind
    images: dict = field(default_factory=dict)   # "<item id>|<kind>" -> path
    done: list = field(default_factory=list)     # complete files
    user_data: dict = field(default_factory=dict)
    segments: dict = field(default_factory=dict)  # MediaSegments answer
    next_id: str = ""               # the episode after it on the server
    size: int = 0                   # bytes of the media file when known
    # The folder the media file and subtitles are in ("" is the app's own
    # directory); the images always are in the app's directory.
    home: str = ""
    streams: dict = field(default_factory=dict)   # subtitle path -> stream index

    @property
    def media(self):
        return next((p for p, kind in self.files.items() if kind == MEDIA), "")

    @property
    def complete(self):
        return bool(self.files) and set(self.files) <= set(self.done)


def write_json(path, data):
    """Atomic, readable by the user only."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    tmp.replace(path)


class Index:
    def __init__(self, root):
        self.root = Path(root)
        self.json_path = self.root / "index.json"
        self.records = {}
        self.views = []          # the libraries, for the offline sidebar
        self.parents = {}        # series and season items by id
        self.series = {}         # series id -> {"smart", "count", "skip"}
        self._items = {}
        # An index that could not be read is kept as index.bad; while it
        # is there, the files on disk are not orphans (forget_orphans).
        self.bad_path = self.root / "index.bad"
        self._load()

    # --- file -------------------------------------------------------------

    def _load(self):
        try:
            data = json.loads(self.json_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.warning("index not readable, downloads kept on disk: %s", e)
            try:
                self.json_path.replace(self.bad_path)
            except OSError:
                pass
            return
        known = {f.name for f in fields(Record)}
        for raw in data.get("records", []):
            if isinstance(raw, dict) and raw.get("id"):
                record = Record(**{k: v for k, v in raw.items() if k in known})
                self.records[record.id] = record
        self.views = data.get("views") or []
        self.parents = data.get("parents") or {}
        self.series = data.get("series") or {}

    def save(self):
        try:
            write_json(self.json_path, {
                "version": VERSION, "views": self.views,
                "parents": self.parents, "series": self.series,
                "records": [asdict(r) for r in self.records.values()]})
        except OSError as e:
            log.warning("index not saved: %s", e)

    # --- records ----------------------------------------------------------

    def __contains__(self, item_id):
        return item_id in self.records

    def __len__(self):
        return len(self.records)

    def get(self, item_id):
        return self.records.get(item_id)

    def add(self, record, item, parents=()):
        """Keep `record` with the snapshot `item`; `parents`: the series
        and season items the offline pages show."""
        item = {k: v for k, v in item.items() if k != "UserData"}
        write_json(self.root / plan.item_dir(record.id) / ITEM_JSON, item)
        self._items[record.id] = item
        record.user_data = dict(record.user_data or {})
        self.records[record.id] = record
        for parent in parents:
            self.parents[parent["Id"]] = parent
        self.save()

    def item(self, item_id):
        """The item as the server's `GET /Items/{id}` gave it, with the
        user data kept up to date here; None when not downloaded."""
        record = self.records.get(item_id)
        if record is None:
            return None
        if item_id not in self._items:
            try:
                path = self.root / plan.item_dir(item_id) / ITEM_JSON
                self._items[item_id] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.warning("item %s: no metadata", item_id)
                return None
        return dict(self._items[item_id], UserData=dict(record.user_data))

    def remove(self, item_id):
        """Forget a record (its files stay until `delete_files`)."""
        record = self.records.pop(item_id, None)
        self._items.pop(item_id, None)
        self.save()
        return record

    def restore(self, record):
        self.records[record.id] = record
        self.save()

    # --- queries ----------------------------------------------------------

    def movies(self):
        return [r for r in self.records.values() if r.type != "Episode"]

    def episodes(self, series_id=None):
        """Downloaded episodes in series order."""
        found = [r for r in self.records.values()
                 if r.type == "Episode" and (series_id is None or r.series_id == series_id)]
        return sorted(found, key=lambda r: (r.series_id, r.season, r.number, r.id))

    def series_ids(self):
        return sorted({r.series_id for r in self.records.values()
                       if r.type == "Episode" and r.series_id})

    def incomplete(self):
        return [r for r in self.records.values() if not r.complete]

    def path(self, rel, home=""):
        """The path of `rel` below `home` (a download folder; "" is the
        app's directory)."""
        return download_storage.resolve(Path(home) if home else self.root, rel)

    def record_path(self, record, rel):
        """Where one file of `record` is: the media file and subtitles
        in its home, images in the app's directory."""
        return self.path(rel, "" if record.files.get(rel) == plan.IMAGE else record.home)

    def subtitle_streams(self, record):
        """{subtitle path: stream index} of the finished subtitles of
        `record`; downloads made before readable names are found from
        their hashed names."""
        found = dict(record.streams)
        item = self.item(record.id)
        for rel, kind in record.files.items():
            if kind == plan.SUBTITLE and rel not in found and item:
                for stream in plan.text_subtitles(item):
                    if plan.subtitle_target(record.id, stream["Index"]) == rel:
                        found[rel] = stream["Index"]
        return found

    def folder_problem(self, record):
        """Why the files of `record` cannot be read now (its folder is
        not there), or None."""
        return download_storage.root_problem(record.home) if record.home else None

    def bytes_in(self, home):
        """Bytes the downloads in the folder `home` take, the hidden
        parts included: the folder may hold other files too."""
        total = 0
        for record in self.records.values():
            if record.home != home:
                continue
            for rel, kind in record.files.items():
                if kind == plan.IMAGE:
                    continue
                try:
                    path = self.path(rel, home)
                except ValueError:
                    continue
                for candidate in (path, download_fetch.part_path(path)):
                    try:
                        total += candidate.lstat().st_size
                    except OSError:
                        pass
        return total

    def playable(self, item_id):
        """The media file of a finished download, or None."""
        record = self.records.get(item_id)
        if record is None or record.media not in record.done:
            return None
        try:
            path = self.record_path(record, record.media)
        except ValueError:
            return None
        return path if path.is_file() else None

    def local_image(self, item_id, kind):
        """A downloaded image of an item, from any download, or None."""
        key = f"{item_id}|{kind}"
        for record in self.records.values():
            rel = record.images.get(key)
            if rel and rel in record.done:
                try:
                    return self.path(rel)
                except ValueError:
                    return None
        return None

    # --- progress ---------------------------------------------------------

    def file_done(self, rel, home=""):
        """A file finished (in the folder `home` unless it is an image):
        the records that wait for it, now complete, are returned."""
        finished = []
        for record in self.records.values():
            if rel in record.files and rel not in record.done and (
                    record.files[rel] == plan.IMAGE or record.home == home):
                record.done.append(rel)
                if rel == record.media:
                    try:
                        record.size = self.record_path(record, rel).stat().st_size
                    except (OSError, ValueError):
                        pass
                if record.complete:
                    finished.append(record)
        self.save()
        return finished

    def set_user_data(self, item_id, data):
        record = self.records.get(item_id)
        if record is not None and data is not None:
            record.user_data = {**record.user_data, **data}

    def note_star(self, item_id, data):
        """Keep the star of a series or season from the server's user
        data; the rest of its snapshot stays as downloaded."""
        parent = self.parents.get(item_id)
        if parent is None or "IsFavorite" not in (data or {}):
            return
        kept = parent.get("UserData") or {}
        if bool(kept.get("IsFavorite")) != bool(data["IsFavorite"]):
            self.parents[item_id] = dict(parent, UserData=dict(
                kept, IsFavorite=bool(data["IsFavorite"])))
            self.save()

    # --- files ------------------------------------------------------------

    def unreferenced(self, record):
        """Files of `record` that no other record uses (images are shared
        between the episodes of a series)."""
        used = {self._place(other, rel) for other in self.records.values()
                if other is not record for rel in other.files}
        return [rel for rel in record.files if self._place(record, rel) not in used]

    @staticmethod
    def _place(record, rel):
        return ("" if record.files.get(rel) == plan.IMAGE else record.home, rel)

    def delete_files(self, rels, record=None):
        """Delete the files `rels` (of `record`, whose folder they are
        in; without it in the app's directory), then the folders that
        became empty. Only files the app wrote; a folder of the user's
        stays, with whatever else is in it."""
        for rel in rels:
            try:
                path = (self.record_path(record, rel) if record
                        else self.path(rel))
            except ValueError:
                continue
            path.unlink(missing_ok=True)
            download_fetch.discard(path)
            for old in _legacy_parts(path):
                old.unlink(missing_ok=True)
            if record is not None and record.home and record.files.get(rel) != plan.IMAGE:
                _prune_up(path.parent, Path(record.home).resolve())
        self._prune_folders()

    def _prune_folders(self):
        folder = self.root / "items"
        if folder.is_dir():
            for sub in folder.iterdir():
                try:
                    if sub.is_dir() and not any(sub.iterdir()):
                        sub.rmdir()
                except OSError:
                    pass

    def forget_damage(self):
        """The user removed all downloads: what a lost index left behind
        may go at the next start."""
        self.bad_path.unlink(missing_ok=True)

    def delete(self, record):
        """Delete what only `record` used, with its metadata. An item
        downloaded again before the removal was final keeps its metadata."""
        self.delete_files(self.unreferenced(record), record)
        if record.id not in self.records:
            (self.root / plan.item_dir(record.id) / ITEM_JSON).unlink(missing_ok=True)
        self._prune_folders()

    def _is_live_part(self, path, known):
        """True for the hidden part, its state file or a temporary copy of
        it belonging to a known file; the visible `<name>.part` of toolkit
        v0.10.0 is never live."""
        name = path.name.removesuffix(".tmp").removesuffix(".json")
        if not (name.startswith(".") and name.endswith(".part")):
            return False
        target = path.with_name(name[1:-len(".part")])
        return target.relative_to(self.root).as_posix() in known

    def forget_orphans(self):
        """Delete what no record names: a removal the app was closed in
        the middle of, a download whose record was never written. Not
        after the index was lost: then every file would look orphaned."""
        if self.bad_path.exists():
            return
        known = {rel for r in self.records.values() for rel in r.files}
        known |= {plan.item_dir(r.id) + "/" + ITEM_JSON for r in self.records.values()}
        for top in ("items", "images"):
            base = self.root / top
            if not base.is_dir():
                continue
            for path in list(base.rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                rel = path.relative_to(self.root).as_posix()
                if rel not in known and not self._is_live_part(path, known):
                    path.unlink(missing_ok=True)
        self._prune_folders()


def _legacy_parts(path):
    """The unfinished files of toolkit v0.10.0 (`<name>.part` and its
    `.json`), which later versions no longer write."""
    return (path.with_name(path.name + ".part"),
            path.with_name(path.name + ".part.json"))


def _prune_up(folder, stop):
    """Remove `folder` and its parents while they are empty, never
    `stop` (the download folder) itself or anything above it."""
    while folder != stop and stop in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return          # not empty, or not ours to remove
        folder = folder.parent
