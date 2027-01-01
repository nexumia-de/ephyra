"""The upload folder's login in the keyring, next to the address it was
stored for (docs/uploads.md#the-login-and-its-address). A keyring whose
unlock prompt was dismissed keeps the login it had, which must not go to
another address. No GTK."""
import json
import logging

from phosh_toolkit import upload_channel
from phosh_toolkit.keyring import KeyringUnavailable

from ephyra import keyring

log = logging.getLogger("ephyra.upload_keyring")


class AddressedKeyring:
    """The keyring for upload_channel.Credentials: it gives only a login
    that belongs to the upload address `account` has now, and stores one
    with the first address in `addresses`.

    `foreign`: the last read() found a login of another address."""

    def __init__(self, account):
        self.address = account.upload_url
        self._needs_address = account.upload_login_addressed
        # Of the stores to come, in their order; up to the caller.
        self.addresses = []
        self.foreign = False

    def read(self, kind):
        text = keyring.KEYRING.read(kind)
        self.foreign = text is not None and not self._belongs(text)
        return None if self.foreign else text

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
        keyring.KEYRING.store(kind, json.dumps(
            {**json.loads(text), "address": self.addresses[0]}))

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
        login = upload_channel.Credentials(stored).read()
    except KeyringUnavailable as e:
        log.warning("keyring: %s", e)
        return "", ""
    # One that is only in memory says nothing about the keyring.
    if tidy and stored.foreign and not keyring.KEYRING.session_only(upload_channel.KIND):
        log.info("removing the login of another upload folder")
        stored.clear(upload_channel.KIND)
    return login
