---
type: Concept
title: Owner checks
description: What only the owner can do after the issue clean-up of 2026-11-22 - checks on the phone and the real server, toolkit tags and CI observations - as one checklist; the closed issues point here.
tags: [owner, checklist, planning]
generated: { by: claude-code/2.1.330, at: 2026-11-22T12:00:00Z }
---

# Why

On 2026-11-22 every open issue was closed: done, decided, or reduced to
steps that need the owner's phone, server, a toolkit tag or a failure
that only shows up in CI. Those steps are collected here instead of
staying open as issues. Nothing below has been run yet; tick an item off
by deleting it and record the result where the item says.

# Checklist

## UI test that sometimes hangs while Home loads (issue 21)

Cause found on 2026-12-07 from a failed CI run (run 47820983547): the
Home request's `call` was logged without its `answer` while all six
workers of `phosh_toolkit.tasks` were idle. The answer was posted to the
main loop as an idle source (priority 200) and never ran: Home's loading
spinner redraws on every frame, GTK's redraw runs at priority 120, and
when a frame takes longer than the refresh interval (a busy runner with
software rendering, a busy phone) a redraw is always ready. Reproduced
under xvfb with 20–50 ms frames, also with a plain `GLib.MainLoop` as
in the app. Ephyra's own hand-offs (download progress, starting a
downloaded stream, the rotation notice) now use
`GLib.PRIORITY_DEFAULT`; `tasks.run` got the same fix in
nexumia-de/phosh-toolkit#100 (toolkit `v0.11.0`, which Ephyra pins).

Earlier fixes from this issue stay: the mutual-TLS demo server shakes
hands in each connection's own thread with a 10 s limit, the library
page asks for the libraries once, and the sign-in test records every
request and answer with times (`ephyra.connection`, `ephyra.browse`).

## Server certificate from a private CA (issue 6)

Decided: the CA goes into the phone's trust store
([decision](decisions/private-ca-system-trust.md)). Not checked on a
device.

- [ ] (owner only: root and the owner's CA and server) On the phone: copy the CA as `/usr/local/share/ca-certificates/<name>.crt`,
  run `sudo update-ca-certificates`, then set up Ephyra against a server
  signed by that CA; setup must pass without a TLS error.
- [ ] If it fails, note the error in the decision record and reopen
  issue 6 (a CA file in phosh-toolkit's `ConnectionForm` instead).

## Home and remote route and the client certificate on the phone (issue 1)

Covered in the cloud by `tests/test_connection.py` and
`tests/test_ui.py` against the demo server behind mutual TLS with
certificates made by openssl ([connection](connection.md)). Only the
phone and the owner's server can show the rest.

- [ ] (owner only, whole section: the owner's server, certificate and
  home Wi-Fi) Setup with the remote URL, the `.p12` client certificate and the
  local address; sign in.
- [ ] "Add Current Wi-Fi" shows the home SSID (NetworkManager through
  `--system-talk-name` from the Flatpak).
- [ ] At home the sidebar says "Home network", on mobile data "Remote";
  switching Wi-Fi off and on changes it within a few seconds.
- [ ] A video started at home keeps playing after leaving the Wi-Fi
  (the proxy follows the new route), or note what happens.
- [ ] Without the certificate the setup page says the server asks for a
  client certificate, with the real reverse proxy.
- [ ] Record the results under "Verified" in [connection](connection.md).

## Codecs, hardware decoding, CPU and battery on the phone (issue 2)

Which formats the GNOME 51 runtime's GStreamer decodes on the phone
decides whether *Original* is a good default at home
([playback](playback.md)). The runtime's decoders were listed in the
cloud on x86_64 only; nothing below has run on the phone.

- [ ] Play an H.264, an HEVC and an AV1 file with quality *Original*;
  note which play and which fail ("Convert on the Server" appears).
  (phone 2026-12-01: H.264 1080p from the public Jellyfin demo plays as
  direct play; HEVC and AV1 not testable – the demo server has none,
  [playback](playback.md))
- [x] Run `EPHYRA_DEBUG=1 GST_DEBUG=2 flatpak run de.nexumia.Ephyra`:
  which decoder is used (hardware v4l2 or software `avdec_*`).
  (phone 2026-12-01: software – the sandbox has only `avdec_*`, `dav1d`
  and `aom`, no `/dev/video*`, VA-API fails)
- [ ] CPU (`top`) and battery drain for 10 min of a 1080p movie, direct
  play and converted on the server. (phone 2026-12-01: not testable by an
  agent – ≈ 27 MB per 12 s on mobile data; the first 12 s of direct play
  took 0.93 core)
- [ ] Throughput of the local media proxy for a high-bitrate file
  (stutter?). (phone 2026-12-01: not testable – needs a high-bitrate file
  and a long run; the demo's highest is 6.9 Mbit/s)
- [ ] Set `quality_home` and `quality_away` in `ephyra/settings.py`
  from the results and record the numbers in [playback](playback.md).

## Local videos on the phone (issue 73)

Covered in the cloud by `tests/test_local_videos*.py` on a made-up tree
([local videos](local-videos.md)).

- [ ] Scan time with a real film collection on the microSD card; the
  Found row and Home stay usable while it scans.
- [ ] `~/Videos` is found with the Flatpak permission, and a card folder
  added through the chooser keeps working after a restart.
- [ ] Folders added through the phone's file chooser are listed under
  Preferences → Library → Video Folders with a switch and a remove button,
  also after a restart (issue 121; the missing rows could not be
  reproduced in the cloud).
- [ ] With the real server: a film and an episode on the card that the
  server has too are matched (gone from On This Device), play from the
  card, and the server shows the watched state afterwards; how long the
  matching takes with the full library.

## Uploads on the phone (issue 74)

Covered in the cloud by `tests/test_uploads*.py` against the toolkit's
WebDAV test server and the demo server ([uploads](uploads.md)). The
server side first: phosh-toolkit's
[server setup](../../phosh-toolkit/docs/uploads.md#server-setup-for-the-owner)
on the folder that holds the film and series folders.

- [ ] (owner's server) Preferences → Library → Upload Folder: Test Upload
  Folder says "The upload folder is ready", at home and away.
- [ ] Upload a film: it shows up in Jellyfin's web client, and its
  watched state, position and favourite from the phone with it; how long
  that takes with and without an administrator account.
- [ ] Upload an episode of a series the server has: it joins that series,
  no second one appears.
- [ ] Wi-Fi lost half way in a large film: "Waiting for a network that is
  allowed", and it goes on by itself at the next Wi-Fi.

## Download folder on the phone (issue 72)

Covered in the cloud by `tests/test_download_folder.py` with a folder in a
temporary directory ([downloads](downloads.md#a-folder-of-your-own)). Not
checked on a card or with a portal path.

- [ ] Choose a folder on the microSD card (file chooser): a film and an
  episode download into `Movies/…` and `Shows/…`, play, and another
  player or a local Jellyfin recognises the names and the subtitles.
- [ ] Take the card out during a download: the Downloads page shows the
  folder banner, nothing is written to the phone's storage; with the card
  back Try Again (or mounting it) continues.
- [ ] Finished downloads with the card out read "Not available"; they play
  again with the card in.
- [ ] Change from the app to the card and use Move Downloads: the files are
  copied, the old ones go, playing still works after a restart.

## Downloads and offline mode on the phone (issues 41–45)

Covered in the cloud by `tests/test_downloads.py`,
`tests/test_offline_ui.py` and `tests/test_offline_rules.py` against the
demo server ([downloads](downloads.md)). Not checked on a phone or
against a real server.

- [ ] (owner's server) Download a movie as *Original*: it completes, the
  file plays offline, and breaking the connection half way (flight mode)
  continues with `Range` instead of starting again. (phone 2026-12-01,
  reported on issue 42: a 990 MB *Original* download completed and
  `Range` resume worked against the real server)
- [ ] (issue 42) Download a movie as 720p: the conversion completes, the
  converted `stream.mp4` plays offline and can be seeked forward and back;
  if it cannot, note it here and in [downloads](downloads.md).
- [ ] With the account's *Allow media downloading* off: Ephyra says so
  once and downloads 720p.
- [ ] (issue 42) *Any Wi-Fi* (the default): no download on mobile data, a
  download on an unmetered Wi-Fi; a Wi-Fi set to metered counts as mobile
  data; *Mobile Data Too* downloads on mobile data. (The metered flag
  comes through the network portal in the Flatpak and, since
  phosh-toolkit `v0.10.0`, from NetworkManager's active devices.)
- [ ] (issue 42) *Any Wi-Fi* on mobile data with a VPN (WireGuard,
  Tailscale) up, and with the phone's own hotspot on: no download.
  `v0.10.0`, the tag Ephyra pins, still counts these as free; the fix is
  nexumia-de/phosh-toolkit#80, open on 2026-12-16 and in no tag yet. Run
  this check only after Ephyra pins a toolkit tag with it (the weekly
  update check opens that pull request).
- [ ] (owner only) Tag phosh-toolkit once nexumia-de/phosh-toolkit#80 is
  merged.
- [ ] Flight mode, start the app: it opens on Downloads with the banner;
  watch a downloaded episode to the end, then leave flight mode: the
  banner goes and Continue Watching and the played badge on the server
  and another client are right.
- [ ] Watch an episode on another client while the phone is offline and
  on the phone (older): the server's newer state wins after reconnecting.
- [ ] Smart Downloads on for a series: watch three episodes, come home;
  the next ones arrive and the watched ones go after the chosen delay.
- [ ] Space limit reached: the Downloads page says smart downloads are
  paused; a full disk never drops below 500 MB free.

# Required check "flatpak / Flatpak OK" (repository settings)

- [ ] Re-import `.github/rulesets/main.json` (Settings → Rules → Rulesets → Import a ruleset, then delete the older ruleset for `main`), so `flatpak / Flatpak OK` replaces the three Flatpak job checks. (owner only: repository settings)
