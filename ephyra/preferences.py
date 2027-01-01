"""Preferences: playback quality per route, playback behaviour and the
question about unsaved changes; the other pages are in the modules
preferences_*.py."""
from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.style import style_row

from ephyra import preferences_downloads, preferences_library, settings
from ephyra.preferences_connection import ConnectionPage
from ephyra.preferences_uploads import UploadFolder


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title="Preferences")
        self.window = window
        conn = window.connection
        account = conn.account

        self.closed = False
        self._question = None

        general_page = Adw.PreferencesPage(
            title="General", icon_name="preferences-system-symbolic")
        appearance = Adw.PreferencesGroup(title="Appearance")
        self.style_row = style_row(account.style, self._on_style)
        appearance.add(self.style_row)
        general_page.add(appearance)
        quality = Adw.PreferencesGroup(
            title="Streaming Quality",
            description="Above this bitrate the server converts videos. "
                        "Original plays the file as it is when this "
                        "device can decode it.")
        names = Gtk.StringList.new([name for _, name in settings.QUALITIES])
        for attr, title in (("quality_home", "At Home"),
                            ("quality_away", "Away")):
            row = Adw.ComboRow(title=title, model=names)
            values = [value for value, _ in settings.QUALITIES]
            current = getattr(account, attr)
            row.set_selected(values.index(current) if current in values else 0)
            row.connect("notify::selected", self._on_quality, attr, values)
            quality.add(row)
        general_page.add(quality)
        playing = Adw.PreferencesGroup(title="Playback")
        self.auto_next_row = Adw.SwitchRow(
            title="Play Next Episode Automatically",
            subtitle="Count down at the credits, then start the next episode",
            active=account.auto_next)
        self.auto_next_row.connect("notify::active", self._on_switch, "auto_next")
        playing.add(self.auto_next_row)
        self.screen_off_row = Adw.SwitchRow(
            title="Keep Playing With Screen Off",
            subtitle="Otherwise videos pause when the screen turns off",
            active=account.play_screen_off)
        self.screen_off_row.connect("notify::active", self._on_switch,
                                    "play_screen_off")
        playing.add(self.screen_off_row)
        general_page.add(playing)
        # General first: style and quality change more often than the
        # connection.
        self.add(general_page)
        self.add(preferences_downloads.build(window, self))
        self.upload_folder = UploadFolder(window, self)
        self.library_page = preferences_library.build(window, self.upload_folder)
        self.add(self.library_page)
        self.connection_page = ConnectionPage(window, self, self._on_sign_out)
        self.form = self.connection_page.form
        self.add(self.connection_page)
        self.connect("close-attempt", self._on_close_attempt)
        self.connect("closed", self._on_closed)
        self.connect("notify::visible-page", self.drop_text_focus)

    def drop_text_focus(self, *_):
        # When the focus was inside the page left behind, the view stack
        # moves it to the first widget of the new page: on Connection the
        # Server Address, with its text selected and the on-screen
        # keyboard over the page (#51, adaptive rule 11). The move also
        # selects the whole text, which stays highlighted without focus.
        focus = self.get_focus()
        if isinstance(focus, Gtk.Editable):
            self.set_focus(None)
            position = focus.get_position()
            focus.select_region(position, position)

    def show_uploads(self):
        """Open at the page of the upload folder."""
        self.set_visible_page(self.library_page)
        self.upload_folder.open()

    def toast(self, message):
        self.add_toast(Adw.Toast(title=GLib.markup_escape_text(message)))

    def _on_style(self, style):
        self.window.connection.account.style = style
        self.window.connection.save()

    def _on_quality(self, row, pspec, attr, values):
        setattr(self.window.connection.account, attr, values[row.get_selected()])
        self.window.connection.save()

    def _on_switch(self, row, pspec, attr):
        setattr(self.window.connection.account, attr, row.get_active())
        self.window.connection.save()

    @property
    def waiting(self):
        """The server is still asked about the connection, or the keyring
        keeps a form's values: it stays until the answer
        (docs/closed-pages.md)."""
        return (self.connection_page.asking or self.connection_page.keeping
                or self.upload_folder.keeping)

    # --- unsaved changes (docs/design.md) ----------------------------

    def update_can_close(self):
        if self.closed:
            return
        self.set_can_close(not (self.connection_page.unsaved
                                or self.upload_folder.unsaved))
        if self._question is not None and self.get_can_close():
            # The server answered while the question was open: everything
            # is being saved, so Discard would be a lie.
            question, self._question = self._question, None
            question.force_close()
            self.force_close()

    def _on_closed(self, *_):
        self.closed = True

    def _on_close_attempt(self, *_):
        # The upload folder saves by itself, unless its address is wrong.
        if self.upload_folder.save() and not self.connection_page.unsaved:
            self.force_close()
            return
        if self._question is not None:
            return
        self._question = dialog = Adw.AlertDialog(
            heading="Save Changes?",
            body="Changes to the connection are not saved yet."
            if self.connection_page.unsaved else
            "Changes to the upload folder are not saved yet.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("discard", "Discard")
        dialog.set_response_appearance("discard",
                                       Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.add_response("save", "Save")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_close_response)
        dialog.present(self)

    def _on_close_response(self, _dialog, response):
        if self.closed:
            return
        self._question = None
        if response == "discard":
            self.force_close()
        elif response == "save":
            if not self.upload_folder.save():
                self.show_uploads()
            elif self.connection_page.unsaved:
                self.connection_page.save(self._on_saved_to_close)
            else:
                self.force_close()

    def _on_saved_to_close(self, saved):
        if saved:
            self.force_close()
        else:
            # The reason is in the form.
            self.pop_subpage()
            self.set_visible_page(self.connection_page)

    def _on_sign_out(self, *_):
        dialog = Adw.AlertDialog(
            heading="Sign Out?",
            body="You need your password to sign in again. The server address, "
                 "certificate and upload folder stay.")
        if self.connection_page.unsaved:
            dialog.set_body(dialog.get_body() + " Unsaved changes are discarded.")
        dialog.add_response("cancel", "Cancel")
        offline = self.window.offline
        if offline is not None and offline.downloads.has_downloads():
            # Downloads stay for the next sign-in of this account unless
            # the user takes them away (docs/downloads.md#on-disk).
            dialog.set_body(dialog.get_body() + " Downloads stay on this device "
                            "for your next sign-in to this server.")
            dialog.add_response("remove", "Remove Downloads Too")
            dialog.set_response_appearance("remove",
                                           Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.add_response("sign-out", "Sign Out")
        dialog.set_response_appearance("sign-out",
                                       Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", self._on_sign_out_response)
        dialog.present(self)

    def _on_sign_out_response(self, dialog, response):
        if response not in ("sign-out", "remove"):
            return
        if response == "remove":
            downloads = self.window.offline.downloads
            for removal in downloads.remove_all():
                downloads.commit(removal)
        self.window.connection.sign_out()
        self.force_close()
        self.window.show_setup()

