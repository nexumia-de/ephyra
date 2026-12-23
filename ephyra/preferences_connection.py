"""Preferences → Connection: the account and the setup form. Unlike the
other pages it is saved with a button, since the server is asked first; a
bar with it is in view while something is unsaved (docs/connection.md)."""
from gi.repository import Adw, GLib, Gtk

from ephyra.setup import connection_form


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
        self._me = me = self.weak_ref()
        self.save_button.connect("clicked", lambda *_: me().save(
            lambda saved: saved and dialog.toast("Saved")))
        self.bar = Gtk.ActionBar(revealed=False)
        self.bar.set_center_widget(self.save_button)
        self._add_bar()
        self._saved = self._values()
        self.asking = False     # the server, before saving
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
        form, rows, me = self.form, self.form.certificate_rows, self._me

        def update(*_):
            page = me()
            if page is not None:    # else its rows go with it
                page._update()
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

    def _update(self):
        self.bar.set_revealed(self.unsaved)
        self.dialog.update_can_close()

    # --- saving ------------------------------------------------------

    def save(self, done):
        """Ask the server, then save and reconnect. done(False) when nothing
        was saved; the form says why."""
        conn, form = self.window.connection, self.form
        name = form.add_named.get_text().strip()
        if name:
            form.home_networks.add(name)
            form.add_named.set_text("")

        def checked(answers, _http):
            self.asking = False
            if self.dialog.closed:
                return      # discarded meanwhile
            self.save_button.set_sensitive(True)
            # Edited while the server was asked: the bar stays for it.
            done(answers is not None and self._values() == asked
                 and self._apply(conn, answers))

        self.save_button.set_sensitive(False)
        self.asking = form.check(checked)
        if self.asking:
            asked = self._values()      # check() completes the addresses
        else:
            self.save_button.set_sensitive(True)
            done(False)

    def _apply(self, conn, answers):
        ids = {a["Id"] for a in answers.values() if isinstance(a, dict)}
        if conn.account.server_id and conn.account.server_id not in ids:
            self.form.server_message.show(
                "That is a different server. Sign out first to use it.",
                self.form.remote)
            return False
        self.form.apply(conn.account)
        conn.save()
        conn.load_certificate()
        conn.jellyfin.base_url = ""
        conn.resolve()
        self._saved = self._values()
        self._update()
        return True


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
