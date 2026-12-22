"""The video folders as the account keeps them: a FolderList of
phosh_toolkit (`~/Videos` first, switched on or off, and the folders
added through the file chooser portal) and the scan of its active
folders."""
from phosh_toolkit.folders import FolderList


def folder_list(account):
    return FolderList(account.video_folders, default="VIDEOS",
                      default_on=account.video_default_on)


def rescan(videos, account, done=None):
    """Scan the active folders. Folders that are listed but not there
    now (a card that was taken out) keep their entries."""
    folders = folder_list(account)
    active = folders.active()
    away = [f.path for f in folders.folders() if f.enabled and f.missing]
    videos.scan(active, keep=away, done=done)
