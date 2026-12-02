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

Seen once in the cloud: a run of `tests/test_ui.py` under load failed in
the sign-in test and then hung in the teardown of the mutual-TLS demo
server, its accept thread waiting in `do_handshake()` for a client that
never finished the handshake (py-spy; that run's log was lost). Fixed:
the demo server shakes hands in each connection's own thread with a 10 s
limit, so one stalled client no longer holds up every other request.
Also fixed: the library page asked for the libraries twice during
sign-in, and a replaced page loaded them again on every route change, so
a late 401 signed out a connection of an earlier test and cleared the
next test's token (the "next test fails too" of the issue). The
sign-in test now records every request and answer with times
(`ephyra.connection`, `ephyra.browse`). 20 runs of the two UI tests on
`main` before the fixes passed, so the fix is not proven by a failing
run.

Since the pin moved to toolkit `v0.7.0`, `testing.run_until()` also
prints all thread stacks before a timeout.

- [ ] If the test times out again, read "Captured log call" and the
  thread stacks of that run: a `call` without its `answer` names the
  request that was lost. Open a new issue with both. (phone
  2026-12-01: nothing to test on the phone – this waits for a CI run
  that times out)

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

## Downloads and offline mode on the phone (issues 41–45)

Covered in the cloud by `tests/test_downloads.py`,
`tests/test_offline_ui.py` and `tests/test_offline_rules.py` against the
demo server ([downloads](downloads.md)). Not checked on a phone or
against a real server.

- [ ] (owner's server) Download a movie as *Original*: it completes, the
  file plays offline, and breaking the connection half way (flight mode)
  continues with `Range` instead of starting again.
- [ ] Download a movie as 720p: the converted `stream.mp4` plays and can
  be seeked; if it cannot, note it here and in [downloads](downloads.md).
- [ ] With the account's *Allow media downloading* off: Ephyra says so
  once and downloads 720p.
- [ ] *Any Wi-Fi*: no download on mobile data; *Mobile Data Too* downloads
  there. (The metered flag comes through the network portal in the
  Flatpak.)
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
