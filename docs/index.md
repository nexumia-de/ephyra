---
okf_version: "0.2"
---

# Ephyra knowledge bundle

[Open Knowledge Format](https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md)
(OKF v0.2) bundle of this app. Shared Phosh knowledge lives in
[../../phosh-toolkit/docs/index.md](../../phosh-toolkit/docs/index.md).
Change history is in [log.md](log.md); new entries are files in `log.d/`.

# Plan

* [Roadmap](roadmap.md) - Goals and exit criteria of the milestones; the work items are GitHub issues.
* [Owner checks](owner-checks.md) - What only the owner can do (phone, real server, toolkit tags, CI observations) after the issues were closed on 2026-11-22.

# Design

* [Jellyfin look](design.md) - Jellyfin's blue accent, light/dark from the system or the Style preference, poster cards, backdrops on libadwaita, with a review checklist.
* [Connection](connection.md) - Local address on the home Wi-Fi, remote address elsewhere, server id check, client certificates for mutual TLS, token in the keyring.
* [Playback](playback.md) - Device profile, direct play or HLS transcoding, stopping every stream on the server, the local media proxy, resume and progress reports.
* [Downloads and offline mode](downloads.md) - Download movies and episodes, play them without the server, send what was watched back, and keep the next episodes of a series on the phone (Smart Downloads).
* [Videos from folders](local-videos.md) - Films and series found in video folders (names, .nfo, posters, subtitles), matched to the server's items, the rest shown on Home under On This Device and in search, played without a server, with their own watched state until handed to the server.
* [Uploads](uploads.md) - Films, episodes, seasons and series that are only on the phone copied to a library of the server over WebDAV, the scan asked for, matched, and the phone's watched state handed over.
* [Player controls](player-controls.md) - Double tap on the sides to seek, big buttons over the video, a seek bar that shows the target's time and picture while dragged, end time, Skip Intro / Credits, the next episode with a countdown (autoplay can be turned off), pausing when the screen turns off, the audio and subtitle sheet, rotate to landscape inside the app, albums played track after track.

# Development

* [Closed pages are freed](closed-pages.md) - How closed pages and dialogs leave the memory, what a new page or widget has to observe, and what still stays.
* [Bundled dependencies](dependencies.md) - phosh-toolkit's shared package and the Noto Sans CJK font (the runtime has no CJK font); everything else comes from the GNOME runtime.
* [Release channels](release-channels.md) - Stable from tags, nightly from main, releases and store screenshots from the demo library.
* [Development environment](dev-environment.md) - Blocked hosts, host packages, how to run, test and screenshot.

# Decision records

* [Decisions](decisions/index.md) - Name, licence, Python, Jellyfin look, local media proxy, playbin, downloads, rotating in the app, subtitles in the app, no automatic burn-in.
