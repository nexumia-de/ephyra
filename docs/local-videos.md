---
type: Concept
title: Videos from folders on the phone
description: How Ephyra finds films and series that are files in a video folder (names, .nfo files, posters, subtitles), matches them to the server's items, shows the rest on Home under On This Device and in search, plays them and keeps their watched state on the phone until the server has them.
tags: [local-videos, folders, scanner, nfo, offline, matching]
resource: ../ephyra/videos/
generated: { by: claude-code/5.6, at: 2026-12-23T05:00:00Z }
sources:
  - id: issue-73
    resource: https://github.com/nexumia-de/ephyra/issues/73
    title: Local videos from folders on the phone (owner's decision of 2026-12-17)
  - id: folders
    resource: ../../phosh-toolkit/docs/folders.md
    title: The shared folder list and chooser (toolkit v0.11.0)
  - id: items-controller
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Controllers/ItemsController.cs
    title: GetItems with includeItemTypes, recursive, fields=ProviderIds, enableImages, enableUserData
---

# Overview

Issue #73[^issue-73]. Films and series the user has as files
(`~/Videos`, a memory card, any folder) are found, shown and played
without a server. Code: `ephyra/videos/` (no GTK except what the pages
add), `preferences_library.py`.

# What is there

- **Preferences → Library → Video Folders** (`video_folder_group.py`, on
  `phosh_toolkit.folder_group`): `~/Videos` and folders added through the
  file chooser portal, each with a switch and a remove button (Undo in a
  toast). `~/Videos` is listed at first and removed like any other, so
  the list can be empty; adding it again lists it again. Choosing only
  folders that are listed already says "Already in the list" (#121).
  `VideoFolders` (`videos/folders.py`) is the list; the account file keeps
  `video_folders`, `video_folders_off` (those switched off),
  `video_default_on` and `video_default_listed` (`~/Videos`). A file from
  before #121 opens with the folders it had, and saving while the system
  has no Videos folder does not count as removing it. The switches are here and
  not in the toolkit until a second app wants them. A folder inside
  another listed one is still scanned with that one when it is switched
  off or removed. The manifest has `--filesystem=xdg-videos:ro` for
  `~/Videos` only; chosen folders are portal paths and need no permission
  ([downloads](downloads.md#a-folder-of-your-own)). A "Found" row says
  "3 movies · 2 shows".
- **Scan** (`scanner.py`, `names.py`, `nfo.py`): a plain `os.walk` in a
  worker, no links followed, hidden and extras folders (`extras`,
  `trailers`, `featurettes`, `sample`, `subs`, …) skipped. Names as
  Jellyfin and Kodi: `Title (Year)`, scene style `Title.2019.1080p.mkv`,
  `S01E02`, `S01E01-E02`, `1x02`; the series comes from the file name,
  else from the folder above `Season 01`/`Specials`. `<name>.nfo`,
  `movie.nfo`, `tvshow.nfo`: title, year, plot, runtime, TMDb and IMDb ids
  (files over 1 MB, with a DOCTYPE or in an encoding Python cannot decode are ignored; the declared encoding or a BOM is decoded first, so Shift_JIS, Big5 and UTF-16 are read). Images beside
  the files: `poster`/`folder`/`cover`, `fanart`/`backdrop`,
  `<name>-poster`, `<name>-thumb`; subtitles `<name>.<language>[.forced].srt`
  (the naming of #72, so downloads in such a folder are found too). No
  online lookup, nothing is read from inside the videos.
- **Index** (`library.py`): `local-videos.json` in the data directory,
  shown at once at start and replaced by each scan; an entry's id is a
  hash of title and year (series, season, number), so the same film in
  two folders counts once and state survives a rescan. Entries of a
  folder that is listed but missing (card out) are kept and listed
  again when it is back; entries of folders that were removed or switched
  off go (their watched state stays).
- **Pages**: `items.py` makes the server's item dicts (`LocalOnly`,
  ids start with `local-`), `catalog.py` answers like the downloads'
  catalog; Home gets **On This Device** (started films and next
  episodes first, then films and series), series, season and film pages
  are the normal detail pages, marked "Only on this device", without
  Download and Smart Downloads. Offline, with only videos, the app opens
  on Home ("Offline · Showing videos on this device").
- **Playing** (`stream.py`): a `LocalStream` (`file://` into `playbin3`)
  with the `.srt` files as subtitles; nothing is asked of the server
  (`Player.local_only`). The next episode comes from the catalog.
- **State** (`local-state.json`): watched, resume position (played from
  90 %, none in the first 5 %), favourite, kept on the phone only; a
  series has only its star there, under its series id (its watched state
  is its episodes');
  `Watching` routes local ids to `LocalVideos`. A file without runtime in
  its `.nfo` learns it from the player.

# Matched to the server

Whenever the server can be reached (at start, back online, after each
scan) `Offline.match_videos` asks it in a worker (`server.py`): every
film and series with `fields=ProviderIds,ProductionYear,Path`, no images,
with user data (`Jellyfin.provider_items`, ItemsController.GetItems[^items-controller]),
and the episodes of the series that matched (`episodes_from`).
`matching.py` (pure) decides:

- A film: the TMDb or IMDb id of its `.nfo` file, else title and year
  (titles compared by letters and digits only, case folded; both years
  needed; two server films of that title and year match none).
- A series: the ids of `tvshow.nfo`, else its name, and the year where
  both know it; an ambiguous name matches none. An episode: season and
  number in the matched series.
- What Ephyra [uploaded](uploads.md#on-the-server) and none of these
  finds: by the end of the server's path.

A matched video (`LocalVideos.matches`, {entry id: server id}, kept in
memory only) is the server's: it leaves the On This Device row (a series
once all its episodes are matched), and the server's own film or episode
plays the file (`stream.stream_for` resolves the server id; the player
sees a `file://` stream that is not `local_only`), so watched state,
position, segments and the next episode go through the server as for
downloads, and into the outbox offline. Without a route the matches are
dropped, so offline every video plays and counts on the phone again.

**Hand-over** (`handover.py`): the phone's state of a matched video goes
to the server if the server's `LastPlayedDate` is older or missing and
the server does not have it watched ("newer wins", as
[offline progress](downloads.md#watching-offline)): watched with its
date, else the resume position; a favourite is added. The star of a
series goes to the server's series once all its episodes are matched
(`matching.whole_series`); until then the series is still listed as the
phone's own and keeps its star here. Then the phone
forgets that state; a state changed during the hand-over, or one the
server refused, stays for the next time. After a reconnect the
hand-over waits until the outbox is sent, so it compares with the
server's newest dates. An [uploaded](uploads.md) file is
handed over the same way once the server lists it.

**Home**: videos only on the phone are added to Continue Watching (by
when they were watched, among the server's) and Next Up (the next episode
of a started series), `VideoCatalog.with_home`. On This Device follows
these and Downloaded; its Show All page lists every film and series.

# Search

`ephyra/offline/search.py` (pure), `search_page.py`. Results are grouped
by kind ([design](design.md) rule 4). Online the server's results come
first in each group and the films, series and episodes only on the phone
follow them (matched ones are already among the server's), on a Show All
page after the server's last hit. When only a later request of a search
fails, the hits of the first and of the other kinds stay, and downloads are not added.
Until the server has answered which videos it has
(`Offline.videos_matched`, set by `match_videos`), the video folders are
left out online, so a video the server also has is never listed twice
with the phone mark. When the server's search fails, everything on the
phone is listed (downloads and videos). Offline the Search button stays
on when there is something on the phone ("Search This Device"), and it
follows the downloads and the scans. `MainPage._update_search` enables
the action `app.search`, never the button itself: GTK sets a button with
an action name to the action's state when it gets into the window
(#164), and so Ctrl+F is off together with the button. The
downloads and the videos are searched without a request; offline
nothing is matched, so a downloaded series
and its copy in a folder are both listed. Names are compared like
matched titles (`matching.key`: letters and digits, case folded, the
term anywhere in the name); films first, then series, then episodes.
Cards of videos only on the phone carry a `phone-symbolic` badge in the
top left corner, "Only on this device" ([design](design.md) rule 5), in
search, on Home and in the rows.

# On the phone

Scan time on a microSD card, the Flatpak permission and matching with
the real library are on the [owner checks](owner-checks.md#local-videos-on-the-phone-issue-73).

# Tests

`tests/test_local_videos.py` (names, nfo, scan, library, catalog, state,
stream), `tests/test_video_matching.py` (matching, hand-over against the
demo server, the row without matched videos, Home rows),
`tests/test_video_folders.py` (the folder list, its account file and its
rows), `tests/test_local_videos_ui.py` (Home row, pages, offline start,
preferences, playing a clip without server requests, a server episode
playing its file on the phone and reporting to the server, search
online and offline); `test_search_finds_the_videos_only_on_the_phone_and_offline_the_downloads`
for the search rules; `test_search_without_an_answer_from_the_server_shows_all_on_the_phone`
for the failed search; `test_offline_search_turns_on_when_a_scan_finds_videos`
and `test_offline_search_is_off_when_the_page_opens_offline` for the
Search button. The demo
library has TMDb ids for *Northern Lights* and *Harbour Tales*.

[^issue-73]: https://github.com/nexumia-de/ephyra/issues/73
[^items-controller]: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Controllers/ItemsController.cs
