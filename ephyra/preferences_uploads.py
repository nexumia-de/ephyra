"""Uploads in the preferences (docs/uploads.md), all on the Library page:
the upload folder on a page of its own, the libraries and the network."""
from dataclasses import replace

from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.route import AddressError
from phosh_toolkit.upload_form import UploadForm

from ephyra import download_actions, preferences_downloads, upload_library
from ephyra.videos.upload_keyring import AddressedKeyring


class UploadFolder:
    """The row "Upload Folder" and the page it opens in `dialog`, with the
    toolkit's form. Leaving the page saves. The page's widgets lead here,
    so the dialog is known only weakly (docs/closed-pages.md)."""

    def __init__(self, window, dialog):
        self.window, self._dialog = window, dialog.weak_ref()
        conn = window.connection
        self._stored = AddressedKeyring(conn.account)
        self.form = UploadForm(
            conn.account, self._stored, lambda: conn.jellyfin.http,
            description="A WebDAV folder on your server that holds the folders of "
                        "your libraries. Videos that are only on this device can be "
                        "copied there. Leave it empty to turn uploads off.")
        self.form.group.set_title("")   # the page's title says it
        content = Adw.PreferencesPage()
        for group in self.form.groups:
            content.add(group)
        view = Adw.ToolbarView(content=content)
        view.add_top_bar(Adw.HeaderBar())
        self.page = Adw.NavigationPage(title="Upload Folder", child=view)
        self.page.connect("shown", lambda *_: self.dialog.drop_text_focus())
        self.page.connect("hidden", self._on_left)
        self.row = Adw.ActionRow(title="Upload Folder", activatable=True)
        self.row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        self.row.connect("activated", lambda *_: self.open())
        self._keeping = None    # the values that are on their way to the keyring
        self._update_row()
        known = self._dialog    # not self: the form would keep itself

        def changed(*_):        # also when the form fills in the saved login
            if known() is not None:
                known().update_can_close()
        for entry in (self.form.address, self.form.user, self.form.password):
            entry.connect("changed", changed)

    @property
    def dialog(self):
        return self._dialog()

    @property
    def unsaved(self):
        """True until what was changed is kept, not only until save(); also
        when it was changed back meanwhile."""
        return self.form.unsaved or self.keeping

    @property
    def keeping(self):
        """Whether save() still waits for the keyring."""
        return self._keeping is not None

    def open(self):
        if self.page.get_parent() is None:
            self.dialog.push_subpage(self.page)
            self.dialog.drop_text_focus()   # not only once it slid in

    def save(self):
        """Save what was changed. False, with the reason on the page and in
        the row, for an address that can't be used. Otherwise True: the
        keyring may still ask to be unlocked then, so the rest follows in a
        worker, also when the dialog is closed meanwhile."""
        if not self.unsaved:
            self._update_row()
            return True
        try:
            values = self.form.values()
        except AddressError as e:
            self.form.message.show(str(e), self.form.address)
            self._update_row(f"Not saved: {e}")
            return False
        if values != self._keeping:     # else the same is on its way
            self._keep(values)
        return True

    def _keep(self, values):
        conn = self.window.connection
        # Until the login is kept the account stays as it is: the address
        # and the login of two folders must not be used together.
        account, server = replace(conn.account), conn.account.server_id

        def kept(error):
            finish(error)
            self._stored.kept()     # the account has the address now

        def finish(error):
            if self._keeping is not values:
                return      # a newer save() follows, and the login is its own
            self._keeping = None
            if conn.account.server_id != server:
                return      # signed in elsewhere: not that server's folder
            if error is None:
                conn.account.set_upload_url(account.upload_url)
                if self.window.offline is not None:     # signed out meanwhile
                    self.window.offline.uploads.configure()
                try:
                    conn.save()
                except OSError as e:
                    error = e
            self._show_kept(error)

        self._keeping = values
        # The form stores one login after the other and calls kept() after
        # each, so the first address is that of the login it stores now.
        self._stored.expect(values[0])
        self.form.apply(account, kept)

    def _show_kept(self, error):
        reason = error and (getattr(error, "strerror", None) or error)
        if self.dialog is None or self.dialog.closed:
            if reason:
                self.window.toast(f"Upload folder not saved: {reason}")
            return
        if reason:
            self.form.message.show(f"Upload folder not saved: {reason}")
        self._update_row(reason and f"Not saved: {reason}")
        self.dialog.update_can_close()

    def _on_left(self, *_):
        # Not when the dialog went with the page: it asked about changes.
        if self.dialog is not None and not self.dialog.closed:
            self.save()

    def _update_row(self, problem=None):
        self.row.set_subtitle(GLib.markup_escape_text(
            problem or self.window.connection.account.upload_url or "Not set up"))
        (self.row.add_css_class if problem else self.row.remove_css_class)("error")


def library_group(window, upload_folder):
    """Where uploads go and on which networks they run."""
    conn, uploads = window.connection, window.offline.uploads
    group = Adw.PreferencesGroup(
        title="Uploads",
        description="Videos that are only on this device can be uploaded to your "
                    "libraries")
    group.add(upload_folder.row)
    for kind in ("movies", "tvshows"):
        row, update = upload_library.row(window, kind)
        group.add(row)
        download_actions.follow(uploads, row, update)

    def network(value):
        conn.account.upload_network = value
        conn.save()
        uploads.update_allowed()

    group.add(preferences_downloads.combo("Upload On", preferences_downloads.NETWORKS,
                                          conn.account.upload_network, network))
    return group
