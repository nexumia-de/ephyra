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
| `queue.json` | The engine's queue (files in progress). |
| `offline-progress.json` | The outbox (below). |

File names are hashes of server ids, so server data never chooses a
path. The index is the intent, the queue the progress: after a restart
the files of records that are not complete are queued again, and a
download whose record is gone is deleted (`Index.forget_orphans`). An
`index.json` that cannot be read is kept as `index.bad`, and while it is
there no file counts as an orphan: a lost index never deletes the
downloads. *Remove All Downloads* removes `index.bad`, so the next start
cleans up.

# Quality, network, space

- **Quality** (preferences): Original (default); 1080p · 8 Mbit/s,
  720p · 4 Mbit/s, 480p · 1.5 Mbit/s are converted by the server. Where
  the account may not download originals (`CanDownload` false) the app
  says so once and uses 720p. Existing downloads keep their quality.
- **Download On**: Home Network Only / Any Wi-Fi (default) / Mobile Data
  Too, evaluated by `download_network.allowed()` on every route or
  network change. Streaming is not affected.
- **Space**: the preferences show the space used and Remove All
  Downloads (acts at once, Undo toast; the files go when the toast is
  gone). Space limit: none by default, or 5–100 GB; a download never
  starts when it would leave less than 500 MB free.

# The Downloads page

Home, Downloads and the libraries are in the sidebar (Ctrl+D opens
Downloads). Movies and series with their episodes, each with size or
progress ("Downloading · 35 %", "Waiting for a network that is allowed",
"Failed: … · tap to try again"); smart downloads are marked "Smart" and a
series with Smart Downloads shows "3 of 3 kept". A banner says when the
queue waits for a sign-in or when smart downloads paused because the
space limit was reached.

# Offline mode

With no route to the server (`Connection` state *Offline*) and at least
one download the app starts on Downloads. A banner says "Offline ·
Showing downloads" with Try Again. The libraries stay in the sidebar
(remembered from the last visit) but are disabled with the tooltip "Not
available offline", as are search, favourites and downloading.

- **Home** shows a "Downloaded" row (movies, and the next unwatched
  downloaded episode of each series) whenever there are downloads,
  online too.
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
- Nothing is sent to another server: the outbox is part of one
  server's downloads.
- The local copy is also updated from the server's answers whenever
  pages load or smart downloads run, except for items with an entry
  still in the outbox: what waits for the server is newer.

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
playing and reconnecting). `EPHYRA_DEMO_DOWNLOADS=1` fills a temporary
data directory with downloads of the demo library (placeholder media);
`EPHYRA_DEMO_OFFLINE=1` also stops the demo server, so the app starts
offline.

[^jellyfin]: Jellyfin.Api `LibraryController.GetDownload`, `VideosController.GetVideoStreamByContainer`, `ItemsController.GetItemUserData`/`UpdateItemUserData`, `PlaystateController.MarkPlayedItem`, `TvShowsController`.
[^toolkit-downloads]: phosh-toolkit `docs/downloads.md`, released as `v0.11.0`.
