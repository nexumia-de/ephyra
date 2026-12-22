"""Every symbolic icon Ephyra names exists in the Adwaita icon theme.

A missing name shows GTK's "missing image" box (issue #48:
`emblem-favorite-symbolic` on the favourite button). The theme checked is
the host's Adwaita; the Flatpak runs the GNOME runtime's, which can be
newer (docs/design.md, review checklist)."""
import re
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1] / "ephyra"
NAME = re.compile(r"""["']([a-z0-9-]+-symbolic(?:-rtl)?)["']""")


def used_icons():
    names = {}
    for path in sorted(SOURCE.rglob("*.py")):
        for name in NAME.findall(path.read_text()):
            names.setdefault(name, path.relative_to(SOURCE.parent))
    return names


def test_source_names_icons():
    assert "starred-symbolic" in used_icons()


def test_every_icon_is_in_adwaita():
    Gtk.init()
    theme = Gtk.IconTheme(display=Gdk.Display.get_default(),
                          theme_name="Adwaita")
    missing = {name: str(path) for name, path in used_icons().items()
               if not theme.has_icon(name)}
    assert not missing, f"icons not in Adwaita: {missing}"
