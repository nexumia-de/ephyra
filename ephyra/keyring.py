"""Access token, certificate password and upload login in the keyring
(phosh_toolkit keyring: libsecret, in the Flatpak through the Secret
portal).
EPHYRA_KEYRING=memory keeps them in memory only, for tests and
screenshots."""
import threading

from phosh_toolkit import upload_channel
from phosh_toolkit.keyring import CERTIFICATE_PASSWORD, Keyring, KeyringUnavailable

TOKEN = "token"


class AnsweringKeyring(Keyring):
    """`answers`: whether the keyring answered the last question. Then it is
    unlocked (or refuses without a prompt), and another call does not open
    the prompt just for itself."""
    answers = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Nothing is stored between the look and the removal of clear_if().
        self._changing = threading.Lock()

    def read(self, kind):
        from_memory = self.session_only(kind)
        try:
            value = super().read(kind)
        except KeyringUnavailable:
            self.answers = False
            raise
        if not from_memory:     # that says nothing about the keyring
            self.answers = True
        return value

    def store(self, kind, value):
        with self._changing:
            super().store(kind, value)
            self.answers = not self.session_only(kind)

    def clear(self, kind):
        self.answers = super().clear(kind)
        return self.answers

    def clear_if(self, kind, unwanted):
        """clear() if unwanted(), which looks at the secret, says so. What
        another worker stores meanwhile is not removed: it waits. In a
        worker; unwanted() must not store."""
        with self._changing:
            if unwanted():
                self.clear(kind)


KEYRING = AnsweringKeyring(
    "de.nexumia.Ephyra",
    {TOKEN: "Ephyra access token",
     CERTIFICATE_PASSWORD: "Ephyra client certificate password",
     upload_channel.KIND: f"Ephyra {upload_channel.LABEL}"},
    memory_env="EPHYRA_KEYRING")
store = KEYRING.store
lookup = KEYRING.lookup
clear = KEYRING.clear
