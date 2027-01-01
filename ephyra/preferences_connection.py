"""Preferences → Connection: the account and the setup form. Unlike the
other pages it is saved with a button, since the server is asked first; a
bar with it is in view while something is unsaved (docs/connection.md)."""
from dataclasses import replace

from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.widgets import weakly

from ephyra.setup import connection_form, not_saved


class ConnectionPage(Adw.PreferencesPage):
    """`sign_out()` is called by the button of the account's row."""
    __gtype_name__ = "EphyraConnectionPage"

    def __init__(self, window, dialog, sign_out):
        super().__init__(title="Connection", icon_name="network-server-symbolic")
        self.window, self.dialog = window, dialog
        self.add(_account_group(window.connection.account, sign_out))
        self.form = connection_form(window, window.connection.account)
        for group in self.form.groups:
            self.add(group)
        self.save_button = Gtk.Button(label="Save and Reconnect", margin_top=6,
                                      margin_bottom=6)
        self.save_button.add_css_class("pill")
        self.save_button.add_css_class("suggested-action")
        # The page's own widgets know it only weakly (docs/closed-pages.md).
        save = weakly(self.save)
        self.save_button.connect("clicked", lambda *_: save(
            lambda saved: saved and dialog.toast("Saved")))
        self.bar = Gtk.ActionBar(revealed=False)
        self.bar.set_center_widget(self.save_button)
        self._add_bar()
        self._saved = self._values()
        self.asking = False     # the server, before saving
        self.keeping = False    # what it agreed to, in the keyring
        self._next = None       # a save() that waits for that
        self._follow_form()

    def _add_bar(self):
        # The page has no place for a widget below its scrolled groups.
        self.set_layout_manager(Gtk.BoxLayout(orientation=Gtk.Orientation.VERTICAL))
        self.get_first_child().set_vexpand(True)
        self.bar.insert_before(self, None)
        # Not through the page, whose attributes may be gone by then.
        bar = self.bar
        self.connect("destroy", lambda _page: bar.unparent())

    # --- what is unsaved ---------------------------------------------

    def _values(self):
        form, rows = self.form, self.form.certificate_rows
        return (form.remote.get_text().strip(), form.local.get_text().strip(),
                form.hosts_entry.get_text().strip(), list(form.networks),
                # Typed, but not added with the row's button.
                form.add_named.get_text().strip(),
                rows.data, rows.has_certificate, rows.password.get_text())

    @property
    def unsaved(self):
        return self._values() != self._saved

    def _follow_form(self):
        form, rows = self.form, self.form.certificate_rows
        update = weakly(self._update)
        for entry in (form.remote, form.local, form.hosts_entry, form.add_named,
                      rows.password):
            entry.connect("changed", update)
        # The form says nothing about the list of networks, but puts this
        # row below them again after every change.
        form.add_current.connect("notify::parent", update)
        edited = rows.on_edit

        def certificate_edited():
            edited()
            update()
        rows.on_edit = certificate_edited

    def _update(self, *_):
        self.bar.set_revealed(self.unsaved)
        self.dialog.update_can_close()

    # --- saving ------------------------------------------------------

    def save(self, done):
        """Ask the server, then save and reconnect. done(False) when nothing
        was saved; the form says why. Not called when the dialog was closed
        meanwhile."""
        if self.keeping:    # one after the other, or an older one may win
            self._next = lambda: self.save(done)
            return
        form = self.form
        name = form.add_named.get_text().strip()
        if name:
            form.home_networks.add(name)
            form.add_named.set_text("")

        def checked(answers, _http):
            self.asking = False
            if self.dialog.closed:
                return      # discarded meanwhile
            if self.keeping:    # another save() was answered first
                self._next = lambda: self.save(done)
                return
            self.save_button.set_sensitive(True)
            # Edited while the server was asked: the bar stays for it.
            if answers is not None and self._values() == asked:
                self._apply(answers, done)
            else:
                done(False)

        self.save_button.set_sensitive(False)
        self.asking = form.check(checked)
        if self.asking:
            asked = self._values()      # check() completes the addresses
        else:
            self.save_button.set_sensitive(True)
            done(False)

    def _apply(self, answers, done):
        """Keep the form's values, in a worker: the keyring's unlock prompt
        may be in the way for long. They count as saved from here on, since
        Discard could not take them back."""
        conn = self.window.connection
        ids = {a["Id"] for a in answers.values() if isinstance(a, dict)}
        if conn.account.server_id and conn.account.server_id not in ids:
            self.form.server_message.show(
                "That is a different server. Sign out first to use it.",
                self.form.remote)
            done(False)
            return
        before = self._saved

        def kept(error):
            if error is None:
                conn.reconnect_as(account, finished)
            else:
                finished(error)

        def finished(error):
            self.keeping = False
            if self.dialog.closed:
                if error is not None:
                    self.window.toast(not_saved(error))
                return
            self.save_button.set_sensitive(True)
            if error is not None:
                self._saved = before
                self.form.server_message.show(not_saved(error))
            self._update()
            # Edited meanwhile: the bar stays for it.
            done(error is None and not self.unsaved)
            following, self._next = self._next, None
            if following is not None:
                following()

        # Until all is kept the account stays as it is: other preferences
        # save it, and the route is looked for with it.
        account = replace(conn.account)
        self.keeping = True
        self.save_button.set_sensitive(False)
        self.form.apply(account, kept)
        self._saved = self._values()
        self._update()


def _account_group(account, sign_out):
    group = Adw.PreferencesGroup(title="Account")
    user = Adw.ActionRow(
        title=GLib.markup_escape_text(account.user_name or "Not signed in"),
        subtitle=GLib.markup_escape_text(account.server_name or ""))
    user.add_prefix(Gtk.Image(icon_name="avatar-default-symbolic"))
    button = Gtk.Button(label="Sign Out", valign=Gtk.Align.CENTER)
    button.add_css_class("destructive-action")
    button.connect("clicked", sign_out)
    user.add_suffix(button)
    group.add(user)
    return group
