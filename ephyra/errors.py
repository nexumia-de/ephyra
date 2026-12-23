"""What a failed request says to the user: no addresses and no system
messages, those wait behind a Details button (docs/design.md, rule 8).
No GTK."""
from phosh_toolkit.http import PROXY_LOGIN

from ephyra.stream_health import is_connection_error

UNREACHABLE = "The server can\u2019t be reached"


def _unreachable(error):
    # A proxy that asks for its own login says what to do.
    return is_connection_error(error) and error.kind != PROXY_LOGIN


def message(error):
    return UNREACHABLE if _unreachable(error) else str(error)


def details(error):
    """The technical message when message() leaves it out, else ""."""
    return str(error) if _unreachable(error) else ""


def because(what, error):
    """"Can’t undo: the server can’t be reached"."""
    if _unreachable(error):
        return f"{what}: {UNREACHABLE[0].lower()}{UNREACHABLE[1:]}"
    return f"{what}: {error}"
