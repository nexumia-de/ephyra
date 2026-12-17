---
type: Concept
title: Videos from folders on the phone
description: How Ephyra finds films and series that are files in a video folder (names, .nfo files, posters, subtitles), shows them on Home under On This Phone, plays them and keeps their watched state on the phone.
tags: [local-videos, folders, scanner, nfo, offline]
resource: ../ephyra/videos/
generated: { by: claude-code/5.5, at: 2026-12-17T18:00:00Z }
sources:
  - id: issue-73
    resource: https://github.com/nexumia-de/ephyra/issues/73
    title: Local videos from folders on the phone (owner's decision of 2026-12-17)
  - id: folders
    resource: ../../phosh-toolkit/docs/folders.md
    title: The shared folder list and chooser (toolkit v0.11.0)
---

# Overview

Issue #73[^issue-73], first part. Films and series the user has as files
(`~/Videos`, a memory card, any folder) are found, shown and played
without a server. Code: `ephyra/videos/` (no GTK except what the pages
add), `preferences_library.py`.

# What is there

- **Preferences → Library → Video Folders**: `phosh_toolkit.folder_group`
  with `~/Videos` (switchable) and folders added through the file chooser
  portal; saved as `video_folders` and `video_default_on` in the account
  file. The manifest has `--filesystem=xdg-videos:ro` for `~/Videos`
  only; chosen folders are portal paths and need no permission
  ([downloads](downloads.md#a-folder-of-your-own)). A "Found" row says
  "3 films · 2 series".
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
  again when it is back; entries of removed folders go.
- **Pages**: `items.py` makes the server's item dicts (`LocalOnly`,
  ids start with `local-`), `catalog.py` answers like the downloads'
  catalog; Home gets **On This Phone** (started films and next
  episodes first, then films and series), series, season and film pages
  are the normal detail pages, marked "Only on this phone", without
  Download and Smart Downloads. Offline, with only videos, the app opens
  on Home ("Offline · Showing videos on this phone").
- **Playing** (`stream.py`): a `LocalStream` (`file://` into `playbin3`)
  with the `.srt` files as subtitles; nothing is asked of the server
  (`Player.local_only`). The next episode comes from the catalog.
- **State** (`local-state.json`): watched, resume position (played from
  90 %, none in the first 5 %), favourite, kept on the phone only;
  `Watching` routes local ids to `LocalVideos`. A file without runtime in
  its `.nfo` learns it from the player.

# Not yet (rest of #73)

- Matching to server items by TMDb/IMDb id or title and year (the ids are
  kept in `ProviderIds`) so the file plays and watched state goes to the
  server; hand-over of local state when matched (#74 uploads).
- Continue Watching and Next Up rows for local items on Home beyond the
  On This Phone row; library-wide search of local items.
- Scan time on a microSD card is on the [owner checks](owner-checks.md).

# Tests

`tests/test_local_videos.py` (names, nfo, scan, library, catalog, state,
stream), `tests/test_local_videos_ui.py` (Home row, pages, offline start,
preferences, playing a clip without server requests).

[^issue-73]: https://github.com/nexumia-de/ephyra/issues/73
