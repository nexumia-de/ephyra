"""Downloads and the offline mode through the real widgets
(docs/downloads.md): the Download button, the Downloads page, the
preferences, starting without the server on what is on the phone, and
watching a downloaded video until the server is back. Needs a display."""
import os
from pathlib import Path

import pytest

from conftest import DEMO, owning_main_context, run_until

if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402
from phosh_toolkit import router  # noqa: E402
from phosh_toolkit.http import NETWORK, HttpError  # noqa: E402
from phosh_toolkit.route import REMOTE  # noqa: E402

from ephyra import connection, keyring, settings  # noqa: E402
from ephyra.connection import OFFLINE  # noqa: E402
from ephyra.demo import DemoServer  # noqa: E402
from ephyra.offline import demo_seed, manager, outbox  # noqa: E402
from ephyra.offline.index import Record  # noqa: E402

CLIP = Path(__file__).resolve().parent / "data" / "media" / "tracks.mkv"
MOVIE = "97ad993bf16905897954eb9e2fcd41cb"
EPISODE = "6401c0cc04f9062090986291ee4b412f"      # S1:E4, seeded as a download


def walk(widget):
    """Every widget below `widget`, itself first."""
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def labels(widget):
    return [w.get_label() for w in walk(widget) if isinstance(w, Gtk.Label)]


def by_label(widget, text):
    """The button whose content shows `text`."""
    return next((w for w in walk(widget) if isinstance(w, Adw.ButtonContent)
                 and w.get_label() == text), None)


def window_for(app, server, monkeypatch, seed=False):
    from ephyra.window import Window
    monkeypatch.setattr(router.network, "current_ssids", lambda: None)
    store = settings.Store()
    account = store.load()
    account.remote_url = server.url
    account.server_id = server.library["server"]["Id"]
    account.server_name = server.library["server"]["ServerName"]
    account.user_id = server.library["user"]["Id"]
    store.save(account)
    keyring.store(keyring.TOKEN, "demo-token")
    if seed:
        demo_seed.seed(manager.downloads_root(account), DEMO, server.library)
    conn = connection.Connection(store, watch=False)
    window = Window(app, conn)
    window.set_default_size(360, 720)
    window.present()
    return window, conn


def test_download_a_movie_see_it_on_the_downloads_page_and_remove_it(app, demo, monkeypatch):
    from ephyra.preferences import PreferencesDialog
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    run_until(lambda: window.main.stack.get_visible_child_name() == "home")
    window.offline.downloads.downloader.set_allowed(True)
    window.show_item(demo.items[MOVIE])
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    button = by_label(page, "Download").get_parent()
    button.emit("clicked")
    run_until(lambda: window.offline.downloads.state(MOVIE)[0] == manager.READY)
    assert by_label(page, "Remove Download") is not None
    # The page lists it, with its size, under Movies.
    window.nav.pop()
    window.main.show("downloads")
    downloads = window.main.content_pages["downloads"]
    run_until(lambda: downloads.get_visible_child_name() == "list")
    assert "The Lighthouse Keeper" in " ".join(labels(downloads))
    # Home shows it as "Downloaded" too, also online.
    window.main.content_pages["home"].load()
    run_until(lambda: "Downloaded" in labels(window.main.content_pages["home"]))
    # Preferences: the space used, and Remove All Downloads at once.
    dialog = PreferencesDialog(window)
    dialog.present(window)
    # A row in a group of its own (#120), not a button in a settings row.
    remove = next(w for w in walk(dialog) if isinstance(w, Adw.PreferencesRow)
                  and w.get_title() == "Remove All Downloads")
    assert remove.has_css_class("destructive-action")
    assert remove.get_prev_sibling() is None and remove.get_next_sibling() is None
    remove.emit("activated")
    assert not window.offline.downloads.has_downloads()
    run_until(lambda: downloads.get_visible_child_name() == "empty")
    dialog.close()
    window.destroy()


def test_without_the_server_the_app_opens_on_the_downloads_and_goes_on_when_it_is_back(
        app, demo, monkeypatch):
    # The phone has downloads and the server is not there.
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: conn.state == OFFLINE)
    main = window.main
    run_until(lambda: main.stack.get_visible_child_name() == "downloads")
    assert main.banner.get_revealed()
    assert main.banner.get_title() == "Offline · Showing downloads"
    assert main.banner.get_button_label() == "Try Again"
    # The libraries stay in the sidebar, not available; search finds the
    # downloads (test_local_videos_ui.py).
    rows = [main.sidebar_list.get_row_at_index(i) for i in range(5)]
    assert [r.key for r in rows if r][:3] == ["home", "downloads", "favorites"]
    assert not rows[3].get_sensitive() and rows[3].get_tooltip_text() == "Not available offline"
    assert main.search.get_sensitive()
    # Home: only what is on the phone.
    main.show("home")
    home = main.content_pages["home"]
    run_until(lambda: home.get_visible_child_name() == "content")
    assert "Downloaded" in labels(home) and "Continue Watching" not in labels(home)
    # An episode's page is made from the download; the series' too.
    episode = window.offline.index.item(EPISODE)
    window.show_item(episode)
    detail = window.nav.get_visible_page()
    run_until(lambda: detail.stack.get_visible_child_name() == "content")
    assert "Harbour Tales" in labels(detail)
    assert by_label(detail, "Remove Download") is not None
    window.nav.pop()
    window.show_item({"Id": episode["SeriesId"], "Type": "Series", "Name": "Harbour Tales"})
    series = window.nav.get_visible_page()
    run_until(lambda: series.stack.get_visible_child_name() == "content")
    assert "Seasons" in labels(series)
    window.nav.pop()

    # Watching a downloaded episode offline: nothing goes to a server
    # and the result waits in the outbox.
    index = window.offline.index
    index.path(index.get(EPISODE).media).write_bytes(CLIP.read_bytes())
    # The demo episode is 43 minutes long; the clip is 30 s.
    index.add(index.get(EPISODE), dict(episode, RunTimeTicks=300_000_000))
    with owning_main_context():
        window.play(episode, 0)
        player = window.nav.get_visible_page()
        run_until(lambda: player.started, 20)
        assert player.is_local and player.stream.uri.startswith("file://")
        run_until(lambda: player.media.position_now() >= 3_000_000, 20)
        window.nav.pop()
        run_until(lambda: player.stopped)
    entry = window.offline.downloads.outbox.entries[EPISODE]
    assert entry["kind"] == outbox.POSITION and entry["ticks"] >= 3 * 10_000_000
    assert index.item(EPISODE)["UserData"]["PlaybackPositionTicks"] == entry["ticks"]

    # The server is back: the banner goes, the libraries come, and the
    # position is sent with the time it was watched.
    back = DemoServer(DEMO).start()
    try:
        conn.account.remote_url = back.url
        banner_button = main.banner
        banner_button.emit("button-clicked")
        run_until(lambda: conn.state == REMOTE)
        run_until(lambda: not main.banner.get_revealed())
        run_until(lambda: len(window.offline.downloads.outbox) == 0, 20)
        call = next(c for c in back.user_data_calls if c[0] == "POST UserData")
        assert call[1] == EPISODE and call[2]["LastPlayedDate"] == entry["at"]
        assert call[2]["PlaybackPositionTicks"] == entry["ticks"]
        run_until(lambda: not main.offline_mode)
        assert main.sidebar_list.get_row_at_index(3).get_sensitive()
    finally:
        back.stop()
    window.destroy()


def test_series_page_has_the_smart_downloads_switch(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == REMOTE)
    run_until(lambda: window.main is not None and window.main.views)
    # What the page connects to the downloads goes with the page.
    downloads, live = window.offline.downloads, set()
    connect, disconnect = downloads.connect, downloads.disconnect

    def counted_connect(*args):
        handler = connect(*args)
        live.add(handler)
        return handler

    def counted_disconnect(handler):
        live.discard(handler)
        disconnect(handler)
    monkeypatch.setattr(downloads, "connect", counted_connect, raising=False)
    monkeypatch.setattr(downloads, "disconnect", counted_disconnect, raising=False)
    before = set(live)
    series = demo.items["3005f49a4acf9e2325113a48321293a9"]
    window.show_item(series)
    page = window.nav.get_visible_page()
    run_until(lambda: page.stack.get_visible_child_name() == "content")
    switch = next(w for w in walk(page) if isinstance(w, Adw.SwitchRow))
    assert switch.get_title() == "Smart Downloads"
    assert "Keep the next 3 episodes" in switch.get_subtitle()
    switch.set_active(True)
    assert window.offline.smart.series(series["Id"])["smart"]
    run_until(lambda: live != before)
    window.nav.pop()
    run_until(lambda: live == before)
    window.destroy()


def test_signing_out_can_keep_or_remove_the_downloads(app, demo, monkeypatch):
    from ephyra.offline.index import Index
    from ephyra.preferences import PreferencesDialog
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    root = window.offline.downloads.root
    assert len(Index(root))
    dialog = PreferencesDialog(window)
    dialog.present(window)
    # Asked with downloads on the phone: the dialog offers to remove them.
    shown = []
    monkeypatch.setattr(Adw.AlertDialog, "present",
                        lambda alert, _parent: shown.append(alert))
    dialog._on_sign_out()
    assert shown[0].has_response("remove")
    assert shown[0].get_body().startswith("You need your password to sign in again.")
    dialog._on_sign_out_response(None, "remove")
    assert window.offline is None and not conn.account.signed_in
    assert not len(Index(root))
    assert not (root / "items").exists() or not any((root / "items").rglob("*.mkv"))
    window.destroy()


def test_a_smart_download_says_so_under_its_name(app, demo, monkeypatch):
    # Beside it, the word made "S1:E4 · Episode 4" wrap at 360 px (#127).
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    window.offline.index.get(EPISODE).smart = True
    window.main.show("downloads")
    page = window.main.content_pages["downloads"]
    page._rebuild()
    row = page._rows[EPISODE]
    assert row.get_subtitle().endswith(" · Smart")
    assert "Smart" not in page._rows[MOVIE].get_subtitle()
    assert [text for text in labels(row) if text and "Smart" in text] == [row.get_subtitle()]
    window.destroy()


def test_one_try_again_while_an_error_page_shows(app, demo, monkeypatch):
    # Server gone after the libraries loaded: the library's error page has
    # its own button, so the "Can’t reach the server" banner hides (#53).
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    main = window.main
    run_until(lambda: "home" in main.content_pages
              and main.content_pages["home"].get_visible_child_name() == "content")
    # The server goes away (kept-alive connections would still reach the
    # demo server after stop()).
    conn.account.remote_url = "http://127.0.0.1:9"

    def unreachable(*_args, **_kwargs):
        raise HttpError(NETWORK, "Connection refused")
    monkeypatch.setattr(conn.jellyfin, "items", unreachable)
    window.show_view(1)
    movies = main.content_pages[main.views[0]["Id"]]
    run_until(lambda: movies.get_visible_child_name() == "error")
    assert conn.state == OFFLINE
    assert main.banner.get_title() == "Can’t reach the server"
    assert not main.banner.get_revealed()
    page = movies.get_child_by_name("error")
    assert page.get_title() == "Can’t Load the Library"
    # One to try again; the other shows the details.
    _again, details = [w for w in walk(page) if isinstance(w, Gtk.Button)]
    assert "Details" in labels(details)
    # Home still shows what it loaded: there the banner is the only button.
    main.show("home")
    assert main.banner.get_revealed()
    window.destroy()


def test_error_page_without_libraries_hides_the_banner(app, demo, monkeypatch):
    demo.stop()
    window, conn = window_for(app, demo, monkeypatch)
    run_until(lambda: conn.state == OFFLINE)
    main = window.main
    run_until(lambda: main.stack.get_visible_child_name() == "error")
    assert main.stack.get_visible_child().get_title() == "Can’t Load Your Libraries"
    assert not main.banner.get_revealed()
    window.destroy()


def test_movies_and_series_have_their_own_heading_on_the_downloads_page(
        app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    window.main.show("downloads")
    page = window.main.content_pages["downloads"]
    run_until(lambda: page.get_visible_child_name() == "list")

    def groups():
        return {g.get_title(): [r.get_title() for r in walk(g)
                                if isinstance(r, Adw.PreferencesRow)]
                for g in walk(page.list_box) if isinstance(g, Adw.PreferencesGroup)}

    found = groups()
    assert list(found) == ["Movies", "Shows"]
    assert found["Movies"] == ["The Lighthouse Keeper"]
    assert found["Shows"][0] == "Harbour Tales"
    # Only series left: no empty Movies group.
    window.offline.downloads.remove(MOVIE)
    run_until(lambda: list(groups()) == ["Shows"])
    window.destroy()


def test_series_on_the_downloads_page_are_sorted_by_name(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    index = window.offline.index
    # Its id comes after that of "Harbour Tales", its name before it.
    other = "f" * 32
    index.add(Record(id="e" * 32, type="Episode", series_id=other, season=1, number=1),
              {"Id": "e" * 32, "Type": "Episode", "Name": "Pilot", "SeriesId": other,
               "SeriesName": "Aurora", "ParentIndexNumber": 1, "IndexNumber": 1},
              [{"Id": other, "Type": "Series", "Name": "Aurora"}])
    window.main.show("downloads")
    page = window.main.content_pages["downloads"]
    page.load()
    assert [r.get_title() for r in walk(page.list_box)
            if isinstance(r, Adw.ExpanderRow)] == ["Aurora", "Harbour Tales"]
    window.destroy()


def test_the_folder_banner_offers_try_again_in_both_states(app, demo, monkeypatch):
    window, conn = window_for(app, demo, monkeypatch, seed=True)
    run_until(lambda: window.main is not None and conn.state == REMOTE)
    window.main.show("downloads")
    page = window.main.content_pages["downloads"]
    run_until(lambda: page.get_visible_child_name() == "list")
    downloads = window.offline.downloads
    # "Downloads not available": the folder is gone, nothing is blocked.
    monkeypatch.setattr(downloads, "folder_problem", lambda: "Card is not there")
    monkeypatch.setattr(downloads, "unavailable", lambda: [object()])
    page._update_banner()
    assert page.banner.get_revealed() and page.banner.get_button_label() == "Try Again"
    changed = []
    downloads.connect("changed", lambda *_: changed.append(1))
    page.banner.emit("button-clicked")
    assert changed
    # The queue is blocked: the same button.
    blocked = type("Blocked", (str,), {"kind": "folder"})("Card is not there")
    monkeypatch.setattr(type(downloads.downloader), "blocked", property(lambda _s: blocked))
    page._update_banner()
    assert page.banner.get_button_label() == "Try Again"
