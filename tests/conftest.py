"""Shared fixtures: a demo Jellyfin server, optionally behind mutual TLS
with certificates made by openssl for each test session
(phosh_toolkit.testing)."""
import contextlib
import os
import sys
from pathlib import Path

import pytest

# The shared package. PYTHONPATH names the commit the Flatpak manifest pins
# (CI) and comes first; the sibling checkout is only the fallback.
sys.path.append(str(Path(__file__).resolve().parents[2] / "phosh-toolkit" / "lib"))
os.environ["EPHYRA_KEYRING"] = "memory"

from gi.repository import Gio, GLib  # noqa: E402
from phosh_toolkit.testing import P12_PASSWORD, make_pki, run_until  # noqa: E402,F401

from ephyra.demo import DemoServer  # noqa: E402

DEMO = Path(__file__).resolve().parent / "data" / "demo"


@contextlib.contextmanager
def owning_main_context():
    """The main thread owns the default main context, as it does in the
    app's Gtk.Application.run(). While nobody owns it,
    g_main_context_invoke() from a GStreamer thread runs the callback on
    that thread, and gtk4paintablesink aborts ("Value accessed from
    different thread than where it was created"); holding it only inside
    run_until() left the test code between two calls unprotected. Only
    around media playback (2026-11-04)."""
    context = GLib.MainContext.default()
    context.acquire()
    try:
        yield context
    finally:
        context.release()


@pytest.fixture
def main_context():
    with owning_main_context() as context:
        yield context


@pytest.fixture(autouse=True)
def xdg(tmp_path, monkeypatch):
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    from ephyra import keyring
    keyring.KEYRING.forget_memory()


@pytest.fixture
def demo():
    server = DemoServer(DEMO).start()
    yield server
    server.stop()


@pytest.fixture
def prompt(monkeypatch):
    """The keyring as one that may have to be unlocked first."""
    from prompting import Prompt
    found = Prompt()
    found.install(monkeypatch)
    yield found
    found.answered.set()
    assert not found.refused


@pytest.fixture
def secret(monkeypatch):
    """The real keyring code over a libsecret that can refuse."""
    from prompting import Secret
    found = Secret()
    found.install(monkeypatch)
    return found


@pytest.fixture
def queue_writes(monkeypatch):
    """The names of the queue files of downloads and uploads, one entry
    for each time one was written whole."""
    from phosh_toolkit.download_queue import Queue
    written, save = [], Queue.save

    def counted(queue):
        written.append(queue.path.name)
        return save(queue)
    monkeypatch.setattr(Queue, "save", counted)
    return written


@pytest.fixture
def webdav(tmp_path):
    """An upload folder with the folders of a film and a series library:
    the toolkit's own WebDAV test server, from the same checkout as
    phosh_toolkit. The installed package has no tests beside it: there
    the toolkit's scripts/test-in-runtime.sh names their folder."""
    import importlib.util

    import phosh_toolkit
    folder = (os.environ.get("PHOSH_TOOLKIT_TESTS")
              or Path(phosh_toolkit.__file__).resolve().parents[2] / "tests/lib")
    path = Path(folder) / "webdav_server.py"
    spec = importlib.util.spec_from_file_location("webdav_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root = tmp_path / "server"
    for name in ("movies", "shows"):
        (root / name).mkdir(parents=True)
    server = module.WebDavServer(root).start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def pki(tmp_path_factory):
    """CA, server certificate for 127.0.0.1, client certificate as PEM and
    as password-protected PKCS #12."""
    return make_pki(tmp_path_factory.mktemp("pki"))


@pytest.fixture
def mtls_demo(pki):
    server = DemoServer(DEMO, tls=(pki / "server.pem", pki / "server.key",
                                   pki / "ca.pem")).start()
    yield server
    server.stop()


@pytest.fixture
def trust(pki):
    """A Gio.TlsDatabase that trusts the test CA."""
    return Gio.TlsFileDatabase.new(str(pki / "ca.pem"))


def connected(store):
    """A Connection to the account in `store` once the keyring, which it
    asks in a worker at the start, has answered."""
    from ephyra import connection
    conn = connection.Connection(store, watch=False)
    run_until(lambda: not conn.reading_login)
    return conn


@pytest.fixture
def signed_in(demo, tmp_path):
    """A Connection signed in to the demo server, route found."""
    from phosh_toolkit.route import REMOTE

    from ephyra import keyring, settings
    from ephyra.demo import TOKEN
    store = settings.Store(tmp_path / "account.json")
    account = store.load()
    library = demo.library
    account.remote_url = demo.url
    account.server_id = library["server"]["Id"]
    account.server_name = library["server"]["ServerName"]
    account.user_id = library["user"]["Id"]
    store.save(account)
    keyring.store(keyring.TOKEN, TOKEN)
    conn = connected(store)
    conn.resolve()
    run_until(lambda: conn.state == REMOTE)
    return conn


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    """One application for all UI tests: a second one with the same id
    can't register on the session bus. It keeps the file of What's New in
    the data directory of its start, so that one is private."""
    from gi.repository import Adw

    from ephyra.main import Application
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_DATA_HOME", str(tmp_path_factory.mktemp("app-data")))
        application = Application()
    application.register(None)
    Adw.init()
    yield application


@pytest.fixture
def slow_frames():
    """A window that redraws on every frame and takes longer than a 60 Hz
    frame to draw, like a spinner on a busy phone or under software
    rendering in CI. A callback posted as an idle source never runs while
    it is shown (#21)."""
    import time

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    class SlowFrames(Gtk.Widget):
        def do_snapshot(self, snapshot):
            time.sleep(0.03)

    widget = SlowFrames(vexpand=True)
    widget.add_tick_callback(lambda w, clock: w.queue_draw() or True)
    window = Gtk.Window(default_width=360, default_height=720, child=widget)
    window.present()
    run_until(window.get_mapped)
    clock = window.get_frame_clock()
    frames = clock.get_frame_counter()
    run_until(lambda: clock.get_frame_counter() > frames + 3)
    yield window
    window.destroy()
