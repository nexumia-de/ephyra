"""The downloads of one server on this device: the engine's queue, the
index of what is there and the rules around them (docs/downloads.md).
Every method is for the main loop; the engine's worker threads reach it
through `GLib.idle_add` at default priority (an idle source never runs
while slow frames keep the window redrawing, #21)."""
import logging
import time
from collections import namedtuple

from gi.repository import Gio, GLib, GObject
from phosh_toolkit import download_network, download_storage, route
from phosh_toolkit.download_queue import DONE, FAILED, PAUSED, Job
from phosh_toolkit.http import NETWORK, HttpError

from ephyra import settings
from ephyra.offline import download_folder, naming, plan, quality, relocate
from ephyra.offline.engines import Engines
from ephyra.offline.index import Index, Record
from ephyra.offline.outbox import Outbox

log = logging.getLogger("ephyra.offline")

# A removal that can still be taken back: the record; files that were
# not finished are queued again on undo. `kept`: files of the user's
# that took the name of a download (job error `exists`); commit() never
# deletes them.
Removal = namedtuple("Removal", "record kept", defaults=((),))

NONE, QUEUED, DOWNLOADING, PAUSED_STATE, FAILED_STATE, READY, UNAVAILABLE = (
    "none", "queued", "downloading", "paused", "failed", "ready", "unavailable")


def downloads_root(account):
    """The directory of one account's downloads: another server or user
    never shares files, queue or progress with this one."""
    return settings.data_dir() / "downloads" / download_storage.file_name(
        f"{account.server_id}/{account.user_id}")


class Downloads(GObject.Object):
    """"changed" (progress, a new or removed download), "message"(text)
    for something the user should read once."""
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "message": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, connection, root=None):
        super().__init__()
        self.conn = connection
        self.root = root or downloads_root(connection.account)
        self.index = Index(self.root)
        self.outbox = Outbox(self.root / "offline-progress.json")
        # The folder the user chose for videos and subtitles; "" is the
        # app's own directory (docs/downloads.md#a-folder-of-your-own).
        self.folder = connection.account.download_folder
        self.downloader = Engines(
            self.root, self._open_request, self._from_worker, self._limit(),
            self.folder, used=lambda: self.index.bytes_in(self.folder))
        self._handlers = []
        self._mover = None
        self._adding = set()    # asked for by the user, details on their way
        self.smart = None       # set by smart_run.SmartRunner
        self.index.forget_orphans()
        for record in self.index.incomplete():
            if record.home != self.folder:
                relocate.rehome(self.index, record, self.folder)
        self._queue_missing()

    # --- life -------------------------------------------------------------

    def start(self):
        self.downloader.start()
        self._handlers.append((self.conn, self.conn.connect(
            "state-changed", lambda *_: self.update_allowed())))
        if self.conn.watcher is not None:
            self._handlers.append((self.conn.watcher, self.conn.watcher.connect(
                "changed", lambda *_: self.update_allowed())))
        self.update_allowed()
        monitor = Gio.VolumeMonitor.get()
        self._handlers.append((monitor, monitor.connect(
            "mount-added", lambda *_: download_folder.may_be_back(self))))

    def close(self):
        download_folder.cancel_move(self)
        for emitter, handler in self._handlers:
            emitter.disconnect(handler)
        self._handlers = []
        self.downloader.stop()

    def _limit(self):
        return self.conn.account.download_limit or None

    def update_allowed(self):
        """The network condition: the user's choice against the network."""
        account = self.conn.account
        watcher = self.conn.watcher
        kind = self.conn.state if self.conn.state in (route.LOCAL, route.REMOTE) else None
        self.downloader.limit = self._limit()
        self.downloader.set_allowed(download_network.allowed(
            account.download_network, True if watcher is None else watcher.available,
            download_network.metered(), kind))

    # --- the engine -------------------------------------------------------

    def _open_request(self, job, headers, cancellable=None):
        jellyfin = self.conn.jellyfin
        if not jellyfin.base_url:
            raise HttpError(NETWORK, "Not connected")
        return jellyfin.open_download(plan.path(job.id, jellyfin.device_id), headers,
                                      cancellable)

    def _from_worker(self, job):
        GLib.idle_add(self._on_job, job, priority=GLib.PRIORITY_DEFAULT)

    def _on_job(self, job):
        if job is not None and job.state == DONE:
            for record in self.index.file_done(job.target, self.folder):
                self.finished(record)
            if plan.is_converted(job.id):
                self._stop_encoding(job.id)
        self.emit("changed")
        return GLib.SOURCE_REMOVE

    def finished(self, record):
        """A download is complete; the smart rule may want more."""
        log.info("download complete: %s", record.id)
        if self.smart is not None and record.smart:
            self.smart.later()

    def _stop_encoding(self, job_id):
        """The server's encoder of a converted download ends with it."""
        jellyfin = self.conn.jellyfin
        session = plan.play_session(job_id)
        self.conn.call(lambda: jellyfin.stop_encoding(session), _ignored)

    # --- queries ----------------------------------------------------------

    def used(self):
        """Bytes of all downloads on the phone, of every server, and of
        this account's in the download folder."""
        return download_storage.used(self.root.parent) + self.index.bytes_in(self.folder)

    def set_folder(self, folder):
        """The user chose another download folder; see download_folder."""
        return download_folder.change(self, folder)

    def move_downloads(self, finished):
        download_folder.move(self, finished)

    def folder_problem(self):
        """Why the download folder cannot be used now (card out), or None."""
        return download_storage.root_problem(self.folder) if self.folder else None

    def unavailable(self):
        """Complete downloads whose files cannot be read: their folder is
        gone. They count as not downloaded until it is back."""
        return [r for r in self.index.records.values()
                if r.complete and self.index.playable(r.id) is None]

    def has_downloads(self):
        return len(self.index) > 0

    def media_jobs(self):
        """{item id: engine job of its media file} for what is queued."""
        found = {}
        for job in self.downloader.jobs():
            kind, item_id, _detail = plan.parse(job.id)
            if kind == plan.MEDIA:
                found[item_id] = job
        return found

    def state(self, item_id, jobs=None):
        """(state, fraction 0–1 or None) of an item's download; `jobs`
        from media_jobs() when asking for many."""
        record = self.index.get(item_id)
        if record is None:
            return (QUEUED if item_id in self._adding else NONE), None
        if self.index.playable(item_id) is not None:
            return READY, 1.0
        if record.complete:
            return UNAVAILABLE, None
        job = (jobs if jobs is not None else self.media_jobs()).get(item_id)
        if job is None:
            return QUEUED, None
        if job.state == PAUSED:
            return PAUSED_STATE, self._fraction(job)
        if job.state == FAILED:
            return FAILED_STATE, self._fraction(job)
        return (DOWNLOADING if job.done else QUEUED), self._fraction(job)

    @staticmethod
    def _fraction(job):
        total = job.size or job.total or job.estimate
        return min(job.done / total, 1.0) if total and job.done else None

    def job_ids(self, item_id):
        """The queued jobs of an item's download, its images included."""
        record = self.index.get(item_id)
        targets = set(record.files) if record is not None else set()
        return [job.id for job in self.downloader.jobs()
                if job.target in targets or plan.parse(job.id)[1] == item_id]

    def is_adding(self, item_id):
        """True while the server is still asked for the details of a
        download the user wants."""
        return item_id in self._adding and item_id not in self.index

    def problem(self, item_id, jobs=None):
        """The text of a failed download, or ""."""
        job = (jobs if jobs is not None else self.media_jobs()).get(item_id)
        return job.message if job is not None and job.state == FAILED else ""

    def name_taken(self, item_id):
        """True when the download stopped because another file is at its
        name in the download folder (toolkit job error `exists`); the
        finished part is kept and `resume` publishes it once the name is
        free."""
        job = self.media_jobs().get(item_id)
        return job is not None and job.state == FAILED and job.error == "exists"

    def taken_names(self):
        """{item id: (target,)} of the media jobs that stopped with
        `exists`: the file there is the user's, not ours."""
        return {plan.parse(job.id)[1]: (job.target,)
                for job in self.downloader.jobs()
                if job.state == FAILED and job.error == "exists"
                and plan.parse(job.id)[0] == plan.MEDIA}

    def save_under_new_name(self, item_id, done=None):
        """Download an item again under a name that is free; the file
        that was in the way is the user's and stays. done(error)."""
        record, item = self.index.get(item_id), self.index.item(item_id)
        if record is None or item is None:
            return
        removal = self.remove(item_id, by_user=False)
        for rel, kind in list(record.files.items()):
            if kind == plan.IMAGE:      # shared; their jobs run on
                removal.record.files.pop(rel)
        self.commit(removal)
        self.add(item, smart=record.smart, done=done)

    def space_short(self):
        """True when a smart or other download stopped for lack of room."""
        return any(job.error == "space" for job in self.downloader.jobs())

    # --- adding -----------------------------------------------------------

    def fetch_details(self, item_id):
        """For a worker: the full item, its series and season, the
        segments and the next episode's id, which the offline pages and
        the player need."""
        jellyfin = self.conn.jellyfin
        item = jellyfin.item(item_id)
        parents = []
        if item.get("Type") == "Episode":
            for key in ("SeriesId", "SeasonId"):
                if item.get(key):
                    try:
                        parents.append(jellyfin.item(item[key]))
                    except HttpError as e:
                        log.info("%s of %s: %s", key, item_id, e)
        try:
            segments = jellyfin.media_segments(item_id)
        except HttpError:
            segments = {"Items": []}
        following = None
        if item.get("Type") == "Episode":
            try:
                following = (jellyfin.next_episode(item) or {}).get("Id")
            except HttpError:
                pass
        return item, parents, segments, following

    def add(self, item, smart=False, done=None):
        """Download `item` (movie or episode). A download that exists
        becomes a manual one when asked for by the user. done(error)."""
        item_id = item["Id"]
        existing = self.index.get(item_id)
        if existing is not None:
            if not smart and existing.smart:
                existing.smart = False
                self.index.save()
            self._queue_missing()
            self.emit("changed")
            if done:
                done(None)
            return

        if not smart:
            self._adding.add(item_id)
            self.emit("changed")

        def arrived(result, error):
            if not smart:
                if item_id not in self._adding:     # cancelled meanwhile
                    if done:
                        done(None)
                    return
                self._adding.discard(item_id)
            if error is not None:
                log.info("download of %s: %s", item_id, error)
                if not smart:
                    self.emit("changed")
                if done:
                    done(error)
                return
            self._create(*result, smart=smart)
            if done:
                done(None)
        self.conn.call(self.fetch_details, arrived, item_id)

    def _create(self, item, parents, segments, following, smart=False):
        if item["Id"] in self.index:
            return
        account = self.conn.account
        allowed = item.get("CanDownload", True) is not False
        chosen = quality.effective(account.download_quality, allowed)
        if chosen != account.download_quality and not account.download_notice:
            account.download_notice = True
            self.conn.save()
            self.emit("message", "Your account may not download original files. "
                      "Home Cinema downloads converted copies instead "
                      f"({quality.label(chosen)}).")
        record = Record(
            id=item["Id"], type=item.get("Type", "Movie"),
            series_id=item.get("SeriesId") or "",
            season=item.get("ParentIndexNumber") or 0,
            number=item.get("IndexNumber") or 0,
            quality=chosen, smart=smart, added=time.time(),
            user_data=dict(item.get("UserData") or {}),
            segments=segments or {}, next_id=following or "")
        record.home = self.folder
        targets = None
        if self.folder:
            targets = relocate.targets_for(
                self.index, item, self.folder, plan.container(item, chosen),
                plan.text_subtitles(item), parents=parents)
        specs = plan.files(item, chosen, targets)
        for job, target, _size, _estimate, _resumable, kind in specs:
            record.files[target] = kind
            if kind == plan.SUBTITLE:
                record.streams[target] = int(plan.parse(job)[2][1])
        for job, target, *_ in specs:
            if plan.parse(job)[0] == plan.IMAGE:
                _kind, owner, detail = plan.parse(job)
                record.images[f"{owner}|{detail[0]}"] = target
        self.index.add(record, item, parents)
        self._enqueue([(record, specs)])
        self.emit("changed")

    def _enqueue(self, plans):
        """Queue the files still to come of [(record, its plan.files())]
        together: each call writes the whole queue to disk."""
        self.downloader.add_many([
            Job(job, target, size=size, estimate=estimate, resumable=resumable)
            for record, specs in plans
            for job, target, size, estimate, resumable, _kind in specs
            if target not in record.done])

    def _queue_missing(self):
        """Queue the files of records that are not complete, after a
        restart or an undo."""
        plans = []
        for record in self.index.incomplete():
            item = self.index.item(record.id)
            if item is None:
                continue
            # The names chosen when the download was made, not new ones.
            targets = None
            if record.media:
                streams = self.index.subtitle_streams(record)
                targets = naming.Targets(
                    record.media, {number: rel for rel, number in streams.items()})
            plans.append((record, plan.files(item, record.quality, targets)))
        self._enqueue(plans)

    # --- removing ---------------------------------------------------------

    def remove(self, item_id, by_user=True):
        """Take a download away at once; returns a Removal for undo (its
        files are deleted by commit()). One whose details are still on
        their way is only not added."""
        adding = item_id in self._adding
        self._adding.discard(item_id)
        record = self.index.remove(item_id)
        if record is None:
            if adding:
                self.emit("changed")
            return None
        kept = self.taken_names().get(item_id, ())
        for job in self.downloader.jobs():
            if plan.parse(job.id)[1] == item_id and plan.parse(job.id)[0] != plan.IMAGE:
                self.downloader.cancel(job.id)
                if plan.is_converted(job.id):
                    self._stop_encoding(job.id)
        if by_user and record.smart and record.series_id:
            series = self.index.series.setdefault(record.series_id, {})
            series.setdefault("skip", []).append(item_id)
            self.index.save()
        self.emit("changed")
        return Removal(record, kept)

    def cancel(self, item_id):
        """The user stops a download that is not finished: gone at once,
        and the smart rule does not fetch it again."""
        removal = self.remove(item_id)
        if removal is not None:
            self.commit(removal)

    def commit(self, removal):
        """The removal is final: delete the files nothing else uses,
        except a file of the user's that is at a download's name."""
        for rel in removal.kept:
            removal.record.files.pop(rel, None)
        self.index.delete(removal.record)

    def undo(self, removal):
        self.index.restore(removal.record)
        series = self.index.series.get(removal.record.series_id)
        if series and removal.record.id in series.get("skip", []):
            series["skip"].remove(removal.record.id)
        self._queue_missing()
        self.emit("changed")

    def remove_all(self):
        """Every download away at once; the removals for undo."""
        for job in self.downloader.jobs():
            if plan.is_converted(job.id):
                self._stop_encoding(job.id)
        taken = self.taken_names()
        self.downloader.cancel_all()
        self.index.forget_damage()
        removals = [self.remove(item_id, by_user=False)
                    for item_id in list(self.index.records)]
        return [r._replace(kept=taken.get(r.record.id, ())) for r in removals
                if r is not None]


def _ignored(result, error):
    if error is not None:
        log.info("stopping the converted download's encoder: %s", error)
