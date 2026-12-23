"""Which library of the server uploads go to and where its folder is in
the upload folder (docs/uploads.md#the-library): asked with the first
upload of a film or an episode, changed in Preferences → Library."""
import posixpath

from gi.repository import Adw, GLib, Gtk
from phosh_toolkit.connection_form import describe_error
from phosh_toolkit.form_message import FormMessage
from phosh_toolkit.http import HttpError

from ephyra.videos import upload_plan, uploads

TITLES = {"movies": "Library for Movies", "tvshows": "Library for Shows"}


def libraries(window, kind):
    """The server's libraries for films ("movies") or series
    ("tvshows"), and those for both."""
    return [v for v in window.offline.index.views
            if v.get("CollectionType") in (kind, None)]


def suggestion(library, folders):
    """The name of the library's folder on the server where the account
    may see it (`folders`: Jellyfin.library_folders()), else its name."""
    paths = folders.get(library["Id"]) or [library["Name"]]
    return posixpath.basename(paths[0].replace("\\", "/").rstrip("/"))


class LibraryDialog(Adw.Dialog):
    """`done()` is called once the choice is saved; `action` is the
    label of the button."""

    def __init__(self, window, kind, done, action="Save"):
        super().__init__(title=TITLES[kind], content_width=420)
        self.uploads, self.kind, self.done = window.offline.uploads, kind, done
        # Not `_closed`, by which the toolkit marks an emptied dialog.
        self.dismissed = False
        self.connect("closed", self._on_closed)
        self.libraries = libraries(window, kind)
        self._folders = {}
        chosen = self.uploads.library(kind)
        page = Adw.PreferencesPage()
        self.set_child(Adw.ToolbarView(content=page))
        self.get_child().add_top_bar(Adw.HeaderBar())
        group = Adw.PreferencesGroup(
            description="Uploads go to this library. The folder is the one the "
                        "library has inside the upload folder; leave it empty when "
                        "the upload folder is the library’s own folder.")
        self.row = Adw.ComboRow(title="Library", model=Gtk.StringList.new(
            [v["Name"] for v in self.libraries]))
        self.folder = Adw.EntryRow(title="Folder")
        group.add(self.row)
        group.add(self.folder)
        self.message = FormMessage(group)
        page.add(group)
        actions = Adw.PreferencesGroup()
        self.button = Gtk.Button(label=action, halign=Gtk.Align.CENTER)
        self.button.add_css_class("pill")
        self.button.add_css_class("suggested-action")
        self.button.connect("clicked", self._on_save)
        actions.add(self.button)
        page.add(actions)
        if not self.libraries:
            self.button.set_sensitive(False)
            self.message.show("The server has no library for these videos")
            return
        ids = [v["Id"] for v in self.libraries]
        if chosen and chosen["id"] in ids:
            self.row.set_selected(ids.index(chosen["id"]))
            self.folder.set_text(chosen["folder"])
            self._suggested = None      # the user's own: never replaced
        else:
            self._suggested = ""
            self._suggest()
        self.row.connect("notify::selected", self._on_library)
        self.folder.connect("changed", lambda *_: self.message.clear())
        window.connection.call(window.connection.jellyfin.library_folders, self._on_folders)

    @property
    def library(self):
        return self.libraries[self.row.get_selected()]

    def _suggest(self):
        """Fill in the folder unless the user typed one."""
        if self._suggested is not None and self.folder.get_text() == self._suggested:
            self._suggested = suggestion(self.library, self._folders)
            self.folder.set_text(self._suggested)

    def _on_library(self, *_):
        if self._suggested is None:
            # Another library than the saved one has another folder.
            self._suggested = self.folder.get_text()
        self._suggest()

    def _on_folders(self, folders, error):
        # Not an administrator (403) or no answer: the names have to do.
        if error is None and not self.dismissed:
            self._folders = folders
            self._suggest()

    def _on_closed(self, *_):
        self.dismissed = True

    def _on_save(self, *_):
        try:
            folder = upload_plan.clean_folder(self.folder.get_text())
        except uploads.webdav.UploadError as e:
            self.message.show(str(e), self.folder)
            return
        self.button.set_sensitive(False)

        def saved(error):
            if self.dismissed:
                return      # dismissed meanwhile: nothing is uploaded
            self.button.set_sensitive(True)
            if error is None:
                self.close()
                self.done()
            else:
                self.message.show(_reason(error), self.folder)
        self.uploads.set_library(self.kind, self.library, folder, saved)


def _reason(error):
    if isinstance(error, HttpError) and error.kind != uploads.AUTH:
        return describe_error(error)
    reason = uploads.describe(error)
    return reason[:1].upper() + reason[1:]


def row(window, kind):
    """The library's row in the preferences; opens the dialog."""
    uploads_ = window.offline.uploads
    found = Adw.ActionRow(title=TITLES[kind], activatable=True)
    found.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))

    def update():
        chosen = uploads_.library(kind)
        found.set_subtitle(GLib.markup_escape_text(
            "Not chosen" if chosen is None else
            f"{chosen['name']} · " + (f"folder “{chosen['folder']}”" if chosen["folder"]
                                      else "the upload folder itself")))
        found.set_sensitive(uploads_.configured)

    found.connect("activated", lambda *_: LibraryDialog(
        window, kind, lambda: None).present(found))
    return found, update
