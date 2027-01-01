"""The start and Sign Out never ask the keyring on the main thread, where
its unlock prompt would keep the window away or freeze it, and a keyring
that could not be asked is not taken for "signed out" (#182). Needs a
display. What this does not show: a real keyring's prompt; the stand-in
(prompting.py) only waits like one."""
import os

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

from gi.repository import Gtk  # noqa: E402
from phosh_toolkit import proxy_login, router  # noqa: E402
from phosh_toolkit.http import origin  # noqa: E402
from phosh_toolkit.keyring import (CERTIFICATE_PASSWORD, Keyring,  # noqa: E402
                                   KeyringUnavailable)
from phosh_toolkit.testing import P12_PASSWORD  # noqa: E402

from ephyra import connection, keyring, settings, setup, start_page  # noqa: E402
from ephyra.demo import PASSWORD, TOKEN  # noqa: E402
from test_closed_pages_ui import left, parts  # noqa: E402
from test_offline_ui import walk  # noqa: E402
from test_preferences_ui import saved, wait  # noqa: E402


@pytest.fixture
def account(demo, pki, monkeypatch):
    """Signed in to the demo server in an earlier run, with a client
    certificate and a proxy's cookies."""
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)
    store = settings.Store()
    account = store.load()
    account.remote_url = demo.url
    account.server_id = demo.library["server"]["Id"]
    account.user_id = demo.library["user"]["Id"]
    account.user_name = "Robin"
    account.certificate = "client.p12"
    settings.certificates().save((pki / "client.p12").read_bytes(), P12_PASSWORD)
    proxy_login.CookieJar(keyring.KEYRING).save({origin(demo.url): "s=1"})
    keyring.store(keyring.TOKEN, TOKEN)
    store.save(account)
    return account


@pytest.fixture
def start(app, prompt):
    """start(): the window as the app opens it, with the keyring's prompt
    still open, or unlocked with ask=False."""
    from ephyra.window import Window
    windows = []

    def start(ask=True):
        if ask:
            prompt.ask()
        window = Window(app, connection.Connection(watch=False))
        windows.append(window)
        window.set_default_size(360, 720)
        window.present()
        run_until(window.get_mapped)
        return window
    yield start
    prompt.answered.set()
    for window in windows:
        run_until(lambda: not window.connection.reading_login)
        page = window.nav.get_visible_page()
        if isinstance(page, setup.SetupPage):   # its form asks as well
            run_until(lambda: page.form.reading.arrived)
        window.destroy()


@pytest.fixture
def dismissed(monkeypatch):
    """A prompt that is dismissed while the list has something in it. The
    list collects what was asked."""
    dismissed, read = [True], Keyring.read

    def refuse(self, kind):
        if dismissed:
            dismissed.append(kind)
            raise KeyringUnavailable("dismissed")
        return read(self, kind)
    monkeypatch.setattr(Keyring, "read", refuse)
    return dismissed


def page_of(window):
    return window.nav.get_visible_page()


def shown(window):
    page = page_of(window)
    assert isinstance(page, start_page.StartPage)
    return page.stack.get_visible_child_name()


def test_the_window_shows_while_the_keyring_prompts(account, start, demo, prompt):
    window = start()
    conn = window.connection
    assert shown(window) == "blank"     # no flash with an unlocked keyring
    run_until(lambda: shown(window) == "waiting")
    assert not conn.signed_in and window.main is None and window.offline is None
    assert prompt.calls == [("read", keyring.TOKEN)]
    for action in ("preferences", "search", "refresh", "show-downloads"):
        window.get_application().activate_action(action, None)
    assert shown(window) == "waiting" and window.get_visible_dialog() is None
    # The network changes meanwhile: nothing goes out as someone signed in.
    conn.resolve()
    run_until(lambda: conn.state == "remote")
    assert window.main is None
    prompt.answered.set()
    run_until(lambda: window.main is not None)
    assert page_of(window) is window.main
    assert conn.signed_in and conn.jellyfin.token == TOKEN
    assert conn.jellyfin.http.certificate is not None
    assert conn.certificate_error is None
    assert conn.jellyfin.http.cookies == {origin(demo.url): "s=1"}
    assert ("read", CERTIFICATE_PASSWORD) in prompt.calls
    run_until(lambda: conn.state == "remote" and window.main.views)


def test_a_dismissed_prompt_is_not_signed_out(account, start, prompt, dismissed):
    window = start()
    prompt.answered.set()
    run_until(lambda: shown(window) == "failed")
    page, conn = page_of(window), window.connection
    # Asked once: every question would open the prompt again.
    assert dismissed[1:] == [keyring.TOKEN]
    assert not conn.signed_in and saved().signed_in
    wait(0.5)       # the spinner's timer leaves it alone
    assert shown(window) == "failed"
    # Dismissed again, then unlocked.
    page.try_again.emit("clicked")
    assert shown(window) == "waiting"
    run_until(lambda: shown(window) == "failed")
    assert dismissed[1:] == [keyring.TOKEN] * 2
    dismissed.clear()
    page.try_again.emit("clicked")
    run_until(lambda: window.main is not None)
    assert conn.signed_in
    run_until(lambda: conn.state == "remote" and window.main.views)


def test_the_start_page_is_freed(account, start, prompt, dismissed):
    window = start()
    prompt.answered.set()
    run_until(lambda: shown(window) == "failed")
    refs = parts(page_of(window))
    dismissed.clear()
    page_of(window).try_again.emit("clicked")
    run_until(lambda: window.main is not None)
    assert not left(refs)


def test_signing_in_again_without_the_keyring(account, start, prompt, dismissed):
    """Without a keyring at all, Try Again never helps."""
    window = start()
    prompt.answered.set()
    run_until(lambda: shown(window) == "failed")
    page_of(window).sign_in_again.emit("clicked")
    page = page_of(window)
    assert isinstance(page, setup.SetupPage)
    page.form.certificate_rows.remove()
    page.button.emit("clicked")
    run_until(lambda: isinstance(page_of(window), setup.SignInPage))
    page = page_of(window)
    assert page.user.get_text() == "Robin"
    page.password.set_text(PASSWORD)
    page.button.emit("clicked")
    run_until(lambda: window.main is not None)
    assert window.connection.signed_in


def test_without_a_token_the_setup_page_shows(account, start, prompt):
    keyring.clear(keyring.TOKEN)
    window = start()
    prompt.answered.set()
    run_until(lambda: isinstance(page_of(window), setup.SetupPage))
    assert not window.connection.signed_in


def test_nobody_signed_in_asks_nothing_at_the_start(app, prompt):
    prompt.ask()
    conn = connection.Connection(watch=False)
    assert not conn.reading_login and not conn.signed_in
    wait(0.1)
    assert prompt.calls == []


def test_a_window_opened_after_the_prompt_was_dismissed(account, app, dismissed):
    from ephyra.window import Window
    conn = connection.Connection(watch=False)
    run_until(lambda: not conn.reading_login)
    window = Window(app, conn)
    assert shown(window) == "failed"
    window.destroy()


def test_the_failed_page_fits_a_phone(account, start, prompt, dismissed):
    window = start()
    prompt.answered.set()
    run_until(lambda: shown(window) == "failed")
    page = page_of(window)
    run_until(lambda: page.try_again.get_height() > 0)
    for button in (page.try_again, page.sign_in_again):
        ok, bounds = button.compute_bounds(window)
        assert ok and bounds.get_height() >= 44
        assert bounds.get_y() + bounds.get_height() <= 720
    assert page.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360
    assert [w for w in walk(page) if getattr(w, "get_tooltip_text", str)()
            == "Main Menu"]


# --- Sign Out ----------------------------------------------------------------

@pytest.fixture
def library(account, start, prompt):
    """The window of someone signed in, whose keyring prompts again from
    the next call on."""
    window = start(ask=False)
    run_until(lambda: window.main is not None and window.main.views)
    wait(0.3)
    prompt.ask()
    return window


def test_sign_out_does_not_wait_for_the_keyring(library, demo, prompt):
    conn = library.connection
    conn.sign_out()
    library.show_setup()
    assert not conn.signed_in and not saved().signed_in
    assert isinstance(page_of(library), setup.SetupPage)
    run_until(lambda: ("clear", keyring.TOKEN) in prompt.calls)
    # The server is told with the token, which the app has dropped.
    run_until(lambda: any(r[1] == "/Sessions/Logout" for r in demo.requests))
    headers, = [r[2] for r in demo.requests if r[1] == "/Sessions/Logout"]
    assert f'Token="{TOKEN}"' in headers["Authorization"]
    prompt.answered.set()
    prompt.strict = False
    run_until(lambda: keyring.lookup(keyring.TOKEN) is None)


def test_a_refused_token_does_not_wait_either(library, prompt):
    library.connection.unauthorized()
    assert isinstance(page_of(library), setup.SetupPage)
    run_until(lambda: ("clear", keyring.TOKEN) in prompt.calls)


def test_a_late_sign_out_keeps_the_token_of_the_next_sign_in(library, demo, prompt):
    conn = library.connection
    conn.sign_out(tell_server=False)
    done = []
    conn.signed_in_as({"AccessToken": "new", "User": demo.library["user"]},
                      demo.library["server"], done.append)
    run_until(lambda: ("clear", keyring.TOKEN) in prompt.calls)
    wait(0.3)
    assert ("store", keyring.TOKEN) not in prompt.calls and not done
    prompt.answered.set()
    run_until(lambda: done)
    assert done == [None] and conn.signed_in
    prompt.strict = False
    assert keyring.lookup(keyring.TOKEN) == "new"


def test_the_setup_page_removes_a_token_that_stayed(account, start, secret):
    """It asks the keyring for its form, so a refused Sign Out needs no
    prompt of its own (#188)."""
    secret.stored[keyring.TOKEN] = "old"
    account.user_id, account.token_left = "", True
    settings.Store().save(account)
    window = start(ask=False)
    assert isinstance(page_of(window), setup.SetupPage)
    run_until(lambda: not saved().token_left)
    assert keyring.TOKEN not in secret.stored


def test_the_setup_page_leaves_it_after_a_dismissed_prompt(account, start, secret):
    secret.stored[keyring.TOKEN] = "old"
    account.user_id, account.token_left = "", True
    settings.Store().save(account)
    secret.dismissed = True
    window = start(ask=False)
    run_until(lambda: page_of(window).form.reading.arrived)
    wait(0.2)
    assert ("clear", keyring.TOKEN) not in secret.calls and saved().token_left
