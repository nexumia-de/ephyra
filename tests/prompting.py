"""A keyring that waits like one behind its unlock prompt and refuses the
main thread; the fixture `prompt` (conftest.py) puts it in place. And a
keyring that refuses to store or remove (`Secret`, fixture `secret`). Not
a real prompt, not a real libsecret."""
import threading

from phosh_toolkit.keyring import Keyring


class Prompt:
    """While `strict` the keyring refuses the main thread; elsewhere every
    call waits for `answered`, like one behind the unlock prompt."""

    def __init__(self):
        self.strict = False
        self.answered = threading.Event()
        self.answered.set()
        self.calls, self.refused = [], []

    def ask(self):
        """The next calls open the prompt."""
        self.strict = True
        self.answered.clear()

    def wait(self, call):
        if not self.strict:
            return
        self.calls.append(call)
        if threading.current_thread() is threading.main_thread():
            self.refused.append(call)
            raise AssertionError(f"{call} on the main thread")
        assert self.answered.wait(10)

    def install(self, monkeypatch):
        from ephyra import keyring

        def waiting(name):
            plain = getattr(Keyring, name)

            def call(keyring_, kind, *args):
                self.wait((name, kind))
                return plain(keyring_, kind, *args)
            return call
        for name in ("read", "store", "clear"):
            monkeypatch.setattr(Keyring, name, waiting(name))
        for name in ("store", "clear"):     # bound when the module was imported
            monkeypatch.setattr(keyring, name, getattr(keyring.KEYRING, name))


class Secret:
    """libsecret with a keyring that outlives the app, for the toolkit's own
    Keyring code. While `dismissed`, every call fails like one whose unlock
    prompt was dismissed (in the Flatpak); while `locked`, entries stay
    where they are without a prompt (Secret Service). `calls` has the
    names of the calls with their kind."""
    COLLECTION_DEFAULT = "default"

    class SearchFlags:
        ALL = 2

    class Entry:
        def get_attributes(self):
            return {"xdg:schema": "de.nexumia.Ephyra"}

    def __init__(self):
        self.stored, self.calls = {}, []
        self.dismissed = self.locked = False

    def install(self, monkeypatch):
        from ephyra import keyring
        monkeypatch.setattr(keyring.KEYRING, "_secret", lambda: self)
        monkeypatch.setattr(keyring.KEYRING, "_test_mode", lambda: False)
        monkeypatch.setattr(keyring.KEYRING, "answers", False,
                            raising=False)

    def _ask(self, call, attributes):
        self.calls.append((call, attributes["kind"]))
        if self.dismissed:
            raise RuntimeError("the prompt was dismissed")
        return attributes["kind"]

    def password_store_sync(self, _schema, attributes, _collection, _label,
                            value, _cancellable):
        kind = self._ask("store", attributes)
        if self.locked:
            raise RuntimeError("the keyring is locked")
        self.stored[kind] = value

    def password_lookup_sync(self, _schema, attributes, _cancellable):
        kind = self._ask("lookup", attributes)
        return None if self.locked else self.stored.get(kind)

    def password_search_sync(self, _schema, attributes, _flags, _cancellable):
        return [self.Entry()] if attributes["kind"] in self.stored else []

    def password_clear_sync(self, _schema, attributes, _cancellable):
        kind = self._ask("clear", attributes)
        return not self.locked and self.stored.pop(kind, None) is not None
