"""Uploads in the preferences (docs/uploads.md), all on the Library page:
the upload folder on a page of its own, the libraries and the network."""
from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.route import AddressError
from phosh_toolkit.upload_form import UploadForm

from ephyra import download_actions, keyring, preferences_downloads, upload_library


class UploadFolder:
    """The row "Upload Folder" and the page it opens in `dialog`, with the
    toolkit's form. Leaving the page saves. The page's widgets lead here,
    so the dialog is known only weakly (docs/closed-pages.md)."""

    def __init__(self, window, dialog):
        self.window, self._dialog = window, dialog.weak_ref()
        conn = window.connection
        self.form = UploadForm(
            conn.account, keyring.KEYRING, lambda: conn.jellyfin.http,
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
        self._saved = self._values()
        self._update_row()
        known = self._dialog    # not self: the form would keep itself
        for entry in (self.form.address, self.form.user, self.form.password):
            entry.connect("changed", lambda *_: known().update_can_close())

    @property
    def dialog(self):
        return self._dialog()

    def _values(self):
        return (self.form.address.get_text().strip(),
                self.form.user.get_text().strip(), self.form.password.get_text())

    @property
    def unsaved(self):
        return self._values() != self._saved

    def open(self):
        if self.page.get_parent() is None:
            self.dialog.push_subpage(self.page)
            self.dialog.drop_text_focus()   # not only once it slid in

    def save(self):
        """Save what was changed. False, with the reason on the page and in
        the row, for an address that can't be used."""
        if not self.unsaved:
            self._update_row()
            return True
        account = self.window.connection.account
        try:
            self.form.apply(account)
        except AddressError as e:
            self.form.message.show(str(e), self.form.address)
            self._update_row(f"Not saved: {e}")
            return False
        self.window.connection.save()
        if self.window.offline is not None:     # signed out meanwhile
            self.window.offline.uploads.configure()
        self._saved = self._values()
        self._update_row()
        self.dialog.update_can_close()
        return True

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
