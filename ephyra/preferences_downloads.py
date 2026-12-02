"""The Downloads page of the preferences: quality, network, space and
Smart Downloads (docs/downloads.md#preferences)."""
from gi.repository import Adw, Gtk
from phosh_toolkit import download_network

from ephyra import download_actions, text
from ephyra.offline import quality, smart

NETWORKS = (
    (download_network.HOME, "Home Network Only"),
    (download_network.WIFI, "Any Wi-Fi"),
    (download_network.ANY, "Mobile Data Too"),
)
GB = 1_000_000_000
LIMITS = ((0, "No Limit"), (5 * GB, "5 GB"), (10 * GB, "10 GB"),
          (20 * GB, "20 GB"), (50 * GB, "50 GB"), (100 * GB, "100 GB"))
SCOPES = (("own", "Only Series I Turn On"), ("next-up", "All Series in Next Up"))


def _combo(title, choices, current, on_change, subtitle=""):
    """A row choosing among (value, label) pairs."""
    row = Adw.ComboRow(title=title, subtitle=subtitle,
                       model=Gtk.StringList.new([label for _, label in choices]))
    values = [value for value, _ in choices]
    row.set_selected(values.index(current) if current in values else 0)
    row.connect("notify::selected", lambda r, _p: on_change(values[r.get_selected()]))
    return row


def build(window, dialog):
    """The page; `dialog` shows the toasts."""
    conn = window.connection
    account = conn.account
    offline = window.offline

    def set_account(attr):
        def apply(value):
            setattr(account, attr, value)
            conn.save()
            offline.downloads.update_allowed()
            if attr.startswith("smart"):
                offline.smart.later(0)
        return apply

    page = Adw.PreferencesPage(title="Downloads", icon_name="folder-download-symbolic")

    group = Adw.PreferencesGroup(
        title="Downloads",
        description="Original is the file as it is on the server. Converted "
                    "copies are made by the server while they download: "
                    + "; ".join(f"{quality.label(k)}: {quality.size_per_hour(k)}"
                                for k in quality.PRESETS) + ". A download never "
                    "starts when it would leave less than 500 MB free on the disk.")
    group.add(_combo("Quality", [(k, quality.label(k)) for k in quality.keys()],
                     account.download_quality, set_account("download_quality")))
    group.add(_combo("Download On", NETWORKS, account.download_network,
                     set_account("download_network")))
    page.add(group)

    storage = Adw.PreferencesGroup(title="Storage")
    used = Adw.ActionRow(title="Used by Downloads")
    used.add_css_class("property")

    def show_used(*_):
        used.set_subtitle(text.size(offline.downloads.used()))

    handler = offline.downloads.connect("changed", show_used)
    page.connect("destroy", lambda *_: offline.downloads.disconnect(handler))
    show_used()
    storage.add(used)
    storage.add(_combo("Space Limit", LIMITS, account.download_limit,
                       set_account("download_limit")))
    remove = Gtk.Button(label="Remove All Downloads", halign=Gtk.Align.CENTER)
    remove.add_css_class("pill")
    remove.add_css_class("destructive-action")
    remove.connect("clicked", lambda *_: download_actions.remove_all(
        window, dialog.add_toast))
    row = Adw.ActionRow()
    row.set_child(remove)
    storage.add(row)
    page.add(storage)

    smart_group = Adw.PreferencesGroup(
        title="Smart Downloads",
        description="Keep the next episodes of the series you watch on the "
                    "phone. Turn them on for a series on its page.")
    count = Adw.SpinRow.new_with_range(smart.COUNT_MIN, smart.COUNT_MAX, 1)
    count.set_title("Episodes to Keep")
    count.set_value(account.smart_count)
    count.connect("notify::value", lambda r, _p: set_account("smart_count")(int(r.get_value())))
    smart_group.add(count)
    smart_group.add(_combo("Delete Watched Episodes",
                           list(smart.LABELS.items()), account.smart_delete,
                           set_account("smart_delete")))
    smart_group.add(_combo("Series", SCOPES, account.smart_scope,
                           set_account("smart_scope")))
    page.add(smart_group)
    return page
