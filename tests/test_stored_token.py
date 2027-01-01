"""A keyring that refuses to store or to remove the access token (#188): a
token goes only to the server and user it was stored for, and one that
stayed is removed later. What this does not show: a real keyring; the
stand-in (prompting.Secret) takes the place of libsecret."""
import json

import pytest
from phosh_toolkit import router

from conftest import connected, run_until
from ephyra import keyring, settings



@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)


def start():
    """The app's next start: what was only in memory is gone."""
    keyring.KEYRING.forget_memory()
    return connected(settings.Store())


def sign_in(conn, token, user="robin", server="home"):
    done = []
    conn.signed_in_as({"AccessToken": token, "User": {"Id": user}},
                      {"Id": server}, done.append)
    run_until(lambda: done)
    return done[0]


def settled(conn):
    run_until(lambda: conn._stored_token._work.arrived)


def account():
    return settings.Store().load()


@pytest.fixture
def conn(secret):
    """Signed in, with the token "old" in the keyring."""
    conn = start()
    assert sign_in(conn, "old") is None
    assert secret.stored == {keyring.TOKEN: "old"}
    return conn


@pytest.fixture
def released(conn):
    """The same as version 0.8.0 left it: nothing about the token."""
    path = settings.Store().path
    data = json.loads(path.read_text())
    for name in ("token_digest", "token_left"):
        del data["account"][name]
    path.write_text(json.dumps(data))


def test_the_next_start_uses_the_token(conn):
    again = start()
    assert again.signed_in and again.jellyfin.token == "old"


def test_the_account_file_does_not_have_the_token(conn):
    sign_in(conn, "a-long-token")
    assert "a-long-token" not in settings.Store().path.read_text()


@pytest.mark.parametrize("user, server", [
    ("robin", "other"), ("kim", "home"), ("kim", "other")])
@pytest.mark.parametrize("how", ["dismissed", "locked"])
def test_an_old_token_is_not_used_for_a_new_account(conn, secret, user, server, how):
    setattr(secret, how, True)
    assert sign_in(conn, "new", user, server) is None
    assert conn.signed_in and conn.jellyfin.token == "new"     # until it quits
    assert secret.stored[keyring.TOKEN] == "old"
    setattr(secret, how, False)
    again = start()
    assert not again.signed_in and again.jellyfin.token == ""
    assert not again.keyring_failed         # the setup page, not Try Again
    settled(again)
    assert keyring.TOKEN not in secret.stored


def test_an_old_token_that_stays_is_refused_at_every_start(conn, secret):
    """The keyring answers, but does not let it go; the account is saved
    for another reason meanwhile."""
    secret.dismissed = True
    sign_in(conn, "new", "kim")
    secret.dismissed = False
    clear, secret.password_clear_sync = secret.password_clear_sync, lambda *_: False
    for _ in range(2):
        again = start()
        settled(again)
        again.save()
        assert not again.signed_in and secret.stored == {keyring.TOKEN: "old"}
    secret.password_clear_sync = clear
    settled(start())
    assert secret.stored == {}


def test_a_token_of_a_released_version_still_works(released, secret):
    again = start()
    assert again.signed_in and again.jellyfin.token == "old"
    # From now on it is this account's alone.
    secret.stored[keyring.TOKEN] = "another"
    assert not start().signed_in


def test_a_released_version_s_token_is_not_used_for_a_new_account(released, secret):
    """Its first sign-in with this version is the refused one."""
    conn = start()
    secret.dismissed = True
    sign_in(conn, "new", "kim")
    secret.dismissed = False
    assert not start().signed_in


def test_a_released_version_s_account_survives_a_full_disk(released, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(settings.Store, "save", full)
    assert start().signed_in


def test_a_sign_in_that_was_not_saved_leaves_no_token(conn, secret, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(settings.Store, "save", full)
        assert isinstance(sign_in(conn, "new", "kim"), OSError)
        settled(conn)
    assert secret.stored == {}
    assert not start().signed_in


# --- Sign Out ----------------------------------------------------------------

def test_sign_out_removes_the_token(conn, secret):
    conn.sign_out()
    assert account().token_left     # should the app end before the answer
    settled(conn)
    assert secret.stored == {} and not account().token_left


@pytest.fixture(params=["dismissed", "locked"])
def left(request, conn, secret):
    """Signed out while the keyring refused, which it no longer does."""
    setattr(secret, request.param, True)
    conn.sign_out()
    settled(conn)
    assert secret.stored == {keyring.TOKEN: "old"} and account().token_left
    setattr(secret, request.param, False)
    secret.calls.clear()


def test_a_token_that_stayed_is_removed_once_the_keyring_answers(left, secret):
    conn = start()
    conn.forget_left_token()
    assert not conn.signed_in and secret.calls == []    # no prompt for this
    keyring.lookup("certificate-password")
    conn.forget_left_token()
    settled(conn)
    assert secret.stored == {} and not account().token_left


def test_no_prompt_after_a_dismissed_one(left, secret):
    conn = start()
    secret.dismissed = True
    keyring.lookup("certificate-password")
    secret.calls.clear()
    conn.forget_left_token()
    assert secret.calls == [] and account().token_left


def test_what_is_in_memory_does_not_tell_that_the_keyring_answers(left, secret):
    conn = start()
    secret.dismissed = True
    keyring.store("certificate-password", "x")
    assert keyring.lookup("certificate-password") == "x"
    secret.calls.clear()
    conn.forget_left_token()
    assert secret.calls == []


def test_the_next_sign_in_replaces_a_token_that_stayed(left, secret):
    conn = start()
    keyring.lookup("certificate-password")
    sign_in(conn, "new", "kim")
    conn.forget_left_token()        # late: it has to leave the new one
    settled(conn)
    assert secret.stored == {keyring.TOKEN: "new"} and not account().token_left
    assert start().jellyfin.token == "new"


def test_a_token_that_stayed_is_not_used_after_a_refused_sign_in(left, secret):
    conn = start()
    secret.dismissed = True
    sign_in(conn, "new", "kim")
    secret.dismissed = False
    again = start()
    settled(again)
    assert not again.signed_in and secret.stored == {}
