"""The upload control of the pages of videos that are only on the phone
(docs/uploads.md): one button for a film, an episode, a season or a
series."""
from gi.repository import Adw, Gtk

from ephyra import download_actions, upload_actions
from ephyra.detail_downloads import NOT_OFFLINE
from ephyra.videos import uploads

LABELS = {"Season": "Upload Season to Server", "Series": "Upload Show to Server"}


def button(window, item):
    """Upload, progress with Cancel, Try Again, or that the server has
    it."""
    found = Gtk.Button(halign=Gtk.Align.START)
    found.add_css_class("pill")
    content = Adw.ButtonContent(can_shrink=True)
    found.set_child(content)
    offline = window.offline
    uploads_ = offline.uploads

    def show(label, icon, tip=None, active=True):
        content.set_label(label)
        content.set_icon_name(icon)
        found.set_tooltip_text(tip)
        found.set_sensitive(active)

    def update():
        state, fraction = uploads_.summary(uploads_.ids(item["Id"]))
        percent = f" {int(fraction * 100)} %" if fraction else ""
        if state == uploads.NONE:
            # Until the server has said which videos it has, one it has
            # could be sent again.
            ready = not offline.offline and offline.videos_matched
            show(LABELS.get(item.get("Type"), "Upload to Server"), "document-send-symbolic",
                 None if ready else NOT_OFFLINE if offline.offline
                 else "Asking the server what it has", ready)
        elif state == uploads.STOPPED:
            show("Upload Stopped · Try Again", "view-refresh-symbolic")
        elif state == uploads.UPLOADED:
            show("Uploaded", "object-select-symbolic",
                 "The server lists it after its next scan", False)
        elif state == uploads.ON_SERVER:
            show("On Your Server", "object-select-symbolic", None, False)
        elif state == uploads.WAITING:
            show("Waiting to Upload", "process-stop-symbolic", "Cancel Upload")
        else:
            show(f"Uploading{percent}", "process-stop-symbolic", "Cancel Upload")

    def clicked(*_):
        ids = uploads_.ids(item["Id"])
        state, _fraction = uploads_.summary(ids)
        if state == uploads.NONE:
            upload_actions.upload(window, item)
        elif state == uploads.STOPPED:
            uploads_.retry(ids)
        else:
            uploads_.cancel(ids)

    found.connect("clicked", clicked)
    download_actions.follow(uploads_, found, update)
    return found


def phone_mark(window, item):
    """"Only on this device", until the server lists the video too."""
    label = Gtk.Label(label="Only on this device", xalign=0)
    label.add_css_class("caption")
    label.add_css_class("dimmed")
    videos = window.offline.videos
    download_actions.follow(videos, label, lambda: label.set_label(
        "On this device and your server" if videos.matched(item["Id"])
        else "Only on this device"))
    return label
