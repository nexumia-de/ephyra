"""What the keyring and the disk keep of the signed-in account: token,
client certificate and the cookies of a proxy's login. All of it blocks
while the keyring asks to be unlocked, so connection.py reads it in a
worker (docs/connection.md#the-start-and-sign-out). No GTK."""
import logging
from typing import Any, NamedTuple

from phosh_toolkit import tls
from phosh_toolkit.keyring import KeyringUnavailable

from ephyra import keyring, settings, stored_token

log = logging.getLogger("ephyra.stored_login")


class StoredLogin(NamedTuple):
    token: str = ""             # "": the keyring has none
    certificate: Any = None
    certificate_error: str | None = None
    cookies: dict = {}
    foreign_token: bool = False     # it has one, but of another account


def read(account, cookie_jar):
    """The StoredLogin of `account`, or None when the keyring could not be
    asked: whether someone is signed in is then unknown. Without its token
    nothing else is asked for, since every question may open the prompt
    again; the setup page reads the rest itself."""
    try:
        token = keyring.KEYRING.read(keyring.TOKEN)
    except KeyringUnavailable as e:
        log.warning("keyring: %s", e)
        return None
    if not token:
        return StoredLogin()
    if not stored_token.belongs(account, token):
        log.warning("the keyring has the token of another sign-in")
        return StoredLogin(foreign_token=True)
    return StoredLogin(token, *read_certificate(account.certificate),
                       cookie_jar.load())


def read_certificate(has_certificate):
    """(certificate, error text) of the saved client certificate."""
    if not has_certificate:
        return None, None
    try:
        return settings.certificates().load(), None
    except (OSError, tls.CertificateError) as e:
        log.warning("client certificate: %s", e)
        return None, str(e)
