"""Connect and sign in: the server address and the client certificate,
then Connect; the home network is optional and folded away below it
(setup_home.py, docs/connection.md). The connection form
(phosh_toolkit.connection_form) is also the "Connection" page of the
preferences."""
from gi.repository import Adw, GLib, Gtk
from phosh_toolkit import closing
from phosh_toolkit.connection_form import ConnectionForm, describe_error
from phosh_toolkit.form_message import FormMessage
from phosh_toolkit.widgets import weakly

from ephyra import USER_AGENT, connection, settings
from ephyra.main_menu import main_menu_button
from ephyra.setup_home import HomeNetworkSection


def connection_form(window, account):
    return ConnectionForm(
        window, account, settings.certificates(), connection.probe_with,
        USER_AGENT,
        server_description="The address you use to reach Jellyfin from anywhere",
        home_description="On these Wi-Fi networks Home Cinema talks to the server "
                         "directly. Leave the local address empty to always "
                         "use the server address.")


def not_saved(error):
    """Why the connection could not be saved; an OSError's own text has the
    path of the file in it."""
    return f"Connection not saved: {getattr(error, 'strerror', None) or error}"


def _busy_button(label):
    button = Gtk.Button(label=label, halign=Gtk.Align.CENTER, margin_top=12)
    button.add_css_class("pill")
    button.add_css_class("suggested-action")
    return button


def _header_bar(**properties):
    """With the main menu: Report a Problem is needed most by someone who
    can't get past these pages (#119)."""
    header = Adw.HeaderBar(**properties)
    header.pack_end(main_menu_button(preferences=False))
    return header


class SetupPage(Adw.NavigationPage):
    """First page: where the server is. Connect is in view without
    scrolling at 360×720 (#119)."""

    def __init__(self, window):
        super().__init__(title="Connect to Jellyfin", tag="setup")
        self.window = window
        conn = window.connection
        self.form = connection_form(window, conn.account)
        self.form.reading.then(conn.forget_left_token)
        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(Gtk.Image(icon_name=window.app_icon, pixel_size=64))
        title = Gtk.Label(label="Welcome to Home Cinema", wrap=True,
                          justify=Gtk.Justification.CENTER)
        title.add_css_class("title-1")
        box.append(title)
        description = Gtk.Label(label="Watch your Jellyfin library on this "
                                      "device", wrap=True,
                                justify=Gtk.Justification.CENTER)
        box.append(description)
        intro.add(box)
        page.add(intro)
        page.add(self.form.server)
        actions = Adw.PreferencesGroup()
        self.button = _busy_button("Connect")
        self.button.connect("clicked", self._on_connect)
        actions.add(self.button)
        page.add(actions)
        self.home = HomeNetworkSection(self.form)
        for group in self.home.groups:
            page.add(group)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(_header_bar(show_title=False))
        self.set_child(view)
        # Weakly: the page holds the form (docs/closed-pages.md).
        self.form.remote.connect("entry-activated", weakly(self._on_connect))
        self.connect("map", lambda *_: GLib.idle_add(self._unfocus))

    def _unfocus(self):
        # GTK focuses the first field when the window opens: the on-screen
        # keyboard would cover the page before anyone taps it.
        focus = self.window.get_focus()
        if isinstance(focus, Gtk.Editable) and focus.is_ancestor(self):
            self.window.set_focus(None)
        return GLib.SOURCE_REMOVE

    def _on_connect(self, *_):
        def done(answers, http):
            if closing.closed(self):
                return      # signed in meanwhile
            self.button.set_sensitive(True)
            if answers is None:
                return
            info = self.form.answer(answers)
            url = self.form.reachable_url(answers)
            self.window.connection.jellyfin.http.certificate = http.certificate
            self.window.connection.jellyfin.http.cookies = http.cookies
            self.window.nav.push(SignInPage(self.window, self.form, info, url))

        if self.form.check(done):
            self.button.set_sensitive(False)


class SignInPage(Adw.NavigationPage):
    def __init__(self, window, form, info, url):
        name = info.get("ServerName") or "Jellyfin"
        super().__init__(title="Sign In", tag="sign-in")
        self.window, self.form, self.info, self.url = window, form, info, url
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title=GLib.markup_escape_text(name),
            description=f"Jellyfin {info.get('Version', '')}".strip())
        self.user = Adw.EntryRow(title="User Name",
                                 text=window.connection.account.user_name)
        self.password = Adw.PasswordEntryRow(title="Password")
        group.add(self.user)
        group.add(self.password)
        self.message = FormMessage(group)
        page.add(group)
        actions = Adw.PreferencesGroup()
        self.button = _busy_button("Sign In")
        self.button.connect("clicked", self._on_sign_in)
        actions.add(self.button)
        page.add(actions)
        self.password.connect("entry-activated", self._on_sign_in)
        for row in (self.user, self.password):
            row.connect("changed", lambda *_: self.message.clear())
        self.user.connect("entry-activated", lambda *_: self.password.grab_focus())
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(_header_bar())
        self.set_child(view)
        self.connect("shown", lambda *_: self.user.grab_focus())

    def _on_sign_in(self, *_):
        user = self.user.get_text().strip()
        if not user:
            self.message.show("Enter your user name", self.user)
            return
        conn = self.window.connection
        self.button.set_sensitive(False)

        def done(_result, error):
            if error is None:
                conn.load_certificate(loaded)
            elif not closing.closed(self):      # went back meanwhile
                self.button.set_sensitive(True)
                if isinstance(error, OSError):
                    self.message.show(not_saved(error))
                else:
                    self.message.show(describe_error(error), self.password)

        def loaded():
            conn.resolve()
            self.window.show_library()

        connection.sign_in(conn, self.url, user, self.password.get_text(), done,
                           lambda then: self.form.apply(conn.account, then))
