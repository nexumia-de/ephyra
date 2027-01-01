---
type: Concept
title: Uploads of videos on the phone
description: How Ephyra copies films, episodes, seasons and series that are only on the phone to a library of the server over WebDAV, asks Jellyfin for a scan, recognises them there and hands over the phone's watched state.
tags: [uploads, webdav, local-videos, jellyfin-api, matching]
resource: ../ephyra/videos/uploads.py
generated: { by: claude-code, at: 2027-01-01T21:45:00Z }
sources:
  - id: issue-74
    resource: https://github.com/nexumia-de/ephyra/issues/74
    title: Upload local films and episodes to the server
  - id: toolkit-uploads
    resource: ../../phosh-toolkit/docs/uploads.md
    title: The shared upload engine, its form and the server setup
  - id: jellyfin
    resource: https://github.com/jellyfin/jellyfin
    title: Jellyfin server at 17c3d43 (2026-12-22) - LibraryController, LibraryManager, LibraryStructureController, DtoService, ServerConfiguration, RefreshMediaLibraryTask
---

# Overview

Issue #74[^issue-74]. Jellyfin has no upload API, so the app writes into
the libraries' folders through a WebDAV folder the user sets up on the
server. Queue, retries, network condition and "never replace a file" are
phosh-toolkit's engine[^toolkit-uploads]; Ephyra decides what is sent,
under which name and what happens afterwards. The file on the phone
stays.

# For the user

- **Preferences → Library → Uploads → Upload Folder** (a page of its
  own, `preferences_uploads.UploadFolder`): address, user name and
  password, saved when the page or the dialog is left, not while typing,
  so nothing is sent to half an address. One that can't be used is not
  saved: the row says why and the dialog asks before it closes (#117). An
  empty address turns uploads off. The login is in the keyring
  (`upload-login`).
- **Upload to Server** on the page of a film or an episode that is only
  on the phone, **Upload Season / Show to Server** for all its episodes
  the server lacks (`detail_uploads.py`). It waits until the server has
  said which videos it has (`Offline.videos_matched`), so nothing is sent
  twice. Without an address it leads to the Upload Folder page.
- Progress on that page and above the downloads on the **Downloads**
  page (`uploads_group.py`), with Cancel; a stopped one says why and is
  tried again with a tap; a refused login shows a banner.
- **Preferences → Library → Uploads** also has the libraries and
  *Upload On* (any Wi-Fi by default, as downloads).

# The login

The keyring's unlock prompt blocks whoever asks, so the login is read and
written in a worker (#181,
[saving and the keyring](connection.md#saving-and-the-keyring)):

- **Uploads** (`videos/upload_login.py`): nothing is sent, and no folder is
  checked, before the login is known; an upload asked for earlier shows
  "Waiting for the keyring". Saving the upload folder reads it again, and
  only the last answer counts. After such a change a running upload starts
  again and stopped ones are tried again; the login read at the start of
  the app leaves stopped ones alone.
- **The page** fills itself when the keyring has answered;
  `UploadForm.unsaved` does not count that as a change.
- **Saving**: `UploadFolder.save()` only says whether the address can be
  used. Address and login are taken over together once the keyring is done:
  until then the account, its file and the queue keep the old ones, so a
  login never goes to the other address. The dialog may be closed meanwhile
  without a question. Of two saves the last one counts; the same one twice
  is written once. If another server was signed in to meanwhile, the address
  is dropped.
- When the account file can't be written, the row and the page (or a toast)
  say "not saved"; the new folder is used until the app ends, and the next
  setting that is saved writes it.

# The login and its address

A keyring whose unlock prompt is dismissed refuses to store and to remove:
a new login is then kept in memory until the app quits, and the keyring
still has the one from before. So that this one never goes to another
address (#189), the entry in the keyring names the upload address it was
stored for, next to user name and password. The rule is the toolkit's
(`upload_channel.Credentials.of()`, since `v0.34.0`, #199,
[how it works](../../phosh-toolkit/docs/uploads.md#the-login-and-its-address));
`videos/upload_keyring.py` adds when to ask the keyring at all and the
removal of a login left behind. What that means here:

- A login with another address than the account's counts as none, for the
  uploads and on the page. The user enters it again. That is also so when
  only the address was changed while the login could not be read, and when
  the account file could not be written after the login was stored.
- Logins of versions up to 0.8.0 have no address. One is used as long as
  the address stays as that version left it: `Account.set_upload_url()`
  notes every change in the account file (`upload_login_addressed`, a name
  the toolkit knows: it stays), and from then on a login without an address
  is not used. The entry is not rewritten before the next save, and older
  versions read the new ones. A mismatch such a version already left behind
  can't be recognised.
- A login left behind is removed at the next start of the uploads, when the
  keyring has just answered the question for it. Without an upload address
  the keyring is only asked when it answered the last question
  (`keyring.KEYRING.answers`): never with a prompt just for that. Not while
  the page is saving another login, which is in the keyring before the
  account has its address (`save_begins()`, `save_ended()`), and one that is
  stored during the removal waits for it (`keyring.KEYRING.clear_if()`).
- On the page a login of another address counts as unknown, like one the
  keyring did not give, not as none: a page opened while the one before
  still saves would otherwise remove the new login.

The address stands in the entry and not as a digest of the login in the
account file, as for the [token](connection.md#the-token-and-its-account):
a password can be guessed from its digest.

# The library

The first film and the first episode ask for the library
(`upload_library.py`): one of the server's film or series libraries (or
one without a type) and its **folder below the upload folder**, empty
when the upload folder is the library's own folder. The suggestion is the
name of the library's folder on the server (`GET
/Library/VirtualFolders`, administrators only[^jellyfin]), else the
library's name. Saved as `upload_libraries` in the account file.

The folder must be there: a `PROPFIND` checks it when it is chosen and
before each upload. The engine makes missing folders, and a mistyped name
would become a folder no library reads. Signing in to another server
forgets the address, the login and the libraries: they belong to the
server before. These requests do not go through
`Connection.call`, where a 401 signs the user out of Jellyfin.

# What is sent

`upload_plan.py` (pure): the names of
[downloads in a folder](downloads.md#a-folder-of-your-own)
(`offline/naming.py`) below the library's folder:

```
<library>/<Title> (<Year>)/<Title> (<Year>).mkv  .nfo  .eng.srt  .ger.forced.srt
<library>/<Series> (<Year>)/tvshow.nfo
<library>/<Series> (<Year>)/Season 01/<Series> S01E02 <Title>.mkv  .nfo  …
```

- A series the server has goes into the folder it has there (the last
  part of its `Path`), so it does not appear twice.
- `movie.nfo` is sent as `<name>.nfo`; only `.nfo` files the scan could
  read are sent. Posters are not: the server finds its own.
- The video is queued last, so a scan that sees it sees its `.nfo`.
- The files of all videos of a batch are queued with one write of the queue
  file (#133); one that several episodes share (`tvshow.nfo`) once.
- An `.nfo` or subtitle the server has in another version stays the
  server's, silently: its job counts neither as stopped nor as waiting
  until it is dropped from the queue, also after a restart. A video of that name with another length stops the
  upload: "… is on the server already".

Queue and `uploaded.json` ({entry id: path, time}) are in
`uploads/<account>/` in the data directory.

# On the server

`after_upload.py`, once per batch, when nothing more can be sent:

1. `POST /Library/Refresh`. It only queues the scan and answers at once,
   but cancels a running one[^jellyfin], hence one request per batch and
   no retry. It needs an administrator; on 403 Jellyfin's real-time
   monitoring (60 s after the last change) or its scan every 12 hours
   finds the file.
2. The [matching](local-videos.md#matched-to-the-server) runs again after
   15 s, 1, 2, 5, 15, 30 and 60 min until the server lists every uploaded
   video; later at each start and reconnect. A match hands over watched
   state, position and favourite as for any matched video.

A film the server names differently (a translated title), or whose year
the phone does not know, would never match by name. For uploads the end
of the server's path decides then (`Path` is in the answer for every
account[^jellyfin]): two libraries with the same path match none.

The button says "Uploaded" until the match, for a day at most; then the
video can be sent again (a file that is there is skipped).

# Limits

- Uploads run while the app runs, and start again from the first byte
  after a break[^toolkit-uploads]. So a running one goes on while the
  route to the server is looked for again, which happens with every
  change of the network and every request that timed out; it stops when
  the network is no longer allowed or no route is found.
- A series the server has in another library than the chosen one gets a
  second folder of the same name in the chosen library.
- If the app is closed between the last file and the request for the
  scan, the server finds the file by its own monitoring or scan.

# Tests

`tests/test_uploads.py` (names, matching by path, the queue against the
toolkit's `tests/lib/webdav_server.py`, hand-over, one scan per batch,
missing folder, a file that is there, refused login, network, restart)
and `tests/test_uploads_ui.py` (button, library dialog, Downloads page,
libraries in the preferences), `tests/test_preferences_ui.py` (the
Upload Folder page) and `tests/test_upload_folder_keyring_ui.py` (that page
with a keyring that waits like one behind its prompt, and with one that
refuses, `tests/prompting.py`). The demo server stands in for Jellyfin's scan: the test
adds the item. Not proven: a real Jellyfin, a real WebDAV server behind
the proxy, a real unlock prompt, and the phone ([owner checks](owner-checks.md#uploads-on-the-phone-issue-74)).

[^issue-74]: https://github.com/nexumia-de/ephyra/issues/74
[^toolkit-uploads]: ../../phosh-toolkit/docs/uploads.md
[^jellyfin]: https://github.com/jellyfin/jellyfin
