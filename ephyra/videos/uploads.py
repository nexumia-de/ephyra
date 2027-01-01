"""Sending videos that are only on the phone to the server
(docs/uploads.md): the toolkit's upload engine with Ephyra's plan of
files, network condition and the state the pages show. Every method is
for the main loop; the engine's worker reaches it through
`GLib.idle_add`. What happens on the server afterwards is in
after_upload.py. No GTK."""
import json
import logging
import time

from gi.repository import GLib, GObject
from phosh_toolkit import (
    download_network,
    download_storage,
    route,
    tasks,
    upload_channel,
    webdav,
)
from phosh_toolkit.download_queue import DONE, FAILED, QUEUED, RUNNING
from phosh_toolkit.http import AUTH
from phosh_toolkit.router import CONNECTING
from phosh_toolkit.uploads import Uploader, UploadJob
from phosh_toolkit.webdav import EXISTS

from ephyra import settings
from ephyra.offline.index import write_json
from ephyra.videos import upload_plan
from ephyra.videos.server import series_folder
from ephyra.videos.upload_login import UploadLogin

log = logging.getLogger("ephyra.uploads")

NONE, WAITING, UPLOADING, STOPPED, UPLOADED, ON_SERVER = (
    "none", "waiting", "uploading", "stopped", "uploaded", "on-server")
# How long an uploaded video counts as on its way into the library: the
# server's scan runs every 12 hours by default. Then it can be sent again
# (a file that is there is skipped).
EXPECTED = 24 * 3600
KINDS = {"movie": "movies", "episode": "tvshows"}


class FolderMissing(Exception):
    """The library's folder is not in the upload folder: a wrong name
    would make a folder no library reads."""


def uploads_root(account):
    """The directory of one account's upload queue."""
    return settings.data_dir() / "uploads" / download_storage.file_name(
        f"{account.server_id}/{account.user_id}")


def check_folder(send, folder):
    """Raise FolderMissing unless `folder` is there (in a worker)."""
    found = webdav.stat(send, folder)
    if found is None or not found.folder:
        raise FolderMissing(f"There is no folder “{folder}” in the upload folder"
                            if folder else "The upload folder is not there")


def _entry_id(job_id):
    return job_id.split("|")[0]


def _is_video(job_id):
    return job_id.endswith("|" + upload_plan.VIDEO)


def _kept(job):
    """The server has its own .nfo or subtitle: that one stays, and the
    job counts for nothing until it is dropped (_on_job, start)."""
    return job.state == FAILED and job.error == EXISTS and not _is_video(job.id)


class Uploads(GObject.Object):
    """"changed": progress, a new or finished upload, what the server
    has. "finished"(names): nothing more to send for now and these videos
    are on the server."""
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, connection, videos, root=None):
        super().__init__()
        self.conn = connection
        self.videos = videos
        self.root = root or uploads_root(connection.account)
        self.uploaded = self._load()    # {entry id: {"path", "at"}}
        self._fresh = []                # names since the last "finished"
        self._preparing = set()         # entry ids being looked up
        self._route = None              # the last route to the server
        self._handlers = []
        self._retry = False             # configure() waits for the login
        # Nothing is sent before the keyring has answered.
        self._login = UploadLogin(connection.account, self._on_login)
        self.uploader = Uploader(self.root, self._folder(), self._from_worker)

    # --- life -------------------------------------------------------------

    def start(self):
        self._handlers.append((self.videos, self.videos.connect(
            "changed", lambda *_: self.emit("changed"))))
        self._handlers.append((self.conn, self.conn.connect(
            "state-changed", lambda *_: self.update_allowed())))
        if self.conn.watcher is not None:
            self._handlers.append((self.conn.watcher, self.conn.watcher.connect(
                "changed", lambda *_: self.update_allowed())))
        for job in self.uploader.jobs():
            if _kept(job):      # the app was closed before _on_job
                self.uploader.cancel(job.id)
        self.uploader.start()
        self.update_allowed()

    def close(self):
        for emitter, handler in self._handlers:
            emitter.disconnect(handler)
        self._handlers = []
        self._login.close()
        self.uploader.stop()

    @property
    def configured(self):
        return bool(self.conn.account.upload_url)

    def _folder(self):
        """The engine's request function: the upload folder through the
        server's own client (certificate, proxy login)."""
        return upload_channel.Folder(self.conn.jellyfin.http, self.conn.account.upload_url,
                                     self._login.user, self._login.password)

    def configure(self):
        """The address or the login changed in the preferences. The queue
        goes on once the login is read, with what had stopped."""
        self._retry = True
        self._login.read()
        self.update_allowed()

    def _on_login(self):
        self.uploader.send = self._folder()
        self.update_allowed()
        if self._retry:     # not at the start: what stopped waits for a tap
            self._retry = False
            self.uploader.resume()

    @property
    def login_known(self):
        """False while the keyring may still wait to be unlocked."""
        return self._login.known

    def update_allowed(self):
        account, watcher = self.conn.account, self.conn.watcher
        # While the route is looked for again (any change of the network, a
        # request that timed out) the last one counts: stopping a running
        # upload would send it again from the first byte.
        if self.conn.state != CONNECTING:
            self._route = self.conn.state if self.conn.state in (
                route.LOCAL, route.REMOTE) else None
        self.uploader.set_allowed(
            self.configured and self._login.known and download_network.allowed(
                account.upload_network, True if watcher is None else watcher.available,
                download_network.metered(), self._route))
        self.emit("changed")

    # --- the library an upload goes to --------------------------------------

    def library(self, kind):
        """What the user chose for "movies" or "tvshows": {"id", "name",
        "folder"}, or None."""
        return self.conn.account.upload_libraries.get(kind)

    def set_library(self, kind, library, folder, done):
        """Keep the choice if its folder is there; done(error). Not
        Connection.call: a refusal of the upload folder is no sign-out."""
        def checked(_result, error):
            if error is None:
                account = self.conn.account
                account.upload_libraries = {**account.upload_libraries, kind: {
                    "id": library["Id"], "name": library["Name"], "folder": folder}}
                self.conn.save()
                self.emit("changed")
            done(error)
        self._login.then(lambda: tasks.run(
            check_folder, checked, self.uploader.send, folder))

    # --- adding -------------------------------------------------------------

    def ids(self, item_id):
        """The entry ids of a film, an episode, a season or a series."""
        if item_id in self.videos.entries:
            return [item_id]
        return [e["Id"] for e in self.videos.episodes(item_id)]

    def add(self, ids, done):
        """Queue the videos the server does not have; done(error). Their
        library must be chosen (library())."""
        jobs = self.jobs()
        entries = [self.videos.entries[i] for i in ids
                   if self.state(i, jobs)[0] == NONE and i in self.videos.entries]
        if not entries:
            done(None)
            return
        jellyfin, uploaded = self.conn.jellyfin, self.paths()
        folders = {e["kind"]: self.library(KINDS[e["kind"]])["folder"] for e in entries}
        self._preparing |= {e["id"] for e in entries}
        self.emit("changed")

        def prepare(send):
            for folder in set(folders.values()):
                check_folder(send, folder)
            shows = {}
            for entry in entries:
                name = entry.get("series")
                if name and name not in shows:
                    shows[name] = series_folder(jellyfin, entry, uploaded)
            return [(entry, upload_plan.files(entry, folders[entry["kind"]],
                                              shows.get(entry.get("series"), "")))
                    for entry in entries]

        def prepared(plans, error):
            # Without those cancelled meanwhile.
            wanted = self._preparing & {e["id"] for e in entries}
            self._preparing -= wanted
            self._queue([(entry, files, folders[entry["kind"]])
                         for entry, files in plans or () if entry["id"] in wanted])
            self.emit("changed")
            done(error)
        self._login.then(lambda: tasks.run(prepare, prepared, self.uploader.send))

    def _queue(self, plans):
        """Queue the files of [(entry, its files, the library's folder)]
        together: each call writes the whole queue to disk."""
        known = {job.target for job in self.uploader.jobs()}
        jobs, videos = [], {}
        for entry, files, folder in plans:
            for file in files:
                if file.target in known:
                    continue    # the series' tvshow.nfo with its first episode
                known.add(file.target)
                if file.role == upload_plan.VIDEO:
                    videos[entry["id"]] = {
                        "path": upload_plan.below(file.target, folder), "at": 0}
                jobs.append(UploadJob(f"{entry['id']}|{file.role}", file.source, file.target))
        if videos:
            self.uploaded.update(videos)
            self._save()
        self.uploader.add_many(jobs)

    def jobs(self):
        """{entry id: [its jobs]} in the queue's order. A caller that asks
        for the state of many videos gets it once: each call copies the
        whole queue."""
        found = {}
        for job in self.uploader.jobs():
            if _kept(job):
                continue    # else "Stopped" while the video is still to come
            found.setdefault(_entry_id(job.id), []).append(job)
        return found

    def cancel(self, ids):
        self._preparing -= set(ids)
        jobs = self.jobs()
        for entry_id in ids:
            for job in jobs.get(entry_id, ()):
                self.uploader.cancel(job.id)
        self._ended()
        self.emit("changed")

    def retry(self, ids):
        jobs = self.jobs()
        for entry_id in ids:
            for job in jobs.get(entry_id, ()):
                if job.state == FAILED:
                    self.uploader.resume(job.id)

    # --- the engine ---------------------------------------------------------

    def _from_worker(self, job):
        GLib.idle_add(self._on_job, job, priority=GLib.PRIORITY_DEFAULT)

    def _on_job(self, job):
        if job is not None:
            if job.state == DONE and _is_video(job.id):
                self._arrived(_entry_id(job.id))
            elif _kept(job):
                self.uploader.cancel(job.id)
            if job.state in (DONE, FAILED):
                self._ended()
        self.emit("changed")
        return GLib.SOURCE_REMOVE

    def _arrived(self, entry_id):
        log.info("uploaded: %s", entry_id)
        self.uploaded.setdefault(entry_id, {"path": ""})["at"] = time.time()
        self._save()
        self._fresh.append(self.name(entry_id))

    def _ended(self):
        """"finished" once per batch: the server's scan starts again from
        the beginning with every request for one."""
        if self._fresh and not any(j.state in (QUEUED, RUNNING) for j in self.uploader.jobs()):
            names, self._fresh = self._fresh, []
            self.emit("finished", names)

    # --- what the pages show --------------------------------------------------

    def name(self, entry_id):
        entry = self.videos.entries.get(entry_id)
        if entry is None:
            return "Video"
        return entry.get("title") or f"Episode {entry.get('number', '')}".strip()

    def state(self, entry_id, jobs=None):
        """(state, fraction 0…1 of the video file); `jobs`: jobs()."""
        if self.videos.matched(entry_id):
            return ON_SERVER, 1
        if entry_id in self._preparing:
            return WAITING, 0
        jobs = (self.jobs() if jobs is None else jobs).get(entry_id, ())
        if any(j.state == FAILED for j in jobs):
            return STOPPED, 0
        video = next((j for j in jobs if _is_video(j.id)), None)
        if any(j.state == RUNNING for j in jobs):
            fraction = video.done / video.total if video and video.total else 0
            return UPLOADING, fraction
        if jobs:
            return WAITING, 0
        if time.time() - self.uploaded.get(entry_id, {}).get("at", 0) < EXPECTED:
            return UPLOADED, 1
        return NONE, 0

    def summary(self, ids):
        """(state, fraction) of several videos together: a season or
        series counts by its videos."""
        jobs = self.jobs()
        states = [s for s in (self.state(i, jobs) for i in ids) if s[0] != ON_SERVER]
        if not states:
            return ON_SERVER, 1
        kinds = [s[0] for s in states]
        done = sum(s[1] for s in states) / len(states)
        for state in (UPLOADING, WAITING, STOPPED, NONE):
            if state in kinds:
                return state, done
        return UPLOADED, 1

    def problem(self, entry_id, jobs=None):
        """Why the upload of a video stopped; `jobs`: jobs()."""
        jobs = self.jobs() if jobs is None else jobs
        return next((j.message for j in jobs.get(entry_id, ()) if j.state == FAILED), "")

    def blocked(self):
        """What keeps the whole queue waiting until the user acts, or ""."""
        if not self.uploader.jobs():
            return ""
        if not self.configured:
            return "no upload address is set"
        error = self.uploader.blocked
        if error is None:
            return ""
        return describe(error)

    def paths(self):
        """{entry id: path below the library's folder} of the uploads, for
        matching.py."""
        return {i: u["path"] for i, u in self.uploaded.items() if u.get("at") and u.get("path")}

    # --- on disk --------------------------------------------------------------

    def _load(self):
        try:
            found = json.loads((self.root / "uploaded.json").read_text(encoding="utf-8"))["videos"]
            return {i: {"path": str(u["path"]), "at": float(u["at"])} for i, u in found.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("list of uploads not read: %s", e)
            return {}

    def _save(self):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            write_json(self.root / "uploaded.json", {"version": 1, "videos": self.uploaded})
        except OSError as e:
            log.warning("list of uploads not saved: %s", e)


def describe(error):
    """An error of the upload folder for the user."""
    if getattr(error, "kind", None) == AUTH:
        return "the upload folder refused the user name or password"
    return str(error)
