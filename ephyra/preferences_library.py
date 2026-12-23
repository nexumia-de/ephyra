"""Preferences → Library: the video folders whose films and series are
shown in the app next to the server's (docs/local-videos.md), and where
uploads of them go (docs/uploads.md)."""
from gi.repository import Adw

from ephyra import download_actions, preferences_uploads
from ephyra.video_folder_group import VideoFolderGroup
from ephyra.videos import folders as video_folders


def summary(videos):
    """"3 movies · 2 shows", or what the scan does."""
    if videos.scanning:
        return "Looking for videos…"
    found = ((len(videos.movies), "movie"), (len(videos.series_items), "show"))
    return " · ".join(f"{count} {kind}{'' if count == 1 else 's'}"
                      for count, kind in found if count) or "No videos found"


def build(window, upload_folder):
    page = Adw.PreferencesPage(title="Library", icon_name="folder-videos-symbolic")
    conn = window.connection
    account = conn.account
    videos = window.offline.videos
    folders = video_folders.VideoFolders(account)
    group = VideoFolderGroup(
        folders, "Video Folders",
        description="Movies and shows that are files on this device or its memory "
                    "card show up on Home under On This Device. Names like "
                    "Title (2019) and S01E02, and .nfo files, tell what they are.")

    def changed(_group):
        folders.store(account)
        conn.save()
        video_folders.rescan(videos, account)

    group.connect("changed", changed)
    page.add(group)
    found = Adw.PreferencesGroup()
    row = Adw.ActionRow(title="Found")
    row.add_css_class("property")
    found.add(row)
    download_actions.follow(videos, row, lambda: row.set_subtitle(summary(videos)))
    page.add(found)
    page.add(preferences_uploads.library_group(window, upload_folder))
    return page
