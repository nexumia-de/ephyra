"""The two download engines of one account: the media engine fetches
videos and subtitles into the download folder (or the app's own
directory), the image engine posters and backdrops, always into the
app's directory, so a folder of the user holds media files only
(docs/downloads.md#a-folder-of-your-own). It answers like one
`phosh_toolkit.downloads.Downloader`. No GTK."""
from pathlib import Path

from phosh_toolkit.download_queue import Queue
from phosh_toolkit.downloads import Downloader

from ephyra.offline import plan

IMAGE_QUEUE = "queue-images.json"


class Engines:
    def __init__(self, root, open_request, notify, limit=None, folder="", used=None):
        """`root`: the app's directory of this account; `folder`: the
        download folder ("" for the app's directory); `used()` counts
        the bytes the downloads take in the folder."""
        self.root = Path(root)
        self._open_request, self._notify, self._used = open_request, notify, used
        self.images = Downloader(
            self.root, open_request, notify=notify, workers=1, limit=limit,
            queue=Queue(self.root / IMAGE_QUEUE))
        self.media = self._media(folder, limit)
        self._started = False
        self._leave_images_to_their_engine()

    def _media(self, folder, limit):
        return Downloader(
            Path(folder) if folder else self.root, self._open_request,
            notify=self._notify, workers=1, limit=limit, state_dir=self.root,
            external=bool(folder), used=self._used if folder else None)

    def _leave_images_to_their_engine(self):
        """Before the two engines the queue held the images too."""
        for job in self.media.jobs():
            if plan.parse(job.id)[0] == plan.IMAGE:
                self.media.cancel(job.id)

    def use_folder(self, folder):
        """Switch the media engine to `folder`. The queue of the old one
        must be empty (the manager cancels it first)."""
        old = self.media
        old.stop()
        self.media = self._media(folder, old.limit)
        self.media.set_allowed(old.allowed)
        if self._started:
            self.media.start()

    # --- like a Downloader ----------------------------------------------------

    def _both(self):
        return (self.media, self.images)

    def start(self):
        self._started = True
        for engine in self._both():
            engine.start()

    def stop(self, timeout=5):
        self._started = False
        for engine in self._both():
            engine.stop(timeout)

    @property
    def allowed(self):
        return self.media.allowed

    def set_allowed(self, allowed):
        for engine in self._both():
            engine.set_allowed(allowed)

    @property
    def limit(self):
        return self.media.limit

    @limit.setter
    def limit(self, value):
        for engine in self._both():
            engine.limit = value

    @property
    def blocked(self):
        """What stopped the queue: the folder first."""
        return self.media.blocked or self.images.blocked

    def resume(self, job_id=None):
        for engine in self._both():
            engine.resume(job_id)

    def jobs(self):
        return self.media.jobs() + self.images.jobs()

    def get(self, job_id):
        return self.media.get(job_id) or self.images.get(job_id)

    def add_many(self, jobs):
        """Queue `jobs` with one write of each engine's queue file. The
        media engine goes first: it raises for a target it refuses, and
        then nothing is queued (the images' names are hashes)."""
        media, images = [], []
        for job in jobs:
            (images if plan.parse(job.id)[0] == plan.IMAGE else media).append(job)
        self.media.add_many(media)
        self.images.add_many(images)

    def cancel(self, job_id):
        return self.media.cancel(job_id) or self.images.cancel(job_id)

    def cancel_all(self):
        for engine in self._both():
            engine.cancel_all()
