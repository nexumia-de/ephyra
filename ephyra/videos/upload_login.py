"""The login of the upload folder as uploads.py uses it: read from the
keyring in a worker, since the keyring's unlock prompt would freeze the
window (docs/uploads.md#the-login). No GTK."""
from phosh_toolkit import tasks

from ephyra.videos import upload_keyring


class UploadLogin:
    """The login for the upload address of `account`. `changed()` is called
    on the main loop when a read() has arrived, unless a newer one is on its
    way: that one counts."""

    def __init__(self, account, changed):
        self._account = account
        self.user = self.password = ""
        self._changed = changed
        self._closed = False
        self._reading = None
        # Only now: later the preferences may just be storing another one.
        self._ask(tidy=True)

    def read(self):
        """Ask the keyring again, after an earlier question."""
        self._ask(tidy=False)

    def _ask(self, tidy):
        self._reading = tasks.Answer(
            upload_keyring.find, self._on_read,
            upload_keyring.of(self._account), self._account, tidy,
            after=self._reading)

    @property
    def known(self):
        """Whether user and password are what the keyring has now."""
        return self._reading.arrived

    def _on_read(self, login, _error):
        if self._closed or not self.known:
            return
        self.user, self.password = login or ("", "")
        self._changed()

    def then(self, callback):
        """Call back once the login is known: at once when it is, not at
        all after close()."""
        if self._closed:
            return
        if self.known:
            callback()
        else:
            self._reading.then(lambda: self.then(callback))

    def close(self):
        self._closed = True
