"""Saving the connection and signing in never ask the keyring on the main
thread, where its unlock prompt would freeze the window (#180). Needs a
display. What this does not show: a real keyring's prompt; the stand-in
only waits like one."""
import os
import threading

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

from phosh_toolkit import upload_channel  # noqa: E402
from phosh_toolkit.certificate import CertificateFile  # noqa: E402
from phosh_toolkit.keyring import CERTIFICATE_PASSWORD, Keyring  # noqa: E402
from phosh_toolkit.testing import P12_PASSWORD  # noqa: E402

from ephyra import keyring, settings, setup  # noqa: E402
from ephyra.demo import PASSWORD, TOKEN  # noqa: E402
from test_preferences_ui import (answer, asked, dialog, saved,  # noqa: E402,F401
                                 wait, window)
from test_setup_ui import start  # noqa: E402,F401


class Prompt:
    """While `strict` the keyring refuses the main thread; elsewhere every
    call waits for `answered`, like one behind the unlock prompt."""

    def __init__(self):
        self.strict = False
        self.answered = threading.Event()
        self.answered.set()
        self.calls, self.refused = [], []

    def ask(self):
        """The next calls open the prompt."""
        self.strict = True
        self.answered.clear()

    def wait(self, call):
        # The login of the upload folder is still read on the main thread
        # when the library opens (#181).
        if not self.strict or call == ("read", upload_channel.KIND):
            return
        self.calls.append(call)
        if threading.current_thread() is threading.main_thread():
            self.refused.append(call)
            raise AssertionError(f"{call} on the main thread")
        assert self.answered.wait(10)


@pytest.fixture
def prompt(monkeypatch):
    prompt = Prompt()

    def waiting(name):
        plain = getattr(Keyring, name)

        def call(self, kind, *args):
            prompt.wait((name, kind))
            return plain(self, kind, *args)
        return call
    for name in ("read", "store", "clear"):
        monkeypatch.setattr(Keyring, name, waiting(name))
    for name in ("store", "clear"):     # bound when the module was imported
        monkeypatch.setattr(keyring, name, getattr(keyring.KEYRING, name))
    yield prompt
    prompt.answered.set()
    assert not prompt.refused


@pytest.fixture
def full(monkeypatch):
    """No room for the certificate while the list has something in it."""
    full, save = [True], CertificateFile.save

    def refuse(self, data, password=""):
        if full:
            raise OSError(28, "No space left on device", str(self.path))
        save(self, data, password)
    monkeypatch.setattr(CertificateFile, "save", refuse)
    return full


def choose(form, pki):
    form.choose_data((pki / "client.p12").read_bytes(), "client.p12")
    form.password.set_text(P12_PASSWORD)


def save(dialog):  # noqa: F811
    dialog.connection_page.save_button.emit("clicked")


def test_save_waits_for_the_keyring_in_a_worker(window, dialog, prompt, pki):  # noqa: F811
    page, conn = dialog.connection_page, window.connection
    choose(dialog.form, pki)
    dialog.form.home_networks.add("Home")
    prompt.ask()
    save(dialog)
    run_until(lambda: prompt.calls)
    wait(0.2)
    # Nothing is half saved while the prompt is open, also not by others.
    assert page.keeping and not conn.account.certificate
    conn.account.auto_next = False
    conn.save()
    assert saved().home_networks == [] and not saved().certificate
    prompt.answered.set()
    run_until(lambda: not page.keeping)
    account = saved()
    assert account.home_networks == ["Home"] and account.certificate
    assert not account.auto_next
    assert conn.jellyfin.http.certificate is not None
    assert conn.certificate_error is None
    assert not page.bar.get_revealed() and dialog.get_can_close()
    run_until(lambda: conn.state == "remote")
    assert ("read", CERTIFICATE_PASSWORD) in prompt.calls
    # Removed again: it is no longer used.
    dialog.form.certificate_rows.remove()
    save(dialog)
    run_until(lambda: not saved().certificate)
    run_until(lambda: not page.keeping)
    assert conn.jellyfin.http.certificate is None


def test_a_save_that_cannot_be_kept_says_why(window, dialog, pki, full):  # noqa: F811
    page = dialog.connection_page
    choose(dialog.form, pki)
    dialog.form.home_networks.add("Home")
    save(dialog)
    run_until(lambda: dialog.form.server_message.text)
    assert dialog.form.server_message.text == \
        "Connection not saved: No space left on device"
    assert page.bar.get_revealed() and page.save_button.get_sensitive()
    assert not dialog.get_can_close()
    assert window.connection.account.home_networks == []
    assert saved().home_networks == [] and not saved().certificate
    full.clear()
    save(dialog)
    run_until(lambda: saved().certificate and saved().home_networks == ["Home"])


def test_an_account_file_that_cannot_be_written(window, dialog, monkeypatch):  # noqa: F811
    def refuse(self, account):
        raise OSError(28, "No space left on device")
    dialog.form.home_networks.add("Home")
    with monkeypatch.context() as patch:
        patch.setattr(settings.Store, "save", refuse)
        save(dialog)
        run_until(lambda: dialog.form.server_message.text)
    assert window.connection.account.home_networks == []
    assert dialog.connection_page.unsaved
    save(dialog)
    run_until(lambda: saved().home_networks == ["Home"])


@pytest.mark.parametrize("fails", (False, True))
def test_closing_while_the_keyring_prompts_still_saves(window, dialog, prompt,  # noqa: F811
                                                       pki, monkeypatch, fails):
    toasts = []
    monkeypatch.setattr(window, "toast", toasts.append)
    dialog.form.home_networks.add("Home")
    if fails:
        def refuse(self, data, password=""):
            self.keyring.store(CERTIFICATE_PASSWORD, password)
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(CertificateFile, "save", refuse)
        choose(dialog.form, pki)
    prompt.ask()
    save(dialog)
    run_until(lambda: prompt.calls)
    dialog.close()      # without a question: Discard would come too late
    run_until(lambda: window.get_visible_dialog() is None)
    assert dialog.waiting and saved().home_networks == []
    prompt.answered.set()
    run_until(lambda: not dialog.waiting)
    assert saved().home_networks == ([] if fails else ["Home"])
    assert toasts == (["Connection not saved: No space left on device"]
                      if fails else [])


def test_changes_made_while_the_keyring_prompts_are_saved_after(window, dialog,  # noqa: F811
                                                               prompt):
    page = dialog.connection_page
    dialog.form.home_networks.add("Home")
    prompt.ask()
    save(dialog)
    run_until(lambda: prompt.calls)
    dialog.form.home_networks.add("Cabin")
    assert page.bar.get_revealed() and not page.save_button.get_sensitive()
    dialog.close()
    answer(asked(window), "save")
    run_until(lambda: window.get_visible_dialog() is dialog)
    wait(0.3)
    assert page.keeping and saved().home_networks == []
    prompt.answered.set()
    run_until(lambda: window.get_visible_dialog() is None)
    assert saved().home_networks == ["Home", "Cabin"]


def test_two_saves_at_once_write_one_after_the_other(window, dialog, prompt):  # noqa: F811
    """Save in the question while the button's save still asks the server."""
    page, probe, go_on = dialog.connection_page, dialog.form.probe, threading.Event()
    asking = []

    def slow(http):
        def ask(url, timeout):
            asking.append(url)
            go_on.wait(10)
            return probe(http)(url, timeout)
        return ask
    dialog.form.probe = slow
    dialog.form.home_networks.add("Home")
    save(dialog)
    dialog.close()
    answer(asked(window), "save")
    run_until(lambda: len(asking) == 2)
    prompt.ask()
    go_on.set()
    run_until(lambda: prompt.calls)
    wait(0.5)
    assert page.keeping and len(prompt.calls) == 1
    prompt.answered.set()
    run_until(lambda: window.get_visible_dialog() is None)
    assert saved().home_networks == ["Home"]


def sign_in(window, page, demo):  # noqa: F811
    """The sign-in page after its button was tapped."""
    page.form.remote.set_text(demo.url)
    page.button.emit("clicked")
    run_until(lambda: isinstance(window.nav.get_visible_page(), setup.SignInPage))
    page = window.nav.get_visible_page()
    page.user.set_text("Robin")
    page.password.set_text(PASSWORD)
    page.button.emit("clicked")
    return page


def test_signing_in_waits_for_the_keyring_in_a_worker(start, demo, prompt, pki):  # noqa: F811
    window, page = start()  # noqa: F811
    choose(page.form, pki)
    prompt.ask()
    page = sign_in(window, page, demo)
    run_until(lambda: prompt.calls)
    wait(0.2)
    assert window.nav.get_visible_page() is page and window.main is None
    assert not page.button.get_sensitive() and not saved().signed_in
    prompt.answered.set()
    run_until(lambda: window.main is not None)
    account, conn = saved(), window.connection
    assert account.signed_in and account.certificate
    assert account.remote_url == demo.url
    assert conn.signed_in and conn.jellyfin.http.certificate is not None
    assert ("store", keyring.TOKEN) in prompt.calls
    prompt.strict = False
    assert keyring.lookup(keyring.TOKEN) == TOKEN
    run_until(lambda: conn.state == "remote")


def test_a_sign_in_that_cannot_be_kept_says_why(start, demo, pki, full):  # noqa: F811
    window, page = start()  # noqa: F811
    choose(page.form, pki)
    page = sign_in(window, page, demo)
    run_until(lambda: page.message.text)
    assert page.message.text == "Connection not saved: No space left on device"
    assert not page.password.has_css_class("error")
    assert not window.connection.signed_in and not saved().signed_in
    full.clear()
    page.button.emit("clicked")
    run_until(lambda: window.main is not None)
    assert saved().signed_in and saved().certificate


def test_a_sign_in_whose_account_cannot_be_written(start, demo, monkeypatch):  # noqa: F811
    window, page = start()  # noqa: F811

    def refuse(self, account):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(settings.Store, "save", refuse)
        page = sign_in(window, page, demo)
        run_until(lambda: page.message.text)
    assert page.button.get_sensitive() and not window.connection.signed_in
    page.button.emit("clicked")
    run_until(lambda: window.main is not None)
    assert saved().signed_in
