"""The round played and favourite buttons on a detail page: marked on
the server, or offline in the downloads' outbox
(docs/downloads.md#watching-offline)."""
from gi.repository import Gtk

from ephyra import detail_downloads


def buttons(window, item, favorite=True):
    """The round played and favourite buttons of `item`'s page. Marking
    a series or a season marks its episodes: every page that shows them
    loads again, and smart downloads see them."""
    data = item.get("UserData") or {}
    offline = window.offline
    folder = item.get("Type") in ("Series", "Season")
    # Without the server a downloaded video can still be marked; the
    # server hears of it later. A video only on this device is always
    # marked here.
    only = offline.watching.local_only(item["Id"])
    played = _toggle(window, item["Id"], ("object-select-symbolic",) * 2,
                     "Mark as Played", "Mark as Unplayed",
                     data.get("Played", False),
                     window.connection.jellyfin.set_played,
                     local=offline.watching.mark
                     if only or item["Id"] in offline.index else None,
                     then=window.marks_changed if folder else None)
    found = [played]
    if offline.offline and not only and item["Id"] not in offline.index:
        played.set_sensitive(False)
        played.set_tooltip_text(detail_downloads.NOT_OFFLINE)
    if favorite:
        heart = _toggle(window, item["Id"],
                        ("non-starred-symbolic", "starred-symbolic"),
                        "Add to Favorites", "Remove from Favorites",
                        data.get("IsFavorite", False),
                        window.connection.jellyfin.set_favorite,
                        local=offline.watching.favourite if only else None,
                        then=window.favorites_changed)
        if offline.offline and not only:
            heart.set_sensitive(False)
            heart.set_tooltip_text(detail_downloads.NOT_OFFLINE)
        found.append(heart)
    return found


def _toggle(window, item_id, icons, on_label, off_label, active, call,
            local=None, then=None):
    """A round toggle; `icons` is (off, on). The on state is drawn in the
    accent (.ephyra-toggle), like the played badge on posters."""
    button = Gtk.ToggleButton(active=active, valign=Gtk.Align.CENTER)
    button.add_css_class("circular")
    button.add_css_class("ephyra-touch")
    button.add_css_class("ephyra-toggle")

    def label():
        button.set_icon_name(icons[button.get_active()])
        tip = off_label if button.get_active() else on_label
        button.set_tooltip_text(tip)
        button.update_property([Gtk.AccessibleProperty.LABEL], [tip])

    def toggled(*_):
        label()
        state = button.get_active()
        if local is not None and (window.offline.offline or
                                  window.offline.watching.local_only(item_id)):
            local(item_id, state)
            if then is not None:
                then()
            return

        def done(result, error):
            if error is not None:
                window.toast(str(error))
                button.handler_block(handler)
                button.set_active(not state)
                button.handler_unblock(handler)
                label()
            else:
                if isinstance(result, dict):
                    window.offline.watching.note(item_id, result)
                if then is not None:
                    then()
        window.connection.call(call, done, item_id, state)

    label()
    handler = button.connect("toggled", toggled)
    return button
