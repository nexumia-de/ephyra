"""What Ephyra adds to the toolkit's upload login, which is only for the
address it was stored for (docs/uploads.md#the-login-and-its-address): no
prompt without an address, and one left for another address is removed.
No GTK."""
import logging

from phosh_toolkit import upload_channel
from phosh_toolkit.keyring import KeyringUnavailable

from ephyra import keyring

log = logging.getLogger("ephyra.upload_keyring")

# One entry per save whose login may be in the keyring while the account
# does not have its address yet: from save_begins() to save_ended().
_saving = []


def save_begins():
    """Before the login of another folder is stored. On the main loop, as
    save_ended()."""
    _saving.append(True)


def save_ended():
    """It is stored, or was not, and the account has its address."""
    _saving.pop()


def of(account):
    """The login for the upload address `account` has now."""
    return upload_channel.Credentials.of(keyring.KEYRING, account)


def find(login, account, tidy):
    """In a worker: the (user, password) of `login`, made by of(account).
    With `tidy` a login of another address is removed; the keyring has just
    answered then, so this does not open its prompt. Without an address
    there is only something to remove, not worth a prompt of its own."""
    if not login.address and not (tidy and keyring.KEYRING.answers):
        return "", ""
    try:
        return login.read()
    except upload_channel.OtherAddress:
        if tidy:
            keyring.KEYRING.clear_if(upload_channel.KIND, lambda: _left(account))
    except KeyringUnavailable as e:
        log.warning("keyring: %s", e)
    return "", ""


def _left(account):
    """Whether the login is not for the address `account` has by now: while
    find() waited for the unlock prompt another may have been saved."""
    # One that is only in memory says nothing about the keyring.
    if _saving or keyring.KEYRING.session_only(upload_channel.KIND):
        return False
    try:
        of(account).read()
    except upload_channel.OtherAddress:
        log.info("removing the login of another upload folder")
        return True
    except KeyringUnavailable as e:
        log.warning("keyring: %s", e)
    return False
