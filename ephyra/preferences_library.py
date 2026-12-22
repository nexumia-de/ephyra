"""Preferences → Library: the video folders whose films and series are
shown in the app next to the server's (docs/local-videos.md), and where
uploads of them go (docs/uploads.md)."""
from gi.repository import Adw
from phosh_toolkit.folder_group import FolderGroup

from ephyra import download_actions, preferences_uploads
from ephyra.videos import folders as video_folders


def summary(videos):
    """"3 films · 2 series", or what the scan does."""
    if videos.scanning:
        return "Looking for videos…"
    films, series = len(videos.movies), len(videos.series_items)
    if not films and not series:
        return "No videos found"
    parts = [f"{films} film{'' if films == 1 else 's'}"] if films else []
    if series:
        parts.append(f"{series} series")
    return " · ".join(parts)


def build(window):
    page = Adw.PreferencesPage(title="Library", icon_name="folder-videos-symbolic")
    conn = window.connection
    account = conn.account
    videos = window.offline.videos
    folders = video_folders.folder_list(account)
    group = FolderGroup(
        folders, "Video Folders",
        description="Films and series that are files on this phone or its memory "
                    "card show up on Home under On This Phone. Names like "
                    "Title (2019) and S01E02, and .nfo files, tell what they are.")

    def changed(_group):
        account.video_folders = list(folders.paths)
        account.video_default_on = folders.default_on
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
    page.add(preferences_uploads.library_group(window))
    return page
