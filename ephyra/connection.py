"""The signed-in account and the route to the server: local address on a
home network, remote address elsewhere (docs/connection.md). The route
itself is phosh_toolkit.router.Router."""
import logging

from gi.repository import GObject
from phosh_toolkit import tasks, tls, upload_channel
from phosh_toolkit.proxy_login import CookieJar
from phosh_toolkit.http import NETWORK, HttpError
from phosh_toolkit.router import CONNECTING, OFFLINE, Router  # noqa: F401

from ephyra import keyring, settings
from ephyra.api import Jellyfin
from ephyra.stream_health import WatchedClient

log = logging.getLogger("ephyra.connection")
# What the connection form writes into an account.
FORM_FIELDS = ("remote_url", "local_url", "home_networks", "certificate",
               "certificate_hosts")


class Connection(Router):
    """state: "connecting", "local", "remote" or "offline"."""
    __gsignals__ = {
        # The server rejected the token: the UI shows the sign-in page.
        "signed-out": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, store=None, watch=True):
        super().__init__(watch=watch)
        self.store = store or settings.Store()
        self.account = self.store.load()
        self.jellyfin = Jellyfin(device_id=self.account.device_id)
        self.certificate_error = None
        # The last request for a stream failed because the server could
        # not be reached; set in the media proxy's threads.
        self.stream_lost = False
        if self.account.signed_in:
            self.jellyfin.token = keyring.lookup(keyring.TOKEN) or ""
            self.jellyfin.user_id = self.account.user_id
        self.load_certificate()
        # A reverse proxy's own login (docs/connection.md).
        self.proxy_cookies = CookieJar(keyring.KEYRING)
        self.jellyfin.http.cookies = self.proxy_cookies.load()

    # --- account -----------------------------------------------------

    @property
    def signed_in(self):
        return self.account.signed_in and bool(self.jellyfin.token)

    def load_certificate(self, done=None):
        """Read the saved certificate, whose password is in the keyring.
        With `done` in a worker, since the keyring's unlock prompt blocks,
        then done() on the main loop; until then the one before is used.
        Without it blocks: at the start, when there is no window yet."""
        file = settings.certificates() if self.account.certificate else None

        def loaded(result, error):
            self.jellyfin.http.certificate, self.certificate_error = \
                result or (None, str(error))
            if done is not None:
                done()
        if done is None:
            loaded(_read_certificate(file), None)
        else:
            tasks.run(_read_certificate, loaded, file)

    def save(self):
        self.store.save(self.account)

    def signed_in_as(self, result, info, done):
        """Store the answer of AuthenticateByName, its token in a worker
        (load_certificate()); then done(error), signed in when it is None."""
        other = self.account.server_id not in ("", info["Id"])

        def work():
            if other:
                upload_channel.Credentials(keyring.KEYRING).set("", "")
            keyring.store(keyring.TOKEN, result["AccessToken"])

        def stored(_result, error):
            if error is None:
                error = self._sign_in(result, info, other)
            done(error)
        tasks.run(work, stored)

    def _sign_in(self, result, info, other):
        """The error that kept the account from being saved, or None."""
        if other:
            # The upload folder belongs to the server before: videos meant
            # for this one, and its login, must not go there.
            self.account.upload_url, self.account.upload_libraries = "", {}
        self.account.server_id = info["Id"]
        self.account.server_name = info.get("ServerName", "")
        self.account.user_id = result["User"]["Id"]
        self.account.user_name = result["User"].get("Name", "")
        try:
            self.save()
        except OSError as e:
            self.account.user_id = ""
            return e
        self.jellyfin.token = result["AccessToken"]
        self.jellyfin.user_id = self.account.user_id
        return None

    def reconnect_as(self, account, done):
        """Take over what the connection form wrote into `account`, save it
        and look for the route again; done(error) once that began. After an
        error everything is as before."""
        before = {name: getattr(self.account, name) for name in FORM_FIELDS}
        self._take({name: getattr(account, name) for name in FORM_FIELDS})
        try:
            self.save()
        except OSError as e:
            self._take(before)
            done(e)
            return

        def loaded():
            self.jellyfin.base_url = ""
            self.resolve()
            done(None)
        self.load_certificate(loaded)

    def _take(self, values):
        for name, value in values.items():
            setattr(self.account, name, value)

    def sign_out(self, tell_server=True):
        if tell_server and self.jellyfin.token and self.jellyfin.base_url:
            tasks.run(self.jellyfin.sign_out)
        keyring.clear(keyring.TOKEN)
        self.jellyfin.token = ""
        self.account.user_id = ""
        self.account.recent_searches = []
        self.save()

    # --- Router ------------------------------------------------------

    def probe(self, url, timeout):
        return probe_with(self.jellyfin.http)(url, timeout)

    def addresses(self):
        a = self.account
        return a.remote_url, a.local_url, a.home_networks

    def server_id(self):
        return self.account.server_id

    def resolved(self, kind, url, info):
        self.jellyfin.base_url = url
        if info.get("ServerName") and info["ServerName"] != self.account.server_name:
            self.account.server_name = info["ServerName"]
            self.save()

    def unauthorized(self):
        # Requests made at the same time are refused one after another.
        if not self.signed_in:
            return
        self.sign_out(tell_server=False)
        self.emit("signed-out")

    def call(self, fn, done, *args):
        """Router.call, logged with EPHYRA_DEBUG (the UI test's log shows
        which answer did not arrive, #21)."""
        name = getattr(fn, "__qualname__", repr(fn))
        log.debug("call %s (route %s)", name, self.state)

        def logged(result, error):
            log.debug("answer %s%s", name, f": {error}" if error else "")
            done(result, error)
        super().call(fn, logged, *args)

    def forward(self, path):
        """The media proxy's upstream for a server path: the current route
        with the token as header (phosh_toolkit.proxy)."""
        if not self.jellyfin.base_url:
            raise HttpError(NETWORK, "Not connected")
        return (WatchedClient(self.jellyfin.http, self._stream_answered),
                self.jellyfin.base_url + path,
                {"Authorization": self.jellyfin.authorization()})

    def _stream_answered(self, lost):
        self.stream_lost = lost


def _read_certificate(file):
    """(certificate, error text) of a CertificateFile or None; blocks on
    the keyring."""
    if file is None:
        return None, None
    try:
        return file.load(), None
    except (OSError, tls.CertificateError) as e:
        log.warning("client certificate: %s", e)
        return None, str(e)


def probe_through(http, url, timeout):
    """The probe in the form phosh_toolkit.proxy_login wants."""
    return probe_with(http)(url, timeout)


def probe_with(http):
    """Ask /System/Info/Public (no token needed) through `http`."""
    def probe(url, timeout):
        info = Jellyfin(http=http).public_info(url, timeout=timeout)
        return info["Id"], info
    return probe


def sign_in(connection, url, user, password, done, keep=None):
    """Authenticate at `url`; done(result, error) with result
    (auth answer, server info).

    keep(then) is called once the server accepted the password and stores
    what else belongs to the account, then calls then(error). After an
    error the account is not signed in."""
    jellyfin = Jellyfin(http=connection.jellyfin.http,
                        device_id=connection.account.device_id)

    def work():
        info = jellyfin.public_info(url)
        jellyfin.base_url = url
        return jellyfin.authenticate(user, password), info

    def finished(result, error):
        if error is not None:
            done(None, error)
        elif keep is None:
            kept(result, None)
        else:
            keep(lambda error: kept(result, error))

    def kept(result, error):
        if error is not None:
            done(None, error)
            return
        connection.jellyfin.base_url = url
        connection.base_url = url
        connection.signed_in_as(*result, lambda error: done(
            result if error is None else None, error))

    tasks.run(work, finished)
