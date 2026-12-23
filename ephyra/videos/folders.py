"""The video folders as the account keeps them: `~/Videos` and the
folders added through the file chooser portal, each switched on or off
and removable, and the scan of the active ones."""
import os

from phosh_toolkit.folders import Folder, FolderList


class VideoFolders(FolderList):
    """phosh_toolkit's FolderList with a switch for every folder and
    without a fixed one: `~/Videos` is listed first until the user removes
    it, and again when they add it."""

    def __init__(self, account):
        self.videos_path = None
        self.off = set()
        super().__init__(account.video_folders, default="VIDEOS",
                         default_on=account.video_default_on)
        self.off.update(account.video_folders_off)
        self.videos_path = self.default_path
        if not account.video_default_listed:
            self.default_path = None

    def folders(self):
        return [Folder(f.path, enabled=f.enabled if f.default else f.path not in self.off)
                for f in super().folders()]

    def add(self, path):
        if path and self.default_path is None and os.path.normpath(path) == self.videos_path:
            self.default_path, self.default_on = self.videos_path, True
            return True
        if not super().add(path):
            return False
        # A folder chosen now is on, also if it was off when it was removed.
        self.off.discard(self.paths[-1])
        return True

    def remove(self, path):
        """Any folder; `off` keeps its switch for restore()."""
        if path and path == self.default_path:
            self.default_path = None
            return 0
        return super().remove(path)

    def restore(self, path, index):
        if path == self.videos_path:
            self.default_path = path
        else:
            super().restore(path, index)

    def set_on(self, path, on):
        if path == self.default_path:
            self.set_default_on(on)
        elif on:
            self.off.discard(path)
        else:
            self.off.add(path)

    def store(self, account):
        """Write the list to the account (not saved to disk here)."""
        account.video_folders = list(self.paths)
        account.video_folders_off = [p for p in self.paths if p in self.off]
        account.video_default_on = self.default_on
        # A system without a Videos folder now is not the user removing it.
        if self.videos_path:
            account.video_default_listed = self.default_path is not None


def rescan(videos, account, done=None):
    """Scan the active folders. Folders that are listed but not there
    now (a card that was taken out) keep their entries."""
    folders = VideoFolders(account)
    active = folders.active()
    away = [f.path for f in folders.folders() if f.enabled and f.missing]
    videos.scan(active, keep=away, done=done)
