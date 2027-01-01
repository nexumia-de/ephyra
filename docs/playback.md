---
type: Concept
title: Playback
description: How Ephyra asks the server what to play (device profile, direct play or HLS transcoding), plays it with GTK's GStreamer backend through a local proxy that adds the token and the client certificate, resumes, reports progress, and stops every stream on the server again.
tags: [playback, gstreamer, hls, transcoding, proxy, codecs, audio, subtitles, server-load]
resource: ../ephyra/player.py
generated: { by: claude-code/2.1.318, at: 2026-11-04T22:00:00Z }
sources:
  - id: jf-mediainfo
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Controllers/MediaInfoController.cs
    title: Jellyfin server, MediaInfoController (POST /Items/{id}/PlaybackInfo)
  - id: jf-playstate
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Controllers/PlaystateController.cs
    title: Jellyfin server, PlaystateController (/Sessions/Playing, Progress, Stopped)
  - id: jf-profile
    resource: https://github.com/jellyfin/jellyfin/blob/master/MediaBrowser.Model/Dlna/DeviceProfile.cs
    title: Jellyfin server, DeviceProfile, DirectPlayProfile, TranscodingProfile
  - id: jf-streambuilder
    resource: https://github.com/jellyfin/jellyfin/blob/master/MediaBrowser.Model/Dlna/StreamBuilder.cs
    title: Jellyfin server, StreamBuilder.GetSubtitleProfile (Embed, External, Encode)
  - id: jf-streaminfo
    resource: https://github.com/jellyfin/jellyfin/blob/master/MediaBrowser.Model/Dlna/StreamInfo.cs
    title: Jellyfin server, StreamInfo (subtitle DeliveryUrl, start position)
  - id: jf-mediainfohelper
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Helpers/MediaInfoHelper.cs
    title: Jellyfin server, MediaInfoHelper (DefaultAudioStreamIndex, DefaultSubtitleStreamIndex, DeliveryMethod per stream)
  - id: jf-hlssegment
    resource: https://github.com/jellyfin/jellyfin/blob/06695fb4942c15c7463c2dc644440d988951ed17/Jellyfin.Api/Controllers/HlsSegmentController.cs
    title: Jellyfin server, HlsSegmentController.StopEncodingProcess (DELETE /Videos/ActiveEncodings)
  - id: jf-transcodemanager
    resource: https://github.com/jellyfin/jellyfin/blob/06695fb4942c15c7463c2dc644440d988951ed17/MediaBrowser.MediaEncoding/Transcoding/TranscodeManager.cs
    title: Jellyfin server, TranscodeManager (KillTranscodingJobs, PingTimer, OnTranscodeEndRequest)
  - id: jf-dynamichls
    resource: https://github.com/jellyfin/jellyfin/blob/06695fb4942c15c7463c2dc644440d988951ed17/Jellyfin.Api/Controllers/DynamicHlsController.cs
    title: Jellyfin server, DynamicHlsController (ffmpeg started at the first segment request)
  - id: jf-sessionmanager
    resource: https://github.com/jellyfin/jellyfin/blob/06695fb4942c15c7463c2dc644440d988951ed17/Emby.Server.Implementations/Session/SessionManager.cs
    title: Jellyfin server, SessionManager.OnPlaybackStopped (Failed leaves the user data alone)
---

# What to play (`playback.py`)

`POST /Items/{id}/PlaybackInfo`[^jf-mediainfo] with a device profile[^jf-profile]:

- **Direct play**: video in mp4/m4v/mkv/webm/mov with H.264, HEVC, VP8,
  VP9 or AV1 and AAC, MP3, Opus, Vorbis, FLAC, AC-3, E-AC-3, ALAC,
  TrueHD or DTS; audio in mp3/flac/ogg/opus/m4a/aac/wav/webm. TrueHD and
  DTS make Blu-ray remuxes play directly (see the audio codecs below).
- **Transcoding**: HLS (MPEG-TS, H.264 + AAC, stereo) for video, MP3
  for audio.
- **Bitrate**: `MaxStreamingBitrate` from the preferences, separately
  for home (default *Original*) and away (default *4 Mbit/s*), so a
  movie plays untouched on the home Wi-Fi and is converted on mobile
  data. The player's [quality](player-controls.md#quality) replaces it
  for one video and the episodes played on from it.
- **Tracks**: `AudioStreamIndex` and `SubtitleStreamIndex` are left out
  at first, so the server picks them from the user's language and
  subtitle settings; the answer names its pick in the media source's
  `DefaultAudioStreamIndex` and `DefaultSubtitleStreamIndex`[^jf-mediainfohelper].
  If that subtitle would be burned in (method `Encode`), Ephyra asks
  once more with `SubtitleStreamIndex: -1` before playing
  (`sessions.fetch_stream`, `playback.burns_in_default`); decision:
  [no automatic burn-in](decisions/no-automatic-burn-in.md). The
  player's **Playback Settings** sheet asks again with the user's
  choice (subtitle `-1` is off).
- **MediaSourceId with every track choice**: the server uses
  `AudioStreamIndex` and `SubtitleStreamIndex` only when the request
  names the media source they belong to (`MediaInfoHelper.SetDeviceSpecificData`;
  `MediaInfoController` passes `mediaSourceId ?? ""`)[^jf-mediainfohelper].
  Without it a re-request got the server's default back, so a picture
  subtitle turned on or off, or audio switched in a converted stream,
  jumped back to the previous choice (owner, 2026-11-04). `playback_info`
  sends the stream's `MediaSourceId` (the item id if none is known)
  whenever it sends an index; the demo server ignores indexes without
  it, as Jellyfin does.
- **Subtitle profile**: `{"Format": "srt", "Method": "External"}` only.
  The server then marks every text subtitle `External` with a
  `DeliveryUrl` `/Videos/{id}/{source}/Subtitles/{index}/0/Stream.srt`,
  converting ASS, WebVTT and embedded ones to SRT; picture subtitles
  (PGS, DVD, DVB) match no profile and fall back to `Encode`, burned
  into a converted stream[^jf-streambuilder]. The `0` is the start
  position: 0 for direct play and for HLS, which keeps timestamps[^jf-streaminfo].

# Audio and subtitles

- **Audio, direct play**: the file holds every track. `ephyra/media.py`
  answers playbin3's stream collection with a `select-streams` event: the
  first video and the chosen audio track, in file order (Jellyfin's
  audio indexes in the same order, external audio files left out).
  Switching sends the event again, without a restart.
- **Audio, converted stream**: HLS carries one audio track, so the
  player asks the server again and goes on from the same position.
- **Text subtitles** are drawn by Ephyra: the SRT is fetched with the
  token as a header (`Jellyfin.text`), parsed into cues
  (`ephyra/subtitles.py`; `<b>`, `<i>`, `<u>` kept, other tags dropped)
  and shown in a label on the `osd` background, updated every 100 ms
  from the pipeline's position, above the controls while they show.
  Switching or turning them off needs no restart and works the same
  for converted streams. Decision: [subtitles in the app](decisions/subtitles-in-app.md).
- **Picture subtitles** (`Encode`): never on by themselves. The sheet
  lists them as "Converted on the server"; choosing one, or leaving
  one, asks the server again, which converts the video with the subtitle
  burned in.
- playbin3 selects the first embedded subtitle by itself; the
  `select-streams` answer never includes a text stream, so embedded
  subtitles never show twice.
- Progress reports carry `AudioStreamIndex` and `SubtitleStreamIndex`.

`playback.choose()` takes the first media source: direct play or direct
stream → `/Videos/{id}/stream?static=true&mediaSourceId=…&tag=…`
(`/Audio/…` for audio); otherwise the server's `TranscodingUrl`, with
the `ApiKey`/`api_key` the server puts into it removed (the proxy sends
the token as a header). If the phone can't decode the original, the
player's error page offers **Convert on the Server**, which asks again
with direct play and direct stream disabled and `AllowVideoStreamCopy`
/ `AllowAudioStreamCopy` false, so the server re-encodes both streams
instead of copying a codec the phone failed on into HLS.

**Server side** (read in `Jellyfin.Api/Helpers/MediaInfoHelper.cs` and
`Emby.Server.Implementations/Library/MediaSourceManager.cs`, 10.11):
`SupportsTranscoding` starts as the user's policy
`EnableVideoPlaybackTranscoding` ("Allow video playback that requires
transcoding" in the dashboard), `SupportsDirectStream` as
`EnablePlaybackRemuxing`. For a video the answer then sets
`SupportsTranscoding` anew: false only when converting video, converting
audio and remuxing are all forbidden (read at v10.9.0, v10.10.0 and
v10.11.0). Then a file the phone can't play has no `TranscodingUrl`, and
Ephyra says which setting to turn on instead of a generic error. With
only the first forbidden there is a `TranscodingUrl`, but the server
copies the video into it as it is, whatever the bitrate asked for
(`EncodingHelper.TryStreamCopy`), so the player asks `GET /Users/Me` for
`Policy.EnableVideoPlaybackTranscoding`
([quality](player-controls.md#quality)). `EnableDirectPlay: false` works because the
helper clears the source's `SupportsDirectPlay` before the stream
builder checks it. `EPHYRA_DEBUG=1` logs the server's decision
(`PlaybackInfo: DirectPlay …, Transcoding …, TranscodingUrl …`).

**Error page.** "Can’t Play This" says in one sentence what to do; a
**Details** button under it (`widgets.details_toggle`, closed at
first) shows a small, selectable line for reports, e.g. `DirectPlay ·
mkv · hevc · eac3 · direct play yes · convert allowed · converted stream
none · GStreamer: No decoder available for type 'video/x-h265'.`
(`playback.describe`, `player.gst_reason`). The same line is logged as a
warning.

# Connection lost

Code: `ephyra/stream_health.py` (rules, no GTK), `ephyra/connection_lost.py`
(the page, waiting for the server), `player.py`.

- **Whose fault an error is.** GStreamer only gets a `502` from the media
  proxy and turns it into a text ("Bad Gateway"). So `Connection.forward`
  hands the proxy a `WatchedClient`, which notes in `Connection.stream_lost`
  whether the last request failed because the server was not reached
  (network, TLS, a proxy's login) or a reverse proxy said so (502, 503,
  504). With that, or without a route, an error of a streamed file shows
  **Connection Lost** with **Try Again**; every other error stays
  "Can’t Play This" with Convert on the Server. The same page shows when
  PlaybackInfo can't be asked. A file on the phone never shows it.
- **Going on**: Try Again asks for the stream again and goes on at the
  last position, or where the person had just jumped to. While the page
  is open it also goes on by itself once a route is found: the network's
  changes start a search, and every 10 s the page starts one, as a
  server that comes back is no change of the network. What was paused,
  or whose screen turned off meanwhile (also while the stream is still
  being asked for), comes back paused. Try Again and Convert on the
  Server always play.
- **No endless loop**: when the server answers but its stream keeps
  failing, there is one try by itself until the picture ran again (a
  stream that only started does not count) or the route was really
  gone; then only Try Again.
- The lost stream is stopped on the server when it is replaced or the
  page is left, not at the error: the server could not hear it then.
  The same holds when the connection turns out to be gone while another
  audio track is asked for; the choice is kept for the next try.
  The page does not keep the phone awake.

**A stalled stream** shows the spinner in place of the buttons in the
middle: `StallWatch` looks at the position every 250 ms and calls it
stalled after 1 s without a step forward while playing, after a jump or
a resume until the picture runs. A jump gets 0.5 s first, so that quick
ones don't flash and the buttons stay for repeated taps. Nothing is
paused (see `BUFFERING` [below](#player-playerpy-phosh_toolkitmedia)).
The up-next countdown waits meanwhile.

Tests: `tests/test_player_connection_ui.py` (the demo server stops
answering, `down`, or sending, `stall_after`), `tests/test_stream_health.py`.
Not covered: HLS, whose segments go through the same proxy, and a real
phone network.

# Stopping streams on the server (`sessions.py`)

Seen on the owner's server (2026-11-04): four `jellyfin-ffmpeg` jobs
for the same movie (1080p H.264 remux, TrueHD 7.1, a default PGS
subtitle), each with its own output in `/cache/transcodes`, started
within about 70 s and all still running after 8 minutes, until the LXC
(4 cores, 8 GB) ran out of memory. Each re-encoded the video with
libx264 only to burn in the PGS subtitle. That they came from Ephyra is
inferred from its code, not from the Jellyfin log: the player reported
`Stopped` only after GStreamer had the stream `prepared`, so a stream
left while loading, replaced by a reload or by Convert on the Server
before it played, was never stopped, and every new PlaybackInfo brings
a new `PlaySessionId` and so a new ffmpeg.

What the server does (read at commit `06695fb`, 2026-11-04):

- `POST /Sessions/Playing/Stopped` with a `PlaySessionId` calls
  `KillTranscodingJobs(deviceId, playSessionId)`[^jf-playstate]; with a
  session id given, it kills every job of that session, whatever the
  device id[^jf-transcodemanager]. So `Stopped` alone kills the job.
- `DELETE /Videos/ActiveEncodings?deviceId=…&playSessionId=…` (both
  required) calls the same `KillTranscodingJobs`[^jf-hlssegment], without
  the session bookkeeping.
- PlaybackInfo starts no ffmpeg; the dynamic HLS controller starts it at
  the first segment request[^jf-dynamichls].
- HLS jobs have a kill timer (60 s after the last request), but it is
  only started in `OnTranscodeEndRequest`, when a segment request
  finished[^jf-transcodemanager]. A new job starts with one active
  request; if that first segment request is given up while ffmpeg starts
  (the player was closed), the wait throws on cancellation and the end
  is never counted, so the timer never starts and ffmpeg runs to the end
  of the file[^jf-dynamichls]. Only an explicit stop ends it.
- `Stopped` with `Failed: true` leaves the user's resume position and
  played state alone[^jf-sessionmanager]; without it, a position of 0
  would overwrite the resume point.

What Ephyra does:

- Every stream the player chose is stopped on the server when it is
  left: page closed, reload (another quality, other audio in a converted
  stream, picture subtitle on or off), Convert on the Server, and the
  error page (right
  when GStreamer fails, not only when the page is left; after a
  [lost connection](#connection-lost) once the server can hear it).
  Also before
  `prepared`: then with `Failed: true` and the start position.
- `Stopped` with the stream's `PlaySessionId`; for a converted stream
  also `DELETE /Videos/ActiveEncodings` with the device id and the
  `PlaySessionId`. Errors of one call don't keep the other from going
  out.
- At most one stream per player: a replaced stream is stopped in the
  same worker task, before PlaybackInfo is asked again.
- Only the newest request counts: an answer that arrives after the page
  closed or after a newer request is stopped at once, never played.
- While a converted stream starts, the player shows a spinner and
  "Converting on the server…" instead of the play buttons, so nobody
  taps again because it seems stuck.

# Local media proxy (`phosh_toolkit.proxy`)

GTK plays media with GStreamer (`GtkMediaFile`). GStreamer's HTTP
source and its HLS downloader can't present a client certificate, and
the token must not go into URLs. So the player opens
`http://127.0.0.1:<port>/<secret>/<server path>`:

- a `ThreadingHTTPServer` on 127.0.0.1, random port, a random 32-byte
  path secret (other local programs can't use it);
- each request is forwarded to the **current** route's base URL
  (`Connection.forward`) with the `Authorization` header and the client certificate (libsoup, one
  session per thread), `Accept-Encoding: identity` so lengths stay
  right;
- `Range`/`If-Range` go up, `Content-Type`, `Content-Length`,
  `Content-Range`, `Accept-Ranges` come back, the body is streamed in
  64 KiB chunks; seeking works. Without a length (live transcode) the
  connection closes at the end of the body.
- HLS playlists from Jellyfin use relative URLs, so segments go through
  the proxy too.

# Player (`player.py`, `phosh_toolkit.media`)

GStreamer's `playbin3` (`phosh_toolkit.media.Media`) plays the proxy URL;
video goes to `gtk4paintablesink` (inside `glsinkbin` when it has a GL
context) and its paintable into a `Gtk.Picture`; audio shows the album
cover instead. `Media` offers the part of the `GtkMediaStream` API the
player uses (playing, prepared, ended, timestamp, duration, seekable,
error; play, pause, seek, stop).

**Why not `Gtk.MediaFile`:** in GTK 4.20 (GNOME 51) its GStreamer backend
reads the URI through GIO (`giostreamsrc`). Inside the Flatpak GIO can't
open `http://` (no gvfs), so nothing played, direct or converted: the
phone logged `gtk_gst_media_file_source_setup_cb: assertion 'stream !=
NULL' failed` and `gio_base_src: No input stream provided by subclass`,
then "Failed to pause" (2026-11-04). `playbin3` opens the URL itself
(`souphttpsrc`, `hlsdemux2`). Decision:
[playbin instead of GtkMediaFile](decisions/playbin.md).

Two GStreamer details found while testing: the bus delivered only the
`NULL → READY` state change of `playbin3` with `hlsdemux2` (Python
wrappers of messages from streaming threads don't compare equal to the
pipeline either), so `Media` reads the pipeline state directly every
250 ms; and pausing on `BUFFERING` messages left the pipeline stuck after
`hlsdemux2`'s start-up buffering, so `Media` doesn't.

Jumps in a video land on the key frame before the target, which is
quick. When that lies before the place a jump forward started from,
`Media` repeats the jump exactly (since toolkit `v0.33.2`,
nexumia-de/phosh-toolkit#322); before, a short jump forward in a film
with few key frames went back (#195). The exact jump decodes everything
from the key frame on; how long that takes on the phone with a large
film is not measured.

Resume: after `prepared` it seeks to the stored position. Reports to the
server[^jf-playstate]: `/Sessions/Playing` when prepared, `/Progress`
every 10 s and on play/pause, `/Stopped` whenever a stream is left
(above);
afterwards every open page that shows it loads again
([pages stay right](design.md), rule 10).
While playing, the app inhibits idle and suspend. Taps, double taps,
keys and rotating: [player controls](player-controls.md).

**GStreamer in the phone's runtime** (`gst-inspect-1.0` inside
`de.nexumia.Ephyra.Devel`, GNOME 51 with the `codecs-extra` 26.08
extension, 2026-11-04): `hlsdemux`, `hlsdemux2`, `avdec_h264`,
`avdec_aac`, `avdec_flac`, `gtk4paintablesink`, `glsinkbin`.

**Audio codecs for Blu-ray remuxes** (`gst-inspect-1.0` of
`org.gnome.Platform//51`, GStreamer 1.28.6, with and without
`org.freedesktop.Platform.codecs-extra//26.08-extra`, run with bwrap in
the cloud container on x86_64, 2026-11-04): `avdec_truehd`, `avdec_mlp`
and `avdec_dca` (DTS) are in the GNOME runtime's own libav, with or
without codecs-extra; `avdec_eac3` and `avdec_h264` only with it.
Jellyfin names the codecs `truehd` and `dts`; DTS-HD (MA, HRA) is `dts`
too, with the variant only in the stream's profile (ffprobe's names,
`ProbeResultNormalizer`, `BdInfoExaminer`), and `avdec_dca` decodes its
extensions. So `truehd` and `dts` are in the direct-play audio codecs.
Open: the same check on the phone (aarch64), and whether decoding
TrueHD 7.1 costs much battery ([owner checks](owner-checks.md)).

**Very short files with sound and video never end in GStreamer 1.24**
(#196). When such a file arrives whole while `decodebin3` still sets up
its inputs, one stream is over before the other has begun.
`unblock_pending_input()` then drops the finished stream, and 1.24.2
removes its output without passing the end on. The other sink waits for
it: the position stands at the duration, `ended` stays false and nothing
follows. Loops of `Media` over HTTP (2027-01-01, x86_64):

| File | 1.24.2 (Ubuntu 24.04) | 1.28.2 (Ubuntu 26.04) |
| --- | --- | --- |
| `clip.webm`, sound and video, 3 s | 2 of 196 never ended | 0 of 96 |
| the same cut to 0.7 s | 25 of 712 | 0 of 240 (without `Media`'s `select-streams`) |
| its sound alone, 0.7 s | 0 of 328 | 0 of 270 |

From 1.26.0 on `decodebin3` passes the end on before it removes the
output (read in 1.26.0, 1.26.6, 1.28.2 and 1.28.7; the runtime's 1.28.6
was not tried for this table). So this concerns the tests on Ubuntu 24.04,
not the Flatpak, and a song, which has one stream, in neither. A test that
waits for a track's end plays sound only (`song()` in
`tests/test_album_ui.py`).

**The same fault crashes GStreamer 1.24 with a segmentation fault**
(#201). `remove_input_stream()` frees the finished stream but leaves its
event probe on the pad. From C backtraces of 1.24.2 (2027-01-01, x86_64;
function names from a build of Ubuntu's source with debug symbols):

- **After a seek**: the file is read again, its next end reaches that probe
  (`parse_chain_output_probe()` -> `all_inputs_are_eos()`), which reads the
  freed stream, on a streaming thread while Python waits in the main loop.
- **On stop**: `gst_decodebin3_reset()` -> `reset_input()` looks the stream
  up, finds none and passes `NULL` to `remove_input_stream()`.

1.26.0 and later remove the probe and check for `NULL` (read in 1.26.0,
1.26.6, 1.28.2, 1.28.6 and 1.28.7). 1.24.2 with only these two changes
did not crash in 480 plays of a 0.7 s clip; without them each of 8
processes did, after at most 57. In the GNOME 51 runtime (1.28.6) the 3 s
clip played, sought and ended 228 times without a fault.

So a test with sound and video plays `tests/data/media/tracks.mkv`, 30 s
long: its streams do not end while playback starts. The 3 s `clip.webm` of
the table is no longer in the repository. Runs of one test in several
loops at once, on 1.24.2:

| Test | 3 s clip | `tracks.mkv` |
| --- | --- | --- |
| `test_plays_pauses_and_seeks_through_the_proxy` | 3 crashes, 2 timeouts in 115 | 0 in 90 |
| `test_setup_sign_in_browse_and_play` | 4 crashes in 42 | 0 in 46 |

# Verified (2026-11-04, owner's phone host, GStreamer 1.28.7)

- Audio and subtitles, headless under phoc: `tests/test_media.py` plays
  `tests/data/media/tracks.mkv` (English and German audio, an embedded
  subtitle) with the German track and no subtitle, then switches to
  English without a restart; the UI test chooses German audio and an
  SRT subtitle from the demo server, the label shows it, "Off" hides it.
- A subtitle file through playbin3's `suburi` was tried first: the
  pipeline then often ignored later `select-streams` events (decodebin3
  "Still have streams to activate"; audio switched in 2 of 8 runs
  without a video sink, 5 of 6 with one; 12 of 12 without the file).
- 360×720, turned, and 1000×700 screenshots of the sheet and the
  subtitles over a colour-bar clip.

# Verified (2026-11-04, cloud container, GStreamer 1.24)

- `tests/test_media.py`: a VP8/Vorbis clip (3 s then) through the demo server and
  the proxy plays, pauses, seeks and ends; undecodable data is an error.
- Locally (not in CI, needs `hlsdemux2` and `openh264enc`): a
  Jellyfin-shaped HLS stream (master → main playlist → `hls1/main/N.ts`,
  H.264 + AAC, with `Content-Length` and chunked) through the proxy plays,
  and seeking to 7 s plays to the end.
- Not testable here: the picture through `gtk4paintablesink` (not
  packaged for Ubuntu 24.04); checked on the phone.

# Verified (2026-11-03)

- In the cloud container (GTK 4.14, GStreamer 1.24): a 10 s VP8/Vorbis
  WebM served by the demo server plays through the proxy at 360×720;
  the position and the controls update.
- `tests/test_connection.py`: a range request through the proxy over
  mutual TLS returns `206` with the right bytes and `Content-Range`; the
  token is not in the URL; a wrong path secret gets `404`.
- `tests/test_ui.py`: a file the phone can't decode shows "Can't Play
  This" with "Convert on the Server".

# Verified (2026-11-04, cloud container, stopping streams)

- `tests/test_sessions.py` against the demo server, which records
  `Stopped` and `DELETE /Videos/ActiveEncodings`: a converted stream
  left before `prepared` gets both (with `Failed`), direct play only
  `Stopped`; a replaced stream is stopped before the next PlaybackInfo;
  late answers (after close, or to an older request) are stopped; a
  default PGS subtitle leads to a second request with subtitle `-1` and
  direct play, a chosen one is burned in, a default SRT stays.
- `tests/test_ui.py::test_player_never_leaves_a_transcode_running`
  drives the real player: left while the converted stream's playlist
  request hangs, closed before the server answered, reload on an audio
  switch, the error page and Convert on the Server; every PlaySessionId
  ends with a stop, only one stream at a time. With the old
  `player.py` the first step already fails.
- Screenshots of "Converting on the server…" at 360×720 and 1000×700,
  and of the sheet with a marked PGS subtitle.

# Verified (2026-12-01, phone, nightly Flatpak, public demo server)

An agent ran `de.nexumia.Ephyra.Devel` 0.4.0~dev.20261130.53b5901 in a
hidden headless `cage` at 360×720 with empty data directories, the
in-memory keyring and no audio socket, signed in to the public
`demo.jellyfin.org/stable` (Jellyfin 12.4.0, user `demo`) on mobile
data, with *Away* set to *Original*:

- "Caminandes: Gran Dillama" (H.264 1080p in MP4, 6.9 Mbit/s) played
  as `DirectPlay` (the server allowed direct play, stream and
  transcoding); the picture showed after a few seconds.
- The runtime's decoders in the Flatpak sandbox are software only:
  `avdec_h264`, `avdec_h265`, `avdec_vp9`/`vp9dec`, `dav1ddec` and
  `av1dec` (aom). The sandbox has no `/dev/video*` (the manifest gives
  `devices=dri` only) and VA-API fails to initialise
  (`vaInitialize: unknown libva error`), so H.264 runs through
  `avdec_h264`; there is no v4l2 hardware decoding.
- CPU of the whole process in the first 12 s (buffering and decoding):
  0.93 core, main thread 0.26 core. The phone received ≈ 27 MB in those
  12 s, so playback was stopped there; a 10-minute run does not fit an
  agent's data budget.
- The demo server has no HEVC or AV1 files (12 × H.264 480p,
  4 × H.264 1080p, 1 × MPEG-4 Part 2), so those stay to check with the
  owner's library.

# Open, on the phone


- Whether HEVC and AV1 files play at *Original* (the decoders are
  there, in software); this decides the right default for *Original*.
- Battery and CPU while playing a 1080p file.

[^jf-mediainfo]: Jellyfin server, MediaInfoController
[^jf-playstate]: Jellyfin server, PlaystateController
[^jf-profile]: Jellyfin server, DeviceProfile
[^jf-streambuilder]: Jellyfin server, StreamBuilder
[^jf-streaminfo]: Jellyfin server, StreamInfo
[^jf-mediainfohelper]: Jellyfin server, MediaInfoHelper
[^jf-hlssegment]: Jellyfin server, HlsSegmentController
[^jf-transcodemanager]: Jellyfin server, TranscodeManager
[^jf-dynamichls]: Jellyfin server, DynamicHlsController
[^jf-sessionmanager]: Jellyfin server, SessionManager
