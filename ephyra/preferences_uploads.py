"""Uploads in the preferences (docs/uploads.md): the upload folder on the
Connection page, the libraries and the network on the Library page."""
from gi.repository import Adw
from phosh_toolkit.route import AddressError
from phosh_toolkit.upload_form import UploadForm

from ephyra import download_actions, keyring, preferences_downloads, upload_library


class UploadFolder:
    """The toolkit's form for the upload folder, saved with the
    connection."""

    def __init__(self, window):
        self.window = window
        conn = window.connection
        self.form = UploadForm(
            conn.account, keyring.KEYRING, lambda: conn.jellyfin.http,
            description="A WebDAV folder on your server that holds the folders of "
                        "your libraries. Videos that are only on this phone can be "
                        "copied there. Leave it empty to turn uploads off.")
        self.groups = self.form.groups

    def valid(self):
        """False, with the reason under the group, for a bad address."""
        try:
            self.form.values()
        except AddressError as e:
            self.form.message.show(str(e), self.form.address)
            return False
        return True

    def apply(self):
        self.form.apply(self.window.connection.account)
        self.window.offline.uploads.configure()


def library_group(window):
    """Where uploads go and on which networks they run."""
    conn, uploads = window.connection, window.offline.uploads
    group = Adw.PreferencesGroup(
        title="Uploads",
        description="Videos that are only on this phone can be uploaded to these "
                    "libraries. The upload folder is set under Connection.")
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
