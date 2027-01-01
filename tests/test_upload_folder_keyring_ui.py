"""The upload folder's page in the preferences with a keyring that has to
be unlocked first (#181): the window never waits for it, a login that
arrives late is no unsaved change, and what was typed is saved once the
keyring has answered. Needs a display. What this does not show: a real
keyring's prompt (prompting.py only waits like one). Then one that refuses
(#189): what the next start sends to the new address."""
import json
import os
import threading

import pytest

from conftest import run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

from phosh_toolkit import upload_channel  # noqa: E402
from phosh_toolkit.http import basic_auth  # noqa: E402

from ephyra import keyring, settings  # noqa: E402
from ephyra.demo import TOKEN  # noqa: E402
from ephyra.preferences import PreferencesDialog  # noqa: E402
from ephyra.videos import upload_keyring  # noqa: E402
from ephyra.videos.uploads import Uploads  # noqa: E402
from test_preferences_ui import answer, asked, saved, wait, window  # noqa: E402,F401

LOGIN = ("me", "secret")
STORE = ("store", upload_channel.KIND)


@pytest.fixture
def folder(window, webdav):  # noqa: F811
    """The address of the upload folder that is set up, with a login."""
    account = window.connection.account
    account.upload_url = webdav.url
    window.connection.save()
    upload_channel.Credentials(keyring.KEYRING).set(*LOGIN)
    window.offline.uploads.configure()
    run_until(lambda: window.offline.uploads.uploader.send._auth)
    return webdav.url


def open_dialog(window):  # noqa: F811
    dialog = PreferencesDialog(window)
    dialog.show_uploads()
    dialog.present(window)
    run_until(dialog.upload_folder.form.address.get_mapped)
    wait(0.5)
    return dialog


def closed(window):  # noqa: F811
    return window.get_visible_dialog() is None


def login(prompt):
    prompt.strict = False
    return upload_channel.Credentials(keyring.KEYRING).get()


@pytest.mark.parametrize("late", (False, True))
def test_a_saved_login_is_no_unsaved_change(window, folder, prompt, late):  # noqa: F811
    prompt.strict = True
    if late:
        prompt.ask()
    dialog = open_dialog(window)
    form = dialog.upload_folder.form
    if late:
        assert form.user.get_text() == "" and dialog.get_can_close()
        prompt.answered.set()
    run_until(lambda: form.reading.arrived)
    assert (form.user.get_text(), form.password.get_text()) == LOGIN
    assert not dialog.upload_folder.unsaved and dialog.get_can_close()
    dialog.close()
    run_until(lambda: closed(window))
    assert STORE not in prompt.calls and login(prompt) == LOGIN


def test_closing_before_the_login_arrives_asks_nothing(window, folder, prompt, capfd):  # noqa: F811
    prompt.ask()
    dialog = open_dialog(window)
    dialog.close()
    run_until(lambda: closed(window))
    prompt.answered.set()
    wait(0.5)
    assert closed(window) and saved().upload_url == folder
    assert login(prompt) == LOGIN and "Traceback" not in capfd.readouterr().err


def test_leaving_the_page_saves_once_the_keyring_has_answered(window, folder, prompt):  # noqa: F811
    dialog = open_dialog(window)
    page, form = dialog.upload_folder, dialog.upload_folder.form
    run_until(lambda: form.reading.arrived)
    prompt.ask()
    form.address.set_text(folder + "/movies")
    form.password.set_text("new")
    dialog.pop_subpage()
    run_until(lambda: prompt.calls)
    # Other preferences save the account meanwhile: nothing is half saved.
    window.connection.save()
    assert page.unsaved and page.keeping and not dialog.get_can_close()
    assert saved().upload_url == folder == page.row.get_subtitle()
    # A second save in between writes nothing a second time.
    assert page.save()
    wait(0.2)
    prompt.answered.set()
    run_until(lambda: not page.keeping)
    wait(0.2)
    assert prompt.calls.count(STORE) == 1
    assert saved().upload_url == folder + "/movies" == page.row.get_subtitle()
    assert not page.unsaved and dialog.get_can_close()
    send = window.offline.uploads.uploader.send
    assert send.url == folder + "/movies/"
    assert login(prompt) == ("me", "new")
    dialog.close()
    run_until(lambda: closed(window))


def test_closing_saves_once_the_keyring_has_answered(window, folder, prompt):  # noqa: F811
    """The address is typed before the saved login is even read: it stays."""
    prompt.ask()
    dialog = open_dialog(window)
    dialog.upload_folder.form.address.set_text(folder + "/movies")
    dialog.close()      # without a question
    run_until(lambda: closed(window))
    assert dialog.waiting and saved().upload_url == folder
    prompt.answered.set()
    run_until(lambda: not dialog.waiting)
    assert saved().upload_url == folder + "/movies"
    run_until(lambda: window.offline.uploads.uploader.send.url == folder + "/movies/")
    assert login(prompt) == LOGIN


@pytest.mark.parametrize("last", ("/shows", ""), ids=("another", "back"))
def test_the_last_of_two_saves_wins(window, folder, prompt, last):  # noqa: F811
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    prompt.ask()
    page.form.address.set_text(folder + "/movies")
    page.form.user.set_text("other")
    assert page.save()
    run_until(lambda: prompt.calls)
    page.form.address.set_text(folder + last)
    page.form.user.set_text("me")
    dialog.close()
    run_until(lambda: closed(window))
    prompt.answered.set()
    run_until(lambda: not dialog.waiting)
    assert saved().upload_url == folder + last and login(prompt) == LOGIN
    run_until(lambda: window.offline.uploads.uploader.send.url == folder + last + "/")


@pytest.mark.parametrize("close", (False, True))
def test_an_account_that_cannot_be_written_says_why(window, folder, prompt,  # noqa: F811
                                                    monkeypatch, close):
    def refuse(self, account):
        raise OSError(28, "No space left on device")
    toasts = []
    monkeypatch.setattr(window, "toast", toasts.append)
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    with monkeypatch.context() as patch:
        patch.setattr(settings.Store, "save", refuse)
        prompt.ask()
        page.form.address.set_text(folder + "/movies")
        if close:
            dialog.close()
            run_until(lambda: closed(window))
        else:
            page.save()
        prompt.answered.set()
        run_until(lambda: not page.keeping)
    text = "Upload folder not saved: No space left on device"
    if close:
        assert toasts == [text]
    else:
        assert page.form.message.text == text and not toasts
        assert page.row.get_subtitle() == "Not saved: No space left on device"
        dialog.close()
        run_until(lambda: closed(window))
    # Uploads use it all the same, and the next change of a setting saves it.
    window.connection.save()
    assert saved().upload_url == folder + "/movies"


def test_another_server_does_not_get_a_folder_saved_late(window, folder, prompt):  # noqa: F811
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    prompt.ask()
    page.form.address.set_text(folder + "/movies")
    dialog.close()
    run_until(lambda: closed(window))
    account = window.connection.account
    account.server_id, account.upload_url = "another", ""
    prompt.answered.set()
    run_until(lambda: not page.keeping)
    assert account.upload_url == ""
    account.server_id = ""


def test_a_wrong_address_is_refused_while_the_keyring_prompts(window, folder, prompt):  # noqa: F811
    prompt.ask()
    dialog = open_dialog(window)
    dialog.upload_folder.form.address.set_text("ftp://nowhere")
    dialog.close()
    alert = asked(window)
    prompt.answered.set()
    run_until(lambda: dialog.upload_folder.form.reading.arrived)
    answer(alert, "discard")
    run_until(lambda: closed(window))
    assert saved().upload_url == folder and login(prompt) == LOGIN


# --- a keyring that refuses to store or to remove (#189) ----------------------

OLD = json.dumps({"user": "me", "password": "secret"})


@pytest.fixture
def released(window, webdav, secret):  # noqa: F811
    """The address of a folder set up by version 0.8.0, whose login does
    not name it."""
    window.connection.account.upload_url = webdav.url
    window.connection.save()
    secret.stored[upload_channel.KIND] = OLD
    window.offline.uploads.configure()
    run_until(lambda: window.offline.uploads.uploader.send._auth)
    return webdav.url


def change(window, **texts):  # noqa: F811
    """Type into the page and leave it, until it is saved."""
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    for name, text in texts.items():
        getattr(page.form, name).set_text(text)
    dialog.close()
    run_until(lambda: closed(window) and not page.keeping)
    run_until(lambda: window.offline.uploads.login_known)


def next_start(window):  # noqa: F811
    """(address, Authorization header) of the uploads at the next start."""
    keyring.KEYRING.forget_memory()
    conn = window.connection
    conn.account = settings.Store().load()
    uploads = Uploads(conn, window.offline.videos)
    run_until(lambda: uploads.login_known)
    send = uploads.uploader.send
    uploads.close()
    return send.url, send._auth


def test_a_login_of_a_released_version_still_works(window, released, secret):  # noqa: F811
    assert next_start(window) == (released + "/", basic_auth(*LOGIN))
    assert secret.stored == {upload_channel.KIND: OLD}


def test_a_login_works_at_the_next_start_with_its_address(window, released, secret):  # noqa: F811
    change(window, address=released + "/movies", password="new")
    assert next_start(window) == (released + "/movies/", basic_auth("me", "new"))
    # A version before this one still reads it.
    assert upload_channel.Credentials(keyring.KEYRING).get() == ("me", "new")


@pytest.mark.parametrize("how", ("dismissed", "locked"))
@pytest.mark.parametrize("login", ({"user": "you", "password": "new"},
                                   {"user": "", "password": ""}), ids=("login", "none"))
@pytest.mark.parametrize("named", (False, True))
def test_an_old_login_is_not_sent_to_a_new_address(window, released, secret,  # noqa: F811
                                                   how, login, named):
    if named:       # the old one is of this version
        change(window, password="other")
    old = dict(secret.stored)
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    setattr(secret, how, True)
    page.form.address.set_text(released + "/movies")
    page.form.user.set_text(login["user"])
    page.form.password.set_text(login["password"])
    dialog.close()
    run_until(lambda: closed(window) and not page.keeping)
    uploads = window.offline.uploads
    run_until(lambda: uploads.login_known)
    # The new one is used until the app quits.
    assert uploads.uploader.send._auth == (
        basic_auth("you", "new") if login["user"] else "")
    assert secret.stored == old
    setattr(secret, how, False)
    assert next_start(window) == (released + "/movies/", "")
    assert secret.stored == {}


def test_a_new_password_the_keyring_refused_leaves_the_old_one(window, released, secret):  # noqa: F811
    """The address is the same, so the old login is its own."""
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    secret.dismissed = True
    page.form.password.set_text("new")
    dialog.close()
    run_until(lambda: closed(window) and not page.keeping)
    secret.dismissed = False
    assert next_start(window) == (released + "/", basic_auth(*LOGIN))


def test_an_unread_login_does_not_follow_the_address(window, released, secret):  # noqa: F811
    secret.dismissed = True
    change(window, address=released + "/movies")
    secret.dismissed = False
    assert next_start(window) == (released + "/movies/", "")


def test_an_account_not_saved_does_not_get_the_new_login(window, released, secret,  # noqa: F811
                                                         monkeypatch):
    def refuse(self, account):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(settings.Store, "save", refuse)
        change(window, address=released + "/movies", user="you", password="new")
    assert next_start(window) == (released + "/", "")


def test_the_login_of_uploads_turned_off_is_removed_later(window, released, secret):  # noqa: F811
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    secret.dismissed = True
    page.form.address.set_text("")
    secret.calls.clear()
    dialog.close()
    run_until(lambda: closed(window) and not page.keeping)
    run_until(lambda: window.offline.uploads.login_known)
    # Refused once, and not asked again just for that: here or at a start
    # where the keyring has not answered anything else.
    assert secret.calls == [("clear", upload_channel.KIND)]
    next_start(window)
    assert secret.calls == [("clear", upload_channel.KIND)]
    secret.dismissed = False
    keyring.lookup(keyring.TOKEN)
    assert next_start(window) == ("/", "")
    assert secret.stored == {}


def test_another_server_s_folder_does_not_get_the_login_left(window, released, secret):  # noqa: F811
    conn, done = window.connection, []
    secret.dismissed = True
    conn.signed_in_as({"AccessToken": TOKEN, "User": {"Id": "kim"}},
                      {"Id": "another"}, done.append)
    run_until(lambda: done)
    assert conn.account.upload_url == "" and secret.stored == {upload_channel.KIND: OLD}
    change(window, address=released + "/shows")
    secret.dismissed = False
    assert next_start(window) == (released + "/shows/", "")
    assert secret.stored == {}


# --- a login that is just being saved (#189) ----------------------------------

@pytest.fixture
def saving(window, released, secret, monkeypatch):  # noqa: F811
    """Saves another folder with its login and holds the answer back: the
    keyring has the login, the account still the address before. Gives
    (the new address, a function that lets the answer arrive)."""
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    answers, apply = [], page.form.apply
    monkeypatch.setattr(page.form, "apply", lambda account, done: apply(
        account, lambda error: answers.append(lambda: done(error))))
    page.form.address.set_text(released + "/movies")
    page.form.password.set_text("new")
    dialog.close()
    run_until(lambda: closed(window) and answers)
    assert window.connection.account.upload_url == released

    def arrive():
        answers.pop()()
        assert not page.keeping
        run_until(lambda: window.offline.uploads.login_known)
    return released + "/movies", arrive


def test_uploads_that_start_meanwhile_leave_the_new_login(window, saving, secret):  # noqa: F811
    """After a sign-in, say: then the page of before may still be saving."""
    address, arrive = saving
    uploads = Uploads(window.connection, window.offline.videos)
    run_until(lambda: uploads.login_known)
    assert uploads.uploader.send._auth == ""    # not for the address before
    uploads.close()
    arrive()
    assert window.offline.uploads.uploader.send._auth == basic_auth("me", "new")
    assert next_start(window) == (address + "/", basic_auth("me", "new"))


def test_a_login_saved_while_the_start_waited_stays(window, released, secret):  # noqa: F811
    """The start asked for the address before, and hears of the new login."""
    account = window.connection.account
    stored = upload_keyring.of(account)
    change(window, address=released + "/movies", password="new")
    assert upload_keyring.find(stored, account, tidy=True) == ("", "")
    assert next_start(window) == (released + "/movies/", basic_auth("me", "new"))


def test_a_login_stored_during_the_removal_stays(window, released, secret,  # noqa: F811
                                                 monkeypatch):
    """The start has seen that the login left is for another address and is
    about to remove it when the page stores the new one."""
    account, new = window.connection.account, released + "/movies"
    account.set_upload_url(new)     # OLD is left for the address before
    store = threading.Thread(target=lambda: upload_keyring.of(account).set("you", "new"))
    clear = secret.password_clear_sync

    def clear_late(*args):
        store.start()
        store.join(0.5)     # time to store, were it not made to wait
        return clear(*args)
    monkeypatch.setattr(secret, "password_clear_sync", clear_late)
    assert upload_keyring.find(upload_keyring.of(account), account, tidy=True) == ("", "")
    store.join(10)
    assert json.loads(secret.stored[upload_channel.KIND]) == {
        "user": "you", "password": "new", "address": new}


def test_a_page_opened_meanwhile_does_not_remove_the_new_login(window, saving, secret):  # noqa: F811
    address, arrive = saving
    dialog = open_dialog(window)
    page = dialog.upload_folder
    run_until(lambda: page.form.reading.arrived)
    assert page.form.user.get_text() == ""      # not for the address before
    arrive()
    page.form.address.set_text(address)
    dialog.close()
    run_until(lambda: closed(window) and not page.keeping)
    assert next_start(window) == (address + "/", basic_auth("me", "new"))
