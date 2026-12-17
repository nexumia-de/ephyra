"""Putting downloads where the download folder says: new names for
downloads that are not finished when the folder changes, and copying
the finished ones on request (Move Downloads;
docs/downloads.md#a-folder-of-your-own). The copy runs in a thread and
reports to the main loop; the old file goes only after its copy is
complete. No GTK."""
import errno
import logging
import os
import shutil
import threading
from pathlib import Path

from gi.repository import GLib
from phosh_toolkit import download_storage

from ephyra.offline import naming, plan

log = logging.getLogger("ephyra.offline")
CHUNK = 4 * 1024 * 1024


def parents_of(index, item):
    """The series and season items of an episode that the index keeps."""
    return [index.parents[i] for i in (item.get("SeriesId"), item.get("SeasonId"))
            if i in index.parents]


def taken_in(index, folder, planned=()):
    """`taken(rel)` for naming.targets(): a path another download in
    `folder` has, one planned, or one that is there (the folder may hold
    other files; FAT ignores case)."""
    claimed = {rel.casefold() for r in index.records.values() if r.home == folder
               for rel in r.files}
    claimed |= {rel.casefold() for rel in planned}

    def taken(rel):
        return rel.casefold() in claimed or (Path(folder) / rel).exists()
    return taken


def targets_for(index, item, folder, container, subtitles, planned=(), parents=None):
    """Where `item`'s media file and `subtitles` (stream dicts) go in
    `folder` ("": the app's own directory, hashed names); `parents`: its
    series and season, when not in the index yet."""
    if folder:
        return naming.targets(item, container,
                              parents_of(index, item) if parents is None else parents,
                              subtitles,
                              taken_in(index, folder, planned))
    return naming.Targets(plan.media_target(item["Id"], container),
                          {s["Index"]: plan.subtitle_target(item["Id"], s["Index"])
                           for s in subtitles})


def rehome(index, record, folder):
    """A download that is not finished starts again in `folder`: what
    was finished of it there is deleted, the names are made anew."""
    item = index.item(record.id)
    if item is None:
        return
    index.delete_files([rel for rel, kind in record.files.items()
                        if kind != plan.IMAGE and rel in record.done], record)
    targets = targets_for(index, item, folder, plan.container(item, record.quality),
                          plan.text_subtitles(item))
    specs = plan.files(item, record.quality, targets)
    record.files = {target: kind for _job, target, *_rest, kind in specs}
    record.streams = {target: int(plan.parse(job)[2][1])
                      for job, target, *_rest, kind in specs if kind == plan.SUBTITLE}
    record.done = [rel for rel in record.done if record.files.get(rel) == plan.IMAGE]
    record.home = folder
    index.save()


def elsewhere(index, folder):
    """The finished downloads that are not in `folder`."""
    return [r for r in index.records.values() if r.complete and r.home != folder]


class Move:
    """One download's copies: [(source, new path)] and its new names."""

    def __init__(self, record, pairs, targets):
        self.record, self.pairs, self.targets = record, pairs, targets


def plan_moves(index, folder):
    """The Moves of every download that is elsewhere; paths are
    reserved so that two downloads never get the same name."""
    moves, planned = [], []
    for record in elsewhere(index, folder):
        item = index.item(record.id)
        if item is None or not record.media:
            continue
        streams = index.subtitle_streams(record)
        wanted = set(streams.values())
        subtitles = [s for s in plan.text_subtitles(item) if s["Index"] in wanted]
        targets = targets_for(index, item, folder, Path(record.media).suffix.lstrip("."),
                              subtitles, planned)
        pairs = [(index.record_path(record, record.media), targets.media)]
        pairs += [(index.record_path(record, rel), targets.subtitles[number])
                  for rel, number in streams.items() if number in targets.subtitles]
        planned += [rel for _src, rel in pairs]
        moves.append(Move(record, pairs, targets))
    return moves


def copy_file(source, root, rel, cancelled):
    """Copy `source` to `rel` below `root` through a hidden part file,
    so no other player sees half a file. OSError when the room or the
    folder is gone; InterruptedError when cancelled."""
    target = download_storage.resolve(root, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name("." + target.name + ".part")
    try:
        with open(source, "rb") as src, open(part, "wb") as dst:
            while chunk := src.read(CHUNK):
                if cancelled():
                    raise InterruptedError
                dst.write(chunk)
        _publish(part, target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _publish(part, target):
    """Give `part` its final name, never replacing a file that is there
    now (it was free when the moves were planned; another player or a
    new download may have made it since): FileExistsError then. A hard
    link is atomic; where the folder has none (FAT) check right before."""
    try:
        os.link(part, target)
    except FileExistsError:
        raise
    except OSError:
        if target.exists():
            raise FileExistsError(errno.EEXIST, "File exists", str(target)) from None
        os.replace(part, target)
        return
    part.unlink(missing_ok=True)


def discard(root, rels):
    """Delete the copies Ephyra made at `rels` below `root`."""
    for rel in rels:
        try:
            download_storage.resolve(root, rel).unlink(missing_ok=True)
        except OSError as e:
            log.warning("could not remove the copy %s: %s", rel, e)


class Mover:
    """Copies the Moves one after another in a worker thread below
    `root` (the download folder, or the app's directory when
    `external` is false); `one_done(move)` and `finished(error)` run in
    the main loop."""

    def __init__(self, root, external, moves, one_done, finished):
        self.root, self.external, self.moves = Path(root), external, moves
        self._one_done, self._finished = one_done, finished
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def start(self):
        threading.Thread(target=self._work, daemon=True, name="move-downloads").start()

    def _work(self):
        error = ""
        try:
            for move in self.moves:
                self._copy(move)
                GLib.idle_add(self._tell, move, priority=GLib.PRIORITY_DEFAULT)
        except InterruptedError:
            error = "cancelled"
        except OSError as e:
            log.warning("moving downloads: %s", e)
            error = "Could not copy to the new place: " + (e.strerror or str(e))
        GLib.idle_add(self._tell, None, error, priority=GLib.PRIORITY_DEFAULT)

    def _copy(self, move):
        problem = download_storage.root_problem(self.root) if self.external else None
        if problem:
            raise OSError(0, problem)
        size = sum(src.stat().st_size for src, _rel in move.pairs)
        if download_storage.free(self.root) - download_storage.RESERVE < size:
            raise OSError(0, "Not enough space")
        copied = []
        try:
            for source, rel in move.pairs:
                copy_file(source, self.root, rel, lambda: self._cancelled)
                copied.append(rel)
        except BaseException:
            discard(self.root, copied)      # our own copies; the old files stay
            raise

    def _tell(self, move, error=""):
        if move is not None:
            self._one_done(move)
        else:
            self._finished(error)
        return GLib.SOURCE_REMOVE
