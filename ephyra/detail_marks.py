"""The round played and favourite buttons on a detail page: marked on
the server, or offline in the downloads' outbox
(docs/downloads.md#watching-offline). A mark that takes more away than a
second tap brings back offers Undo (ephyra/marks.py)."""
from gi.repository import Adw, GLib, Gtk

from ephyra import detail_downloads, errors
from ephyra.marks import Mark

UNDO_SECONDS = 8
# What the button marks: on a show or season much more than one video.
KINDS = {"Series": "Show ", "Season": "Season "}


def buttons(window, item, favorite=True):
    """The round played and favourite buttons of `item`'s page. Every
    open page that shows the change loads again (refresh.py), and smart
    downloads see played marks."""
    data = item.get("UserData") or {}
    offline = window.offline
    # Without the server a downloaded video can still be marked; the
    # server hears of it later. A video only on this device is always
    # marked here.
    only = offline.watching.local_only(item["Id"])
    kind = KINDS.get(item.get("Type"), "")
    played = _Toggle(("object-select-symbolic",) * 2,
                     f"Mark {kind}as Played", f"Mark {kind}as Unplayed",
                     data.get("Played", False),
                     lambda toggle: _mark(window, item, toggle))
    found = [played]
    if offline.offline and not only and item["Id"] not in offline.index:
        played.set_sensitive(False)
        played.set_tooltip_text(detail_downloads.NOT_OFFLINE)
    if favorite:
        heart = _Toggle(("non-starred-symbolic", "starred-symbolic"),
                        "Add to Favorites", "Remove from Favorites",
                        data.get("IsFavorite", False),
                        lambda toggle: _star(window, item["Id"], toggle))
        if offline.offline and not only:
            heart.set_sensitive(False)
            heart.set_tooltip_text(detail_downloads.NOT_OFFLINE)
        found.append(heart)
    return found


class _Toggle(Gtk.ToggleButton):
    """A round toggle; `icons` is (off, on). The on state is drawn in the
    accent (.ephyra-toggle), like the played badge on posters. `tapped`
    is called with the toggle after the user changed it."""

    def __init__(self, icons, on_label, off_label, active, tapped):
        super().__init__(active=active, valign=Gtk.Align.CENTER,
                         css_classes=["circular", "ephyra-touch", "ephyra-toggle"])
        self._icons = icons
        self._labels = (on_label, off_label)
        self._label()
        self._handler = self.connect("toggled", self._on_toggled, tapped)

    def _label(self):
        active = self.get_active()
        self.set_icon_name(self._icons[active])
        self.set_tooltip_text(self._labels[active])
        self.update_property([Gtk.AccessibleProperty.LABEL], [self._labels[active]])

    def _on_toggled(self, _button, tapped):
        self._label()
        tapped(self)

    def show_state(self, active):
        """Show `active` without marking anything."""
        self.handler_block(self._handler)
        self.set_active(active)
        self.handler_unblock(self._handler)
        self._label()


def _star(window, item_id, toggle):
    state = toggle.get_active()
    if window.offline.watching.local_only(item_id):
        window.offline.watching.favourite(item_id, state)
        window.favorites_changed(item_id)
        return

    def done(result, error):
        if error is not None:
            window.toast(errors.message(error))
            toggle.show_state(not state)
            return
        if isinstance(result, dict):
            window.offline.watching.note(item_id, result)
        window.favorites_changed(item_id)
    window.connection.call(window.connection.jellyfin.set_favorite, done,
                           item_id, state)


def _mark(window, item, toggle):
    """Mark `item` as the toggle shows it."""
    offline, item_id = window.offline, item["Id"]
    state = toggle.get_active()
    if window.marking is not None:
        # A long show takes a while, on any page: two at once would leave
        # a mix of both.
        toggle.show_state(not state)
        window.toast("Still saving the last mark")
        return
    # Undo is for the last mark: taking back an older one afterwards could
    # overwrite this one.
    toast, window.mark_toast = window.mark_toast, None
    if toast is not None:
        toast.dismiss()
    # Until the mark is there for good, smart downloads must not delete
    # what it makes unneeded.
    offline.smart.hold()
    if offline.watching.local_only(item_id) or (offline.offline
                                                and item_id in offline.index):
        before, undo = offline.watching.mark(item_id, state)
        _marked(window, Mark(item, state, before), toggle, undo)
        return
    mark = Mark(item, state)

    def done(result, error):
        if error is not None:
            window.toast(errors.message(error))
            toggle.show_state(not state)
            offline.smart.release()
            return
        if isinstance(result, dict):
            offline.watching.note(item_id, result)
        _marked(window, mark, toggle)
    _write(window, mark, mark.send, toggle, done)


def _write(window, mark, work, toggle, done):
    """Run `work` of `mark` on the server; until its answer no other mark
    is taken. done(result, error) unless signed out meanwhile."""
    offline = window.offline
    window.marking = mark
    toggle.set_sensitive(False)

    def finished(result, error):
        window.marking = None
        toggle.set_sensitive(True)
        if window.offline is offline:
            done(result, error)
    window.connection.call(work, finished, window.connection.jellyfin)


def _marked(window, mark, toggle, here=None):
    """The mark is set: show it everywhere and offer Undo. `here`: takes
    back a mark made without the server (Watching.mark)."""
    window.marks_changed()
    if mark.lost:
        _offer(window, mark.title, "Undo", lambda: _undo(window, mark, toggle, here))
    else:
        window.offline.smart.release()


def _offer(window, title, button, action):
    """A toast with `button`. Smart downloads go on when it is gone."""
    offline = window.offline
    toast = Adw.Toast(title=GLib.markup_escape_text(title), button_label=button, timeout=UNDO_SECONDS)

    def ended(act):
        # Only once (a tap also dismisses), not after a newer mark, and
        # not for the account signed in after this one.
        if window.mark_toast is toast:
            window.mark_toast = None
            if window.offline is offline:
                act()
    toast.connect("button-clicked", lambda *_: ended(action))
    toast.connect("dismissed", lambda *_: ended(offline.smart.release))
    window.mark_toast = toast
    window.toasts.add_toast(toast)


def _undo(window, mark, toggle, here=None):
    offline = window.offline

    def restored():
        # The page may show the same as before the mark and keep its button.
        toggle.show_state(not mark.played)
        window.marks_changed()
        offline.smart.release()

    if here is not None and here():
        restored()
        return

    def done(answers, error):
        if error is not None:
            _offer(window, errors.because("Can\u2019t undo", error), "Try Again",
                   lambda: _undo(window, mark, toggle))
            return
        for item_id, data in answers.items():
            if data:
                offline.watching.note(item_id, data)
        restored()
    _write(window, mark, mark.restore, toggle, done)
