"""The list of video folders (docs/local-videos.md): every folder is
switched on or off and removed, `~/Videos` included; what the account
file keeps of it, and the rows in the preferences (need a display)."""
import json
import os
from types import SimpleNamespace

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw
from phosh_toolkit import folder_group
from phosh_toolkit import folders as toolkit_folders
from phosh_toolkit.route import REMOTE

from ephyra import settings, video_folder_group
from ephyra.videos.folders import VideoFolders, rescan
from ephyra.videos.library import LocalVideos
from test_local_videos import tree  # noqa: F401
from test_offline_ui import labels, walk, window_for


@pytest.fixture
def home_videos(tmp_path, monkeypatch):
    path = tmp_path / "home" / "Videos"
    path.mkdir(parents=True)
    monkeypatch.setattr(toolkit_folders.GLib, "get_user_special_dir", lambda kind: str(path))
    return str(path)


def card(tmp_path, name="Card"):
    path = tmp_path / "doc" / "a1b2" / name
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def reopened(listed):
    """The list after saving the account file and opening it again."""
    account = settings.Account()
    listed.store(account)
    settings.Store().save(account)
    return VideoFolders(settings.Store().load())


def shown(listed):
    return [(f.path, f.enabled) for f in listed.folders()]


def test_every_folder_is_switched_and_removed_and_that_is_kept(home_videos, tmp_path):
    a, b = card(tmp_path, "A"), card(tmp_path, "B")
    listed = VideoFolders(settings.Account(video_folders=[a, b]))
    assert shown(listed) == [(home_videos, True), (a, True), (b, True)]
    listed.set_on(a, False)
    listed.set_on(home_videos, False)
    listed = reopened(listed)
    assert shown(listed) == [(home_videos, False), (a, False), (b, True)]
    assert listed.active() == [b]
    listed.set_on(a, True)
    assert listed.remove(home_videos) is not None and listed.remove(b) is not None
    listed = reopened(listed)
    assert shown(listed) == [(a, True)]
    listed.remove(a)
    assert shown(reopened(listed)) == []       # no folder at all is fine


def test_undo_brings_a_folder_back_with_its_switch_and_place(home_videos, tmp_path):
    a, b = card(tmp_path, "A"), card(tmp_path, "B")
    listed = VideoFolders(settings.Account(video_folders=[a, b]))
    listed.set_on(a, False)
    listed.set_on(home_videos, False)
    before = shown(listed)
    for path in (a, home_videos):
        index = listed.remove(path)
        assert path not in dict(shown(listed))
        listed.restore(path, index)
        listed.restore(path, index)            # twice: listed once
        assert shown(listed) == before


def test_a_folder_added_again_is_on(home_videos, tmp_path):
    a = card(tmp_path)
    listed = VideoFolders(settings.Account(video_folders=[a]))
    for path in (a, home_videos):
        listed.set_on(path, False)
        listed.remove(path)
        listed = reopened(listed)
        assert listed.add(path) and not listed.add(path + "/")
    assert shown(reopened(listed)) == [(home_videos, True), (a, True)]


def test_a_system_without_a_videos_folder_does_not_count_as_removing_it(home_videos, tmp_path,
                                                                        monkeypatch):
    a, account = card(tmp_path), settings.Account()
    with monkeypatch.context() as without:
        without.setattr(toolkit_folders.GLib, "get_user_special_dir", lambda kind: None)
        listed = VideoFolders(account)
        assert listed.add(a) and shown(listed) == [(a, True)]
        listed.store(account)
    assert shown(VideoFolders(account)) == [(home_videos, True), (a, True)]


@pytest.mark.parametrize("default_on", [True, False])
def test_the_account_file_of_v0_7_0_opens_with_the_same_folders(home_videos, tmp_path,
                                                                default_on):
    a = card(tmp_path)
    store = settings.Store()
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"version": 1, "account": {
        "user_name": "kim", "video_folders": [a], "video_default_on": default_on}}))
    account = store.load()
    assert account.user_name == "kim"
    assert shown(VideoFolders(account)) == [(home_videos, default_on), (a, True)]


def test_a_missing_folder_that_is_off_does_not_keep_its_videos(home_videos, tmp_path, tree):
    videos, done = LocalVideos(tmp_path / "data"), []
    account = settings.Account(video_folders=[str(tree)])
    rescan(videos, account, done=done.append)
    run_until(lambda: len(done) == 1)
    assert videos.has_videos()
    tree.rename(tree.with_name("card out"))
    rescan(videos, account, done=done.append)
    run_until(lambda: len(done) == 2)
    assert videos.entries                      # on: kept for when it is back
    account.video_folders_off = [str(tree)]
    rescan(videos, account, done=done.append)
    run_until(lambda: len(done) == 3)
    assert not videos.entries


def test_the_preferences_switch_and_remove_every_folder(app, demo, monkeypatch, home_videos,
                                                        tmp_path, tree):
    from ephyra.preferences import PreferencesDialog
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    dialog = PreferencesDialog(window)
    dialog.present(window)
    toasts = []
    # The dialog's own toast overlay is the target; the toasts are kept here.
    assert hasattr(folder_group.toast_target(dialog), "add_toast")
    for module in (folder_group, video_folder_group):
        monkeypatch.setattr(module, "toast_target",
                            lambda widget: SimpleNamespace(add_toast=toasts.append))
    group = next(w for w in walk(dialog) if isinstance(w, video_folder_group.VideoFolderGroup))
    videos, account = window.offline.videos, conn.account
    # An added folder is in the list at once.
    assert group.add_paths([str(tree)])
    run_until(videos.has_videos)
    assert {"Videos", tree.name} <= set(labels(dialog))
    for path in (home_videos, str(tree)):
        row = group.row_for(path)
        assert row.switch.get_active() and row.remove_button.is_ancestor(row)
    # Off: its videos go, the folder stays. On: they are back.
    group.row_for(str(tree)).switch.set_active(False)
    run_until(lambda: not videos.has_videos())
    assert settings.Store.load(conn.store).video_folders_off == [str(tree)]
    group.row_for(str(tree)).switch.set_active(True)
    run_until(videos.has_videos)
    # ~/Videos goes like any other, with Undo.
    group.row_for(home_videos).remove_button.emit("clicked")
    assert group.row_for(home_videos) is None and not account.video_default_listed
    assert toasts[-1].get_button_label() == "Undo"
    toasts[-1].emit("button-clicked")
    assert group.row_for(home_videos) is not None and account.video_default_listed
    # A folder that is there already: said, not ignored.
    assert not group.add_paths([str(tree)])
    assert isinstance(toasts[-1], Adw.Toast) and toasts[-1].get_title() == "Already in the list"
    run_until(lambda: not videos.scanning)
    dialog.close()
    again = PreferencesDialog(window)
    again.present(window)
    assert {"Videos", tree.name} <= set(labels(again))
    again.close()
    window.destroy()
