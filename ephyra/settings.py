"""The server account on disk: addresses, home networks, user and device
ids, playback quality. Secrets (access token, certificate password) are in
the keyring (ephyra/keyring.py), the client certificate is a private copy
in the data directory (phosh_toolkit.certificate). No GTK."""
import uuid
from dataclasses import dataclass, field

from phosh_toolkit import upload_channel
from phosh_toolkit.certificate import CertificateFile
from phosh_toolkit.settings import JsonStore, app_dir

from ephyra import keyring

VERSION = 1
# Maximum streaming bitrate in bit/s; 0 plays the original file when the
# phone can decode it (docs/playback.md).
QUALITIES = (
    (0, "Original"),
    (20_000_000, "20 Mbit/s"),
    (8_000_000, "8 Mbit/s"),
    (4_000_000, "4 Mbit/s"),
    (1_500_000, "1.5 Mbit/s"),
)

@dataclass
class Account:
    remote_url: str = ""
    local_url: str = ""
    home_networks: list = field(default_factory=list)
    certificate: bool = False
    # Hosts besides the server's that get the client certificate in the
    # proxy-login web view, e.g. the identity provider's (docs/connection.md).
    certificate_hosts: list = field(default_factory=list)
    server_id: str = ""
    server_name: str = ""
    user_id: str = ""
    user_name: str = ""
    # Which token in the keyring is this account's (ephyra/stored_token.py);
    # missing in files of versions up to 0.8.0.
    token_digest: str = ""
    # The keyring may still have the token of an account signed out of.
    token_left: bool = False
    device_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    quality_home: int = 0
    quality_away: int = 4_000_000
    style: str = "system"
    # Up-next countdown and the next episode at the end (docs/player-controls.md).
    auto_next: bool = True
    # Videos go on playing while the screen is off; off pauses them.
    play_screen_off: bool = False
    # Sort order and filters per library id: {"sort", "order", "filters",
    # "genre"}; the genre is missing in older files
    # (ephyra/library.py).
    library_options: dict = field(default_factory=dict)
    # The last search terms, newest first (ephyra/recent_searches.py);
    # missing in older files, gone after Sign Out.
    recent_searches: list = field(default_factory=list)
    # Downloads for offline use (docs/downloads.md): quality key of
    # ephyra/offline/quality.py, network condition of
    # phosh_toolkit.download_network, space limit in bytes (0: none).
    download_quality: str = "original"
    download_network: str = "wifi"
    download_limit: int = 0
    # Where videos and subtitles of downloads go: a folder the user chose
    # through the file chooser portal, "" for the app's own directory
    # (docs/downloads.md#a-folder-of-your-own).
    download_folder: str = ""
    # Said once that the account may not download original files.
    download_notice: bool = False
    # Smart downloads: episodes to keep, when to delete watched ones
    # ("never", "now", "1d", "7d") and which series ("own", "next-up").
    smart_count: int = 3
    smart_delete: str = "1d"
    smart_scope: str = "own"
    # Video folders (docs/local-videos.md): the folders added through the
    # file chooser portal, those of them that are switched off, and whether
    # ~/Videos is scanned and listed too.
    video_folders: list = field(default_factory=list)
    video_folders_off: list = field(default_factory=list)
    video_default_on: bool = True
    video_default_listed: bool = True
    # Uploads of those videos (docs/uploads.md): the WebDAV folder on the
    # server ("": off; its login is in the keyring), the network condition
    # and per kind of library ("movies", "tvshows") the one the user chose:
    # {"id", "name", "folder"}, the folder below the upload folder.
    upload_url: str = ""
    # The address was set by a version that stores it with the login: a
    # login without one is older and not for it. The toolkit knows the name
    # of this field (upload_channel.ADDRESSED).
    upload_login_addressed: bool = False
    upload_network: str = "wifi"
    upload_libraries: dict = field(default_factory=dict)

    @property
    def signed_in(self):
        return bool(self.user_id and self.server_id)

    def set_upload_url(self, url):
        """Another upload folder; the login of the one before is not for
        it (docs/uploads.md#the-login-and-its-address)."""
        upload_channel.set_address(self, url)


def config_dir():
    return app_dir("config", "ephyra")


def data_dir():
    return app_dir("data", "ephyra")


def cache_dir():
    return app_dir("cache", "ephyra")


def certificate_path():
    """The private copy of the client certificate (PKCS #12 or PEM)."""
    return data_dir() / "client-certificate"


class Store(JsonStore):
    def __init__(self, path=None):
        super().__init__(path or config_dir() / "account.json", Account, VERSION)


def certificates():
    """The saved client certificate and its password in the keyring."""
    return CertificateFile(certificate_path(), keyring.KEYRING)
