"""The download controls of the detail pages: a button per movie or
episode, one per season with the state of its episode rows, and the
Smart Downloads switch of a series (docs/downloads.md)."""
from gi.repository import Adw, GLib, Gtk

from ephyra import download_actions, text
from ephyra.offline import manager, smart, summary

NOT_OFFLINE = "Not available offline"


def _pill():
    """(button, show(label, icon, tip=None, active=True))"""
    button = Gtk.Button(halign=Gtk.Align.START)
    button.add_css_class("pill")
    content = Adw.ButtonContent(can_shrink=True)
    button.set_child(content)

    def show(label, icon, tip=None, active=True):
        content.set_label(label)
        content.set_icon_name(icon)
        button.set_tooltip_text(tip)
        button.set_sensitive(active)
    return button, show


def item_controls(window, item):
    """Download, progress with Cancel, Remove, or Try Again: a pill of
    its own below the play buttons, and under it what is on the phone."""
    button, show = _pill()
    line = Gtk.Label(xalign=0, wrap=True)
    line.add_css_class("caption")
    line.add_css_class("dimmed")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.append(button)
    box.append(line)
    offline = window.offline
    item_id = item["Id"]

    def update():
        state, fraction = offline.downloads.state(item_id)
        percent = f" {int(fraction * 100)} %" if fraction else ""
        there = state in (manager.READY, manager.UNAVAILABLE)
        line.set_visible(there)
        if state == manager.NONE:
            gone = offline.offline
            show("Download", "folder-download-symbolic",
                 NOT_OFFLINE if gone else None, not gone)
        elif there:
            show("Remove Download", "user-trash-symbolic")
            line.set_label(_on_phone(window, item_id, state))
        elif state in summary.STOPPED:
            show("Download Stopped · Try Again", "view-refresh-symbolic")
        else:
            show(f"Downloading{percent}", "process-stop-symbolic", "Cancel Download")

    def clicked(*_):
        state, _fraction = offline.downloads.state(item_id)
        if state == manager.NONE:
            offline.downloads.add(item, done=lambda error: error is not None
                                  and window.toast(f"Can\u2019t download: {error}"))
        elif state in summary.STOPPED:
            download_actions.retry(window, item_id)
        elif state in (manager.READY, manager.UNAVAILABLE):
            download_actions.remove(window, [item_id], f"Removed “{item.get('Name', 'download')}”")
        else:
            offline.downloads.cancel(item_id)

    button.connect("clicked", clicked)
    download_actions.follow(offline.downloads, box, update)
    return box


def _on_phone(window, item_id, state):
    """"On this phone · 1.2 GB", or why a finished download is not there."""
    if state == manager.UNAVAILABLE:
        return download_actions.status(window, item_id)
    record = window.offline.index.get(item_id)
    size = text.size(record.size) if record and record.size else ""
    return " · ".join(part for part in ("On this phone", size) if part)


def season_button(window, episodes):
    """Download every episode of a season, how far that is (a tap cancels
    what is not finished), Try Again, or remove them again."""
    button, show = _pill()
    offline = window.offline
    downloads = offline.downloads
    ids = [e["Id"] for e in episodes]

    def states():
        jobs = downloads.media_jobs()
        return {i: downloads.state(i, jobs)[0] for i in ids}

    def update():
        season = summary.summary(states().values())
        if season.state == manager.NONE:
            gone = offline.offline
            show("Download Season", "folder-download-symbolic",
                 NOT_OFFLINE if gone else None, not gone)
        elif season.state == manager.DOWNLOADING:
            show(f"Downloading {season.done} of {season.total}",
                 "process-stop-symbolic", "Cancel Download")
        elif season.state == manager.FAILED_STATE:
            show("Download Stopped · Try Again", "view-refresh-symbolic")
        else:
            show("Remove Season Downloads", "user-trash-symbolic")

    def download():
        told = []

        def done(error):
            # Without the server every episode fails: say it once.
            if error is not None and not told:
                told.append(error)
                window.toast(f"Can\u2019t download: {error}")
        for episode in episodes:
            downloads.add(episode, done=done)

    def clicked(*_):
        now = states()
        state = summary.summary(now.values()).state
        if state == manager.NONE:
            download()
        elif state == manager.DOWNLOADING:
            download_actions.remove(
                window, [i for i in ids if now[i] in summary.UNFINISHED + summary.STOPPED],
                "Season download cancelled")
        elif state == manager.FAILED_STATE:
            download_actions.retry_all(window, [i for i in ids if now[i] in summary.STOPPED])
        else:
            download_actions.remove(window, ids, "Season downloads removed")

    button.connect("clicked", clicked)
    download_actions.follow(downloads, button, update)
    return button


def show_states(window, listbox, rows):
    """Keep the download state in the subtitles of episode rows: "43 min ·
    On this phone". `rows`: (episode, its AdwActionRow in `listbox`)."""
    downloads = window.offline.downloads

    def update():
        jobs = downloads.media_jobs()
        for episode, row in rows:
            parts = (text.duration(episode.get("RunTimeTicks")),
                     download_actions.short_status(window, episode["Id"], jobs))
            row.set_subtitle(GLib.markup_escape_text(" · ".join(p for p in parts if p)))

    download_actions.follow(downloads, listbox, update)


def smart_group(window, series):
    """Smart Downloads of a series: the switch and how many to keep."""
    offline = window.offline
    series_id = series["Id"]
    settings = offline.smart.series(series_id)
    group = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    group.add_css_class("boxed-list")
    switch = Adw.SwitchRow(
        title="Smart Downloads", active=settings["smart"],
        subtitle=_keep_text(settings["count"]))
    spin = Adw.SpinRow.new_with_range(smart.COUNT_MIN, smart.COUNT_MAX, 1)
    spin.set_title("Episodes to Keep")
    spin.set_value(settings["count"])
    spin.set_sensitive(settings["smart"])

    def toggled(*_):
        spin.set_sensitive(switch.get_active())
        offline.smart.set_series(series_id, on=switch.get_active())

    def counted(*_):
        count = int(spin.get_value())
        switch.set_subtitle(_keep_text(count))
        offline.smart.set_series(series_id, count=count)

    switch.connect("notify::active", toggled)
    spin.connect("notify::value", counted)
    group.append(switch)
    group.append(spin)

    def update():
        gone = offline.offline
        switch.set_sensitive(not gone)
        group.set_tooltip_text(NOT_OFFLINE if gone else None)
        if gone:
            spin.set_sensitive(False)
        else:
            spin.set_sensitive(switch.get_active())

    download_actions.follow(window.offline.downloads, group, update)
    return group


def _keep_text(count):
    return f"Keep the next {count} episode{'' if count == 1 else 's'} on this phone"
