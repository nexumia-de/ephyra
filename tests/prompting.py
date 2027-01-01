"""A keyring that waits like one behind its unlock prompt and refuses the
main thread; the fixture `prompt` (conftest.py) puts it in place. Not a
real prompt."""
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
