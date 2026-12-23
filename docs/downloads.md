---
type: Concept
title: Downloads and offline mode
description: How Ephyra keeps movies and episodes on the phone and plays them without the server - the Jellyfin endpoints used, the files on disk, quality and network defaults, the offline pages, sending watched state back, and Smart Downloads.
tags: [downloads, offline, smart-downloads, jellyfin-api, playback]
resource: ../ephyra/offline/
generated: { by: claude-code/5.5, at: 2026-12-02T18:00:00Z }
sources:
  - id: jellyfin
    resource: https://github.com/jellyfin/jellyfin
    title: Jellyfin server at 9514e36 (2026-12-01), Jellyfin.Api/Controllers - read with git, the API hosts are blocked
  - id: issue-41
    resource: https://github.com/nexumia-de/ephyra/issues/41
    title: Offline mode overview and the decisions of 2026-11-30
  - id: issue-72
    resource: https://github.com/nexumia-de/ephyra/issues/72
    title: Download folder with readable names
  - id: toolkit-downloads
    resource: ../../phosh-toolkit/docs/downloads.md
    title: The shared download engine
---

# Overview

A movie or an episode can be downloaded, watched without a connection,
and what was watched is sent to the server when it is back. Series can
keep their next episodes on the phone by themselves (Smart Downloads).
The engine that fetches files (queue, `Range` resume, hidden `.<name>.part` then
rename, room accounting, retry with backoff, network condition) is
phosh-toolkit's, shared with Nauta[^toolkit-downloads]; Ephyra decides
what to fetch and owns the index, the pages and the player's side. The
defaults are those of the shared
[decision](../../phosh-toolkit/docs/decisions/download-defaults.md);
Ephyra's own choices are in the [decision record](decisions/downloads.md).

Code: `ephyra/offline/` (no GTK except `manager`, which uses GLib) and
`downloads_page.py`, `detail_downloads.py`, `download_actions.py`,
`preferences_downloads.py` for the widgets.

# Server facts

Read in the server source[^jellyfin]; all exist in 10.9 and newer.

| What | Endpoint | Notes |
|---|---|---|
| Original file | `GET /Items/{id}/Download` | Needs the user's *Allow media downloading* policy (`Policies.Download`); `BaseItemDto.CanDownload` says whether this user may. Range requests work (`File(..., enableRangeProcessing)`). |
| Converted copy | `GET /Videos/{id}/stream.mp4?videoCodec=h264&audioCodec=aac&videoBitRate=…&maxHeight=…&mediaSourceId=…&deviceId=…&playSessionId=…` | A live conversion: no length, not resumable. `DELETE /Videos/ActiveEncodings?deviceId&playSessionId` stops the encoder afterwards, and when the user cancels or removes an unfinished converted download. |
| Text subtitles | `GET /Videos/{id}/{mediaSourceId}/Subtitles/{index}/0/Stream.srt` | Only text subtitles; picture subtitles (PGS, DVD) cannot be had as SRT and are not available offline. |
| Images | `GET /Items/{id}/Images/{type}?tag=…&maxWidth=…` | Poster, thumb and backdrop of the item and, for an episode, of its series. |
| Next episodes | `GET /Shows/{seriesId}/Episodes?startItemId&isMissing=false&limit` | In order across seasons. |
| Next Up | `GET /Shows/NextUp?seriesId` | |
| User data | `GET /UserItems/{id}/UserData`, `POST /UserItems/{id}/UserData` (`UpdateUserItemDataDto`: `PlaybackPositionTicks`, `Played`, `LastPlayedDate`), `POST /UserPlayedItems/{id}?datePlayed=`, `DELETE /UserPlayedItems/{id}` | |

The token travels as the `Authorization` header like every call; the
engine gets a request function from `Jellyfin.open_download()` and never
sees it. No URL holds a token.

**Not verified** against a real server: that a converted
`stream.mp4` is seekable in GStreamer (it is a fragmented MP4 written
while converting), and the `Range`/`ETag` behaviour of a real
`Download`. Both are on the [owner checks](owner-checks.md).

# On disk

`$XDG_DATA_HOME/ephyra/downloads/<hash of server id and user id>/` (in
the Flatpak `~/.var/app/de.nexumia.Ephyra/data/`, so no new permission);
another server or another account on the same server never shares
files, queue or progress with this one, so watched state recorded
offline can only be sent with the account it belongs to.

**Signing out** keeps the downloads for the next sign-in of the same
account; when there are downloads, the sign-out dialog also offers
**Remove Downloads Too** (removed at once; the outbox stays and is sent
after the next sign-in of that account).

| Path | Content |
|---|---|
| `index.json` | One record per download (id, type, series, quality, smart flag, files and which are done, user data, segments, next episode id), the libraries and the series/season items the offline pages show, the smart settings per series. Mode 600, written atomically. |
| `items/<hash>/item.json` | The item as `GET /Items/{id}` answered, without user data. |
| `items/<hash>/<hash>.mkv` | The media file; `.<name>.part` (hidden, with `.part.json`) while it downloads. |
| `items/<hash>/<hash>.srt` | A text subtitle. |
| `images/<hash>.jpg` | A poster or backdrop; shared by the episodes of a series, deleted with the last user. |
| `queue.json`, `queue-images.json` | The media engine's queue and the image engine's (files in progress); before the folder option `queue.json` held the images too, they move over at the next start. |
| `offline-progress.json` | The outbox (below). |

In the app's own directory file names are hashes of server ids, so server
data never chooses a path; in a [folder of your own](#a-folder-of-your-own)
they are readable names made by `safe_name()`. The index is the intent, the queue the progress: after a restart
the files of records that are not complete are queued again, all with one
write of each queue file (`Engines.add_many`, #133), and a
download whose record is gone is deleted (`Index.forget_orphans`). An
`index.json` that cannot be read is kept as `index.bad`, and while it is
there no file counts as an orphan: a lost index never deletes the
downloads. *Remove All Downloads* removes `index.bad`, so the next start
cleans up.

# A folder of your own

**Preferences → Downloads → Download Folder** (issue #72)[^issue-72]:
*In the App* (default) or a folder chosen with the file chooser portal
(`phosh_toolkit.folder_row.FolderRow`, saved as `download_folder` in the
account file). The setting is for downloads and Smart Downloads alike. The
engine part is the toolkit's `external` download root
([folders](../../phosh-toolkit/docs/folders.md)).

- **Permissions**: none added to the manifest. A folder from
  `Gtk.FileDialog` is a document portal path
  (`/run/user/<uid>/doc/<id>/<name>`), read-write and valid after a
  restart; Ephyra keeps it as given and never resolves it. (`xdg-videos:ro`
  is only for the video folders of #73.)
- **What goes where**: videos and text subtitles in the folder; posters,
  backdrops, `item.json`, `index.json`, queues and the outbox stay in the
  app's directory, so the folder holds media files only. Two engines
  (`offline/engines.py`): media into the folder, images into the app.
- **Names** (`offline/naming.py`), as Jellyfin and Kodi name local media:

  | | Path below the folder |
  |---|---|
  | Movie | `Movies/<Title> (<Year>)/<Title> (<Year>).<ext>` |
  | Episode | `Shows/<Series> (<Year>)/Season <NN>/<Series> S<NN>E<NN> <Episode>.<ext>` (`S01E01-E02` for a double episode, `Season 00` for specials) |
  | Subtitle | `<video name>.<language>[.forced].srt` beside the video (`und` without a language) |

  No year: the part is left out. Names are cut and cleaned by the toolkit's
  `safe_name()` (FAT-safe, at most 240 bytes). A name that is taken, by
  another download or by a file that is there, gets ` (2)`, case-insensitive;
  the subtitles follow the video's final name, a subtitle that collides gets
  its stream index (`.eng.3.srt`). The year of an episode's series comes from
  the series item fetched with the download. The chosen paths are stored
  in the record and reused after a restart, never computed again.
- **Index**: every record has `home` (the folder its media file and
  subtitles are in, `""` for the app's directory) and `streams`
  (subtitle path to stream index); files are paths relative to `home`.
  Records from before have no `home` and keep working unchanged: nothing
  is migrated at start. Existing downloads stay in the app until the user
  moves them.
- **Changing the folder** (`offline/download_folder.py`): downloads that
  are not finished are cancelled and start again under new names in the
  new folder (finished subtitles of them are deleted). Finished ones stay
  where they are and play from there; when there are any, a dialog offers
  **Move Downloads** or **Keep Them**. Moving (`offline/relocate.py`)
  copies in a worker thread, one download after another, and checks the
  room first (`RESERVE` 500 MB). The toolkit's
  `download_publish.copy_new()` (from `v0.17.0`) copies each file through
  a hidden `.<name>.part` (mode 600) that is synced to the disk before it
  gets its name, so the old file is deleted only when a power cut can no
  longer harm the copy; it never replaces a file and makes no folder
  above the download folder. An error (card full or gone, name taken)
  stops the move, removes the unfinished copy and leaves the rest where
  it is.
  Choosing *In the App* again offers the same move back.
- **Removing** deletes only the files Ephyra wrote and then the folders
  that became empty, up to but never including the download folder
  itself; a file of the user's in the same folder keeps its folder.
  Orphan cleanup (`forget_orphans`) only looks at the app's directory,
  never at the user's folder. *Remove All Downloads* does the same per
  record; `remove_all()` of the toolkit is not used.
- **Space**: the space limit and the 500 MB reserve are measured on the
  folder's file system; "Used by Downloads" counts the app's directory
  plus the bytes of Ephyra's own files in the folder (`Index.bytes_in`),
  not what else the folder holds.
- **The folder is gone** (card taken out, grant revoked): a download that
  is running or queued blocks the engine with a `folder` error and the
  Downloads page shows a banner "The download folder is not there ·
  downloads wait until it is back" with Try Again; the queue is kept and
  nothing is created on the phone. Finished downloads there count as
  not downloaded (state `unavailable`, "Not available · the download
  folder is not there", not listed offline, no Play); the detail page
  button reads "Remove Download" with that line below it and removes the
  record. When a
  drive is mounted (`Gio.VolumeMonitor`) a blocked queue goes on by
  itself, otherwise Try Again does it.
- **Not verified** on a real microSD card (FAT/exFAT, portal path):
  the task "On the phone" of #72 is on the [owner checks](owner-checks.md).

# Quality, network, space

- **Quality** (preferences): Original (default); 1080p (8 Mbit/s),
  720p (4 Mbit/s) and 480p (1.5 Mbit/s) are converted by the server. The
  choices name the size instead of the bit rate, "720p · ~1.9 GB per
  hour" (#120). Where
  the account may not download originals (`CanDownload` false) the app
  says so once and uses 720p. Existing downloads keep their quality.
- **Download On**: Home Network Only / Any Wi-Fi (default) / Mobile Data
  Too, evaluated by `download_network.allowed()` on every route or
  network change. Streaming is not affected.
- **Space**: the preferences show the space used and Remove All
  Downloads (a row in a group of its own; acts at once, Undo toast; the
  files go when the toast is gone). Space limit: none by default, or 5–100 GB; a download never
  starts when it would leave less than 500 MB free.

# A movie, an episode

The button on the page (`detail_downloads.item_controls`) names what a tap
does: "Download", "Downloading 35 %" (cancels), "Download Stopped · Try
Again", "Remove Download". Under the last one a dimmed line says what is
there: "On this device · 1.2 GB" (#113; before, the button read
"Downloaded" and one tap removed the file).

# A season

`offline/summary.py` turns the states of the episodes into one, for the
season button and for a series on the Downloads page (#113):

| Episodes | Button | Tap |
|---|---|---|
| at least one not asked for | Download Season | downloads the missing ones; an error is shown once |
| one waits or runs | Downloading 2 of 6 (2 are finished) | takes away those not finished, with Undo |
| the rest stopped | Download Stopped · Try Again | tries the stopped ones again; the question for a new name comes for one at a time |
| all finished | Remove Season Downloads | removes them, with Undo |

A download the user asked for counts as waiting from the tap on, while the
server is still asked for its details (`Downloads._adding`); removing it
then only stops it from being added, and Undo of a cancelled season asks
for it again. Each episode row, also in Next Up on
the series page, has its state after the run time ("43 min · On this
phone", "43 min · Downloading 40 %", "43 min · Waiting"), from
`download_actions.status` like the rows of the Downloads page but without
"tap to …": a tap opens the episode here.

# The Downloads page

Uploads in the queue are listed above the downloads ([uploads](uploads.md)).

Home, Downloads and the libraries are in the sidebar (Ctrl+D opens
Downloads). Movies are listed under "Movies", series with their episodes
under "Shows", both sorted by name; a heading without downloads is left
out. Each has size or progress ("Downloading 35 %", "Waiting for a
network that is allowed", "Failed: … · tap to try again"); smart
downloads say so under their name ("46 min · 1.2 GB · Smart", #127) and a series with Smart Downloads shows "3
of 3 kept". Until all its downloads are finished a series says instead
"4 episodes · 1 of 4 done", with "· 1 stopped" for failed or paused ones. A banner says when the queue waits for a sign-in or when
smart downloads paused because the space limit was reached.

With a download folder (toolkit `v0.13.1`) a finished file is never put
over another one: if a file with that name turns up while the download
runs, the job ends `failed` with the error `exists` (the complete part
stays) and the row says "Failed: a file with this name is already there ·
tap to choose". Tapping it opens "File Already There" with **Save Under a
New Name**: `Downloads.save_under_new_name` removes the record and the
queued files, but never the user's file or the shared posters, and adds the
item again, which picks a free name (" (2)"). The file in the way is the user's: removing, cancelling, Remove All and
the Undo of a removal never delete it (`Removal.kept`, `taken_names`), and
the hidden part goes with the cancelled job. A file that is there before the
job starts is taken for the download itself (toolkit `_download`).

# Offline mode

With no route to the server (`Connection` state *Offline*) and at least
one download the app starts on Downloads. A banner says "Offline ·
Showing downloads" with Try Again. The libraries stay in the sidebar
(remembered from the last visit) but are disabled with the tooltip "Not
available offline", as are giving a star and downloading. **Favorites**
shows the starred ones among what is on the phone; the star of a
downloaded show is kept up to date in the index whenever the server
names it (`Index.note_star`). **Search** finds
the downloads and the videos of the video folders by name
([local videos](local-videos.md#search)).

- **Home** shows a "Downloaded" row (movies, and the next unwatched
  downloaded episode of each series) whenever there are downloads,
  online too, there after Continue Watching and Next Up
  ([two lines, then Show All](design.md)).
- **Detail pages** of downloaded items, their series and seasons come
  from the index through `Catalog`, which answers like the `Jellyfin`
  methods the pages call. Seasons list only downloaded episodes.
- When the route is back the banner goes, the libraries load and the
  outbox is sent.

# Playing a download

`PlayerPage.prepare()` asks `local.stream_for()`: a downloaded item
plays from its file (`file://` into `playbin3`) also when online, which
saves data and the server's work. A `LocalStream` has the file's
tracks; subtitles are only the downloaded SRT files, read from disk.
There is no PlaybackInfo and no media proxy. Online, progress and stop
are reported as usual; offline nothing is sent. Segments (Skip Intro,
credits) come from the record. At the end the up-next card offers the
next episode only if it is downloaded too (offline); otherwise a toast
says "Next episode not downloaded".

# Watching offline

Every stop of the player updates the local user data (so badges and
resume positions are right offline) and, when the server cannot be
reached or the report fails, writes an entry into the outbox
(`offline-progress.json`): one entry per item, the newest, with the kind
(`position`, `played`, `unplayed`), the position in ticks and the time
it happened (UTC). Mark as Watched/Unwatched on a downloaded item works
offline through the same outbox.

- Played from 90 % or at the end, no resume position in the first 5 %,
  as the server counts. Stopping earlier never makes a watched item
  unwatched (`UserDataManager.UpdatePlayState` does not either): a
  `position` entry sends `PlaybackPositionTicks` and `LastPlayedDate`
  without `Played`.
- When the route is back (and after each reconnect) the entries are
  sent oldest first; an entry is removed only after the server answered
  2xx.
- **Conflict rule**: before sending, `GET /UserItems/{id}/UserData`; if
  the server's `LastPlayedDate` is later than the entry (watched on the
  TV meanwhile) the entry is dropped. Newer wins, per item. A 404 or
  another refusal drops the entry; a network error, a login to fix or a
  `5xx`/`408`/`429` stops the run and keeps the rest.
- Watched state sent with `datePlayed`, so the server records when it
  was watched, not when the phone came back.
- Undo of a mark made offline puts back the entry that waited before, or
  none; when the mark was sent meanwhile it tells the server (next section).
- Nothing is sent to another server: the outbox is part of one
  server's downloads.
- The local copy is also updated from the server's answers whenever
  pages load or smart downloads run, except for items with an entry
  still in the outbox: what waits for the server is newer.

# Taking a mark back

Undo after a played mark ([visual design](design.md) rule 6), from
Jellyfin's source at v10.10.7[^marks]; tested with the demo server, which
follows these rules, not with a real one:

- `POST` and `DELETE /UserPlayedItems/{id}` of a series or season run
  over every episode inside (`Folder.MarkPlayed`, `MarkUnplayed`). Played
  sets the position to 0 and a missing `LastPlayedDate` to now; unplayed
  clears position, date and `PlayCount`.
- Before the mark Ephyra reads the episodes' `UserData` with
  `GET /Items?parentId=…&recursive=true&includeItemTypes=Episode`, the
  way the server looks for them. `/Shows/{id}/Episodes` also lists
  specials that air within a season, which its mark leaves alone.
- It reads them once per tap: `Router.call` sends a request again when
  its answer got lost, and by then the mark may be set.
- `POST /UserItems/{id}/UserData` writes them back, one request per
  changed episode. It ignores nulls, so an episode without a date is
  marked as unplayed first, which is the only way to clear the date.

# Smart Downloads

`smart.decide()` is a pure function (`tests/test_offline_rules.py`).
For each series with smart downloads (the switch on its page, or all
series of Next Up when the preference says so):

1. The wanted set is the Next Up episode (else the first unwatched) and
   the following ones, *N* in all (default 3, 1–10, per series
   changeable), across seasons; specials (season 0) and episodes the user
   deleted by hand are left out.
2. Missing ones are downloaded, in the chosen quality, marked smart.
3. Deleted: smart downloads that are watched for the chosen delay
   (Never / Right Away / After 1 Day (default) / After 7 Days) — except
   the last finished download of the series, which stays until a newer
   one is there — and unwatched ones no longer wanted (the user skipped
   ahead). A manual download is never deleted; downloading an episode by
   hand turns a smart one into a manual one.
4. At the space limit nothing more is downloaded and the Downloads page
   says "Smart downloads paused: space limit reached".

It runs after an episode ended or was marked, at start, when the route
is found and downloads become allowed, after the outbox was sent, and
when a smart download finished. Ephyra has no background service: while
it is closed nothing happens. Deleting an automatic download by hand
removes that episode from the wanted set (it does not come back).

# Tests and demo

`tests/test_offline_rules.py` (plan, quality, smart rule, outbox and
conflicts, index, catalog), `tests/test_downloads.py` (engine against
the demo server: headers, network condition, converted copies, policy
fallback, undo, restart, watching offline, smart downloads),
`tests/test_offline_ui.py` (button, page, preferences, offline start,
playing and reconnecting), `tests/test_season_downloads_ui.py` (season button, episode rows, series
row; states between waiting and finished are set by the test, not by a slow
server), `tests/test_download_folder.py` (names, the
folder, collisions, removal, a folder that is gone, changing the folder,
Move Downloads). `EPHYRA_DEMO_DOWNLOADS=1` fills a temporary
data directory with downloads of the demo library (placeholder media);
`EPHYRA_DEMO_OFFLINE=1` also stops the demo server, so the app starts
offline.

[^issue-72]: https://github.com/nexumia-de/ephyra/issues/72, owner's decision of 2026-12-17 (same as nexumia-de/nauta#117).
[^marks]: MediaBrowser.Controller `Folder.MarkPlayed`/`MarkUnplayed`, `BaseItem.MarkPlayed`/`MarkUnplayed`, `Season.GetItemsInternal`; Emby.Server.Implementations `UserDataManager.SaveUserData`; Jellyfin.Api `PlaystateController`, `ItemsController.UpdateItemUserData`
[^jellyfin]: Jellyfin.Api `LibraryController.GetDownload`, `VideosController.GetVideoStreamByContainer`, `ItemsController.GetItemUserData`/`UpdateItemUserData`, `PlaystateController.MarkPlayedItem`, `TvShowsController`.
[^toolkit-downloads]: phosh-toolkit `docs/downloads.md`, released as `v0.11.0`.
