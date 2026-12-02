"""The download controls of the detail pages: a button per movie or
episode, one per season, and the Smart Downloads switch of a series
(docs/downloads.md)."""
from gi.repository import Adw, Gtk

from ephyra import download_actions
from ephyra.offline import manager, smart

NOT_OFFLINE = "Not available offline"


def _follow(window, widget, update):
    """Call update() whenever the downloads change, until `widget` goes."""
    downloads = window.offline.downloads
    handler = downloads.connect("changed", lambda *_: update())
    widget.connect("destroy", lambda *_: downloads.disconnect(handler))
    update()


def item_button(window, item):
    """Download, progress with Cancel, Downloaded with Remove, or Retry:
    a pill of its own, below the play buttons."""
    button = Gtk.Button(halign=Gtk.Align.START)
    button.add_css_class("pill")
    content = Adw.ButtonContent()
    button.set_child(content)
    offline = window.offline
    item_id = item["Id"]

    def show(label, icon, tip=None):
        content.set_label(label)
        content.set_icon_name(icon)
        button.set_tooltip_text(tip)

    def update():
        state, fraction = offline.downloads.state(item_id)
        percent = f" {int(fraction * 100)} %" if fraction else ""
        button.set_sensitive(True)
        if state == manager.NONE:
            show("Download", "folder-download-symbolic",
                 NOT_OFFLINE if offline.offline else None)
            button.set_sensitive(not offline.offline)
        elif state == manager.READY:
            show("Downloaded", "checkbox-checked-symbolic", "Remove Download")
        elif state in (manager.FAILED_STATE, manager.PAUSED_STATE):
            show("Download Stopped · Try Again", "view-refresh-symbolic")
        else:
            show(f"Downloading{percent}", "process-stop-symbolic", "Cancel Download")

    def clicked(*_):
        state, _fraction = offline.downloads.state(item_id)
        if state == manager.NONE:
            offline.downloads.add(item, done=lambda error: error is not None
                                  and window.toast(f"Can't download: {error}"))
        elif state in (manager.FAILED_STATE, manager.PAUSED_STATE):
            download_actions.retry(window, item_id)
        elif state == manager.READY:
            download_actions.remove(window, [item_id], f"Removed {item.get('Name', 'download')}")
        else:
            offline.downloads.commit(offline.downloads.remove(item_id, by_user=False))

    button.connect("clicked", clicked)
    _follow(window, button, update)
    return button


def season_button(window, episodes):
    """Download every episode of a season, or remove them again."""
    button = Gtk.Button(halign=Gtk.Align.START)
    button.add_css_class("pill")
    content = Adw.ButtonContent(icon_name="folder-download-symbolic",
                                label="Download Season")
    button.set_child(content)
    offline = window.offline
    ids = [e["Id"] for e in episodes]

    def all_there():
        return all(offline.downloads.state(i)[0] != manager.NONE for i in ids)

    def update():
        if all_there():
            content.set_label("Remove Season Downloads")
            content.set_icon_name("user-trash-symbolic")
            button.set_sensitive(True)
        else:
            content.set_label("Download Season")
            content.set_icon_name("folder-download-symbolic")
            button.set_sensitive(not offline.offline)
            button.set_tooltip_text(NOT_OFFLINE if offline.offline else None)

    def clicked(*_):
        if all_there():
            download_actions.remove(window, ids, "Season downloads removed")
        else:
            for episode in episodes:
                offline.downloads.add(episode)

    button.connect("clicked", clicked)
    _follow(window, button, update)
    return button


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

    _follow(window, group, update)
    return group


def _keep_text(count):
    return f"Keep the next {count} episode{'' if count == 1 else 's'} on this phone"
