"""What's New after an update (docs/release-channels.md): one toast on the
first start of a newer version, none in the demo, and the menu entry. The
toolkit tests which updates bring a toast. Needs a display."""
import json
import os

import pytest

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402
from phosh_toolkit import whats_new  # noqa: E402

from ephyra.main import SOURCE_METAINFO  # noqa: E402
from ephyra.main_menu import main_menu_button  # noqa: E402


@pytest.fixture
def start(app, signed_in, tmp_path, monkeypatch):
    """start() is a start of the app: a new window, with the last version
    read from the file anew. Returns the What's New toasts so far."""
    toasts = []
    add_toast = Adw.ToastOverlay.add_toast

    def record(overlay, toast):
        if toast.get_action_name() == "app.whats-new":
            toasts.append(toast.get_title())
        add_toast(overlay, toast)
    monkeypatch.setattr(Adw.ToastOverlay, "add_toast", record)
    monkeypatch.delenv("EPHYRA_DEMO", raising=False)
    monkeypatch.setattr(app, "connection", signed_in)
    before = set(app.get_windows())

    def close():
        for window in set(app.get_windows()) - before:
            window.destroy()

    def run():
        close()
        monkeypatch.setattr(app, "whats_new", whats_new.WhatsNew(
            SOURCE_METAINFO, tmp_path / "whats-new.json"))
        app.do_activate()
        return toasts
    yield run
    close()


def updated_from(tmp_path, version):
    (tmp_path / "whats-new.json").write_text(json.dumps(
        {"version": 1, "account": {"version": version, "entries": []}}))


def test_one_toast_after_an_update(app, start, tmp_path):
    updated_from(tmp_path, "0.1.0")
    title = f"Updated to {whats_new.release_notes.releases(SOURCE_METAINFO)[0].name}"
    assert start() == [title]
    missed = [release.version for release in app.whats_new.shown()]
    assert "0.2.0" in missed and "0.1.0" not in missed
    app.do_activate()  # the running app, opened again
    assert start() == [title]  # the second start


def test_no_toast_on_a_fresh_install(start, tmp_path):
    assert start() == []
    assert (tmp_path / "whats-new.json").exists()


def test_no_toast_and_nothing_stored_in_the_demo(start, tmp_path, monkeypatch):
    updated_from(tmp_path, "0.1.0")
    kept = (tmp_path / "whats-new.json").read_text()
    monkeypatch.setenv("EPHYRA_DEMO", "1")
    assert start() == []
    assert (tmp_path / "whats-new.json").read_text() == kept


@pytest.mark.parametrize("preferences", [True, False])
def test_the_menu_entry_is_above_about(app, preferences):
    menu = main_menu_button(preferences).get_menu_model()
    actions = [menu.get_item_attribute_value(i, "action").unpack()
               for i in range(menu.get_n_items())]
    assert actions[-2:] == ["app.whats-new", "app.about"]
    assert app.lookup_action("whats-new").get_enabled()
