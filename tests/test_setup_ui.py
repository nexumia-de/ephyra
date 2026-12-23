"""The first pages (#119): Connect in view on a phone screen, the home
network folded away below it, and the main menu. The sign-in itself is
tested in test_ui.py. Needs a display."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk  # noqa: E402

from phosh_toolkit import connection_form, router  # noqa: E402

from ephyra import connection, settings, setup  # noqa: E402

NOWHERE = "http://127.0.0.1:9"


@pytest.fixture
def start(app, monkeypatch):
    """start(**account values): the first page in a window of the phone's
    size."""
    from ephyra.window import Window
    for module in (router, connection_form):
        monkeypatch.setattr(module.network, "current_ssids", lambda: None)
    windows = []

    def start(**values):
        store = settings.Store()
        account = store.load()
        for name, value in values.items():
            setattr(account, name, value)
        store.save(account)
        window = Window(app, connection.Connection(store, watch=False))
        windows.append(window)
        window.set_default_size(360, 720)
        window.present()
        page = window.nav.get_visible_page()
        run_until(lambda: page.button.get_height() > 0)
        return window, page
    yield start
    for window in windows:
        window.destroy()


def top_and_bottom(widget, window):
    ok, bounds = widget.compute_bounds(window)
    assert ok
    return bounds.get_y(), bounds.get_y() + bounds.get_height()


def descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


def menu_actions(page):
    """The actions of the page's main menu."""
    button, = [w for w in descendants(page) if isinstance(w, Gtk.MenuButton)
               and w.get_tooltip_text() == "Main Menu"]
    assert button.get_primary()
    model = button.get_menu_model()
    return [model.get_item_attribute_value(i, "action").get_string()
            for i in range(model.get_n_items())]


def test_connect_is_in_view_right_below_the_server(start):
    window, page = start()
    _, server_end = top_and_bottom(page.form.server, window)
    top, bottom = top_and_bottom(page.button, window)
    assert server_end <= top
    assert bottom <= 720
    # The optional part follows it, folded, and is in view as well.
    row_top, row_bottom = top_and_bottom(page.home.row, window)
    assert bottom <= row_top and row_bottom <= 720
    assert not page.form.home.get_mapped()


def test_no_field_has_the_focus_at_the_start(start):
    """The on-screen keyboard would cover the page (toolkit rule 11)."""
    window, _page = start()
    run_until(lambda: not isinstance(window.get_focus(), Gtk.Editable))


def test_home_network_unfolds_and_scrolls_into_view(start):
    window, page = start()
    page.home.row.activate()
    run_until(page.form.local.get_mapped)
    run_until(lambda: top_and_bottom(page.form.local, window)[1] <= 720)
    page.home.row.activate()
    run_until(lambda: not page.form.home.get_mapped())


def test_a_saved_home_network_is_shown(start):
    """After a sign-out the addresses stay, and are checked by Connect."""
    _window, page = start(local_url=NOWHERE)
    assert page.form.home.get_mapped()


@pytest.mark.parametrize("remote, local", [
    ("https://media.example.org", "http://"),   # not an address
    (NOWHERE, NOWHERE),                         # neither answers
])
def test_an_error_at_the_local_address_is_not_hidden(start, remote, local):
    _window, page = start()
    page.form.remote.set_text(remote)
    page.form.local.set_text(local)
    assert not page.form.home.get_mapped()
    page.button.emit("clicked")
    run_until(lambda: page.form.local.has_css_class("error"))
    run_until(page.form.home.get_mapped)


def test_report_a_problem_is_offered_before_and_at_sign_in(start, demo):
    window, page = start()
    assert menu_actions(page) == ["app.report-problem", "app.whats-new",
                                  "app.about"]
    page.form.remote.set_text(demo.url)
    page.button.emit("clicked")
    run_until(lambda: isinstance(window.nav.get_visible_page(), setup.SignInPage))
    assert menu_actions(window.nav.get_visible_page()) == [
        "app.report-problem", "app.whats-new", "app.about"]
