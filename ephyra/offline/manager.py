"""The downloads of one server on this phone: the engine's queue, the
index of what is there and the rules around them (docs/downloads.md).
Every method is for the main loop; the engine's worker threads reach it
through `GLib.idle_add` at default priority (an idle source never runs
while slow frames keep the window redrawing, #21)."""
import logging
import time
from collections import namedtuple

from gi.repository import GLib, GObject
from phosh_toolkit import download_network, download_storage, route
from phosh_toolkit.download_queue import DONE, FAILED, PAUSED, Job
from phosh_toolkit.downloads import Downloader
from phosh_toolkit.http import NETWORK, HttpError

from ephyra import settings
from ephyra.offline import plan, quality
from ephyra.offline.index import Index, Record
from ephyra.offline.outbox import Outbox

log = logging.getLogger("ephyra.offline")

# A removal that can still be taken back: the record; files that were
# not finished are queued again on undo.
Removal = namedtuple("Removal", "record")

NONE, QUEUED, DOWNLOADING, PAUSED_STATE, FAILED_STATE, READY = (
    "none", "queued", "downloading", "paused", "failed", "ready")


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
        self.downloader = Downloader(
            self.root, self._open_request, notify=self._from_worker,
            workers=1, limit=self._limit())
        self._handlers = []
        self.smart = None       # set by smart_run.SmartRunner
        self.index.forget_orphans()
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

    def close(self):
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
            for record in self.index.file_done(job.target):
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
        """Bytes of all downloads on the phone, of every server."""
        return download_storage.used(self.root.parent)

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
            return NONE, None
        if self.index.playable(item_id) is not None:
            return READY, 1.0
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

    def problem(self, item_id, jobs=None):
        """The text of a failed download, or ""."""
        job = (jobs if jobs is not None else self.media_jobs()).get(item_id)
        return job.message if job is not None and job.state == FAILED else ""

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

        def arrived(result, error):
            if error is not None:
                log.info("download of %s: %s", item_id, error)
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
        specs = plan.files(item, chosen)
        for _job, target, _size, _estimate, _resumable, kind in specs:
            record.files[target] = kind
        for job, target, *_ in specs:
            if plan.parse(job)[0] == plan.IMAGE:
                _kind, owner, detail = plan.parse(job)
                record.images[f"{owner}|{detail[0]}"] = target
        self.index.add(record, item, parents)
        self._enqueue(record, specs)
        self.emit("changed")

    def _enqueue(self, record, specs):
        for job, target, size, estimate, resumable, _kind in specs:
            if target in record.done:
                continue
            self.downloader.add(Job(job, target, size=size, estimate=estimate,
                                    resumable=resumable))

    def _queue_missing(self):
        """Queue the files of records that are not complete, after a
        restart or an undo."""
        for record in self.index.incomplete():
            item = self.index.item(record.id)
            if item is None:
                continue
            self._enqueue(record, plan.files(item, record.quality))

    # --- removing ---------------------------------------------------------

    def remove(self, item_id, by_user=True):
        """Take a download away at once; returns a Removal for undo (its
        files are deleted by commit())."""
        record = self.index.remove(item_id)
        if record is None:
            return None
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
        return Removal(record)

    def cancel(self, item_id):
        """The user stops a download that is not finished: gone at once,
        and the smart rule does not fetch it again."""
        removal = self.remove(item_id)
        if removal is not None:
            self.commit(removal)

    def commit(self, removal):
        """The removal is final: delete the files nothing else uses."""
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
        self.downloader.cancel_all()
        self.index.forget_damage()
        removals = [self.remove(item_id, by_user=False)
                    for item_id in list(self.index.records)]
        return [r for r in removals if r is not None]


def _ignored(result, error):
    if error is not None:
        log.info("stopping the converted download's encoder: %s", error)
