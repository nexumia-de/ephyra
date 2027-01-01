"""The upload folder's login in the keyring, next to the address it was
stored for (docs/uploads.md#the-login-and-its-address). A keyring whose
unlock prompt was dismissed keeps the login it had, which must not go to
another address. No GTK."""
import json
import logging
import threading

from phosh_toolkit import upload_channel
from phosh_toolkit.keyring import KeyringUnavailable

from ephyra import keyring

log = logging.getLogger("ephyra.upload_keyring")

# The AddressedKeyrings that store a login whose address the account does
# not have yet: one entry per expect(), until its kept().
_expecting = []
# No login is stored between the look at the one in the keyring and its
# removal (_remove_left()).
_changing = threading.Lock()


class ForeignLogin(KeyringUnavailable):
    """The keyring has the login of another upload address. Not the same as
    none: a form that took it for that would remove it, and it may be the
    one that is just being saved."""


class AddressedKeyring:
    """The keyring for upload_channel.Credentials: it gives only a login
    that belongs to the upload address `account` has now, and stores one
    with the address of the first expect() that is not kept() yet."""

    def __init__(self, account):
        self.account = account
        self.address = account.upload_url
        self._needs_address = account.upload_login_addressed
        self._addresses = []

    def expect(self, address):
        """A login for `address` is stored next, after those expected
        before. On the main loop, as kept()."""
        self._addresses.append(address)
        _expecting.append(self)

    def kept(self):
        """The first expected login is stored, or was not, and the account
        has its address."""
        self._addresses.pop(0)
        _expecting.remove(self)

    def read(self, kind):
        text = keyring.KEYRING.read(kind)
        if text is not None and not self._belongs(text):
            raise ForeignLogin("the login is for another upload address")
        return text

    def _belongs(self, text):
        if not self.address:
            return False
        try:
            address = json.loads(text).get("address")
        except (ValueError, AttributeError):
            return False
        if address is None:     # stored by version 0.8.0 or older
            return not self._needs_address
        return address == self.address

    def store(self, kind, text):
        text = json.dumps({**json.loads(text), "address": self._addresses[0]})
        with _changing:
            keyring.KEYRING.store(kind, text)

    def clear(self, kind):
        return keyring.KEYRING.clear(kind)


def find(stored, tidy):
    """In a worker: the (user, password) of `stored`, an AddressedKeyring.
    With `tidy` a login of another address is removed; the keyring has just
    answered then, so this does not open its prompt. Without an address
    there is only something to remove, not worth a prompt of its own."""
    if not stored.address and not (tidy and keyring.KEYRING.answers):
        return "", ""
    try:
        return upload_channel.Credentials(stored).read()
    except ForeignLogin:
        if tidy:
            _remove_left(stored.account)
    except KeyringUnavailable as e:
        log.warning("keyring: %s", e)
    return "", ""


def _remove_left(account):
    """Remove the login if it is not for the address `account` has by now:
    while find() waited for the unlock prompt another may have been saved."""
    with _changing:
        # One that is only in memory says nothing about the keyring.
        if _expecting or keyring.KEYRING.session_only(upload_channel.KIND):
            return
        try:
            AddressedKeyring(account).read(upload_channel.KIND)
        except ForeignLogin:
            log.info("removing the login of another upload folder")
            keyring.KEYRING.clear(upload_channel.KIND)
        except KeyringUnavailable as e:
            log.warning("keyring: %s", e)
