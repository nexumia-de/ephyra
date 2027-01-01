"""What the window shows at the start until the keyring has answered, maybe
only after its unlock prompt, and when it could not be asked
(docs/connection.md#the-start-and-sign-out)."""
from gi.repository import Adw, GLib, Gtk
from phosh_toolkit import closing
from phosh_toolkit.widgets import loading_page, weakly

from ephyra.main_menu import main_menu_button

# Milliseconds before the spinner shows: an unlocked keyring answers sooner,
# and the page would only flash.
PATIENCE = 400


class StartPage(Adw.NavigationPage):
    """`retry()` asks the keyring again, `sign_in()` opens the setup page."""

    def __init__(self, window, retry, sign_in):
        super().__init__(title=window.app_name, tag="start")
        self._retry, self._sign_in = retry, sign_in
        self.stack = Gtk.Stack()
        self.stack.add_named(Gtk.Box(), "blank")
        self.stack.add_named(_waiting(), "waiting")
        self.try_again = _button("Try Again", weakly(self._on_try_again))
        self.try_again.add_css_class("suggested-action")
        self.sign_in_again = _button("Sign In Again", weakly(self._on_sign_in))
        self.stack.add_named(_failed(self.try_again, self.sign_in_again), "failed")
        header = Adw.HeaderBar(show_title=False)
        header.pack_end(main_menu_button(preferences=False))
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        self.set_child(view)
        GLib.timeout_add(PATIENCE, weakly(self._on_slow))

    def _on_slow(self):
        if not closing.closed(self) \
                and self.stack.get_visible_child_name() == "blank":
            self.stack.set_visible_child_name("waiting")

    def show_failed(self):
        self.stack.set_visible_child_name("failed")

    def _on_try_again(self, *_):
        self.stack.set_visible_child_name("waiting")
        self._retry()

    def _on_sign_in(self, *_):
        self._sign_in()


def _waiting():
    page = loading_page()
    page.set_description("Waiting for the keyring")
    return page


def _failed(*buttons):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                  halign=Gtk.Align.CENTER)
    for button in buttons:
        box.append(button)
    return Adw.StatusPage(
        icon_name="dialog-password-symbolic", title="Can\u2019t Open the Keyring",
        description="Your sign-in is kept there. Try again and unlock the "
                    "keyring, or sign in again.", child=box)


def _button(label, clicked):
    button = Gtk.Button(label=label)
    button.add_css_class("pill")
    button.connect("clicked", clicked)
    return button
