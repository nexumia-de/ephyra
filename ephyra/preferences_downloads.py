"""The Downloads page of the preferences: quality, network, space and
Smart Downloads (docs/downloads.md#preferences)."""
from gi.repository import Adw, Gtk
from phosh_toolkit import download_network, widgets

from ephyra import download_actions, preferences_folder, text
from ephyra.offline import quality, smart

NETWORKS = (
    (download_network.HOME, "Home Network Only"),
    (download_network.WIFI, "Any Wi-Fi"),
    (download_network.ANY, "Mobile Data Too"),
)
GB = 1_000_000_000
LIMITS = ((0, "No Limit"), (5 * GB, "5 GB"), (10 * GB, "10 GB"),
          (20 * GB, "20 GB"), (50 * GB, "50 GB"), (100 * GB, "100 GB"))
SCOPES = (("own", "Only Shows I Turn On"), ("next-up", "All Shows in Next Up"))


def combo(title, choices, current, on_change, subtitle=""):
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
        description="Original is the server’s file as it is; the server converts "
                    "the others while they download")
    choice = combo("Quality", [(k, quality.label(k)) for k in quality.keys()],
                   account.download_quality, set_account("download_quality"))
    # Below the title: at 360 px a size does not fit next to it.
    choice.set_use_subtitle(True)
    group.add(choice)
    group.add(combo("Download On", NETWORKS, account.download_network,
                    set_account("download_network")))
    page.add(group)
    page.add(preferences_folder.build(window, dialog))

    storage = Adw.PreferencesGroup(title="Storage")
    used = Adw.ActionRow(title="Used by Downloads")
    used.add_css_class("property")

    def show_used(*_):
        used.set_subtitle(text.size(offline.downloads.used()))

    download_actions.follow(offline.downloads, used, show_used)
    storage.add(used)
    storage.add(combo("Space Limit", LIMITS, account.download_limit,
                      set_account("download_limit")))
    page.add(storage)
    # An action, not a setting: a group of its own (toolkit P2, P7).
    actions = Adw.PreferencesGroup()
    remove = widgets.button_row("Remove All Downloads")
    remove.add_css_class("destructive-action")
    remove.connect("activated", lambda *_: download_actions.remove_all(
        window, dialog.add_toast))
    actions.add(remove)
    page.add(actions)

    smart_group = Adw.PreferencesGroup(
        title="Smart Downloads",
        description="Keep the next episodes of the shows you watch on this "
                    "device. Turn them on for a show on its page.")
    count = Adw.SpinRow.new_with_range(smart.COUNT_MIN, smart.COUNT_MAX, 1)
    count.set_title("Episodes to Keep")
    count.set_value(account.smart_count)
    count.connect("notify::value", lambda r, _p: set_account("smart_count")(int(r.get_value())))
    smart_group.add(count)
    smart_group.add(combo("Delete Watched Episodes",
                          list(smart.LABELS.items()), account.smart_delete,
                          set_account("smart_delete")))
    smart_group.add(combo("Shows", SCOPES, account.smart_scope,
                          set_account("smart_scope")))
    page.add(smart_group)
    return page
