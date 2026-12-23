"""The main menu's button, for the header of the library and of the pages
before the sign-in."""
from gi.repository import Gio, Gtk

from ephyra import NAME


def main_menu_button(preferences=True):
    """`preferences=False` leaves out Refresh and Preferences: they need
    an account."""
    menu = Gio.Menu()
    if preferences:
        menu.append("_Refresh", "app.refresh")
        menu.append("_Preferences", "app.preferences")
    menu.append("_Report a Problem…", "app.report-problem")
    menu.append("_What's New", "app.whats-new")
    menu.append(f"_About {NAME}", "app.about")
    button = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                            primary=True, tooltip_text="Main Menu")
    button.update_property([Gtk.AccessibleProperty.LABEL], ["Main Menu"])
    return button
