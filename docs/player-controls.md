---
type: Concept
title: Player controls
description: Touch and mouse controls of the video player as phone streaming apps have them - double tap on the sides to seek, big buttons in the middle, a seek bar with the target's time and picture while dragged, a button that turns the player sideways for a portrait phone, the end time, Skip Intro / Skip Credits, the next episode with a countdown that can be turned off, and pausing when the screen turns off; albums played track after track with Previous / Next Track.
tags: [player, controls, gestures, trickplay, touch, rotation, segments, next-episode, autoplay, screen-off, music, album]
resource: ../ephyra/player.py
generated: { by: claude-code/2.1.318, at: 2026-11-05T08:30:00Z }
sources:
  - id: jf-mediastream
    resource: https://github.com/jellyfin/jellyfin/blob/v10.10.7/MediaBrowser.Model/Entities/MediaStream.cs
    title: Jellyfin server 10.10.7, MediaStream.DisplayTitle (order of its parts, LocalizedLanguage only on master)
  - id: jf-segments
    resource: https://github.com/jellyfin/jellyfin/blob/4fbb2a239c1527e44e0c99c44853500f6b2514e3/Jellyfin.Api/Controllers/MediaSegmentsController.cs
    title: Jellyfin server, MediaSegmentsController (GET /MediaSegments/{itemId}, 10.10)
  - id: jf-segment-types
    resource: https://github.com/jellyfin/jellyfin/blob/4fbb2a239c1527e44e0c99c44853500f6b2514e3/src/Jellyfin.Database/Jellyfin.Database.Implementations/Enums/MediaSegmentType.cs
    title: Jellyfin server, MediaSegmentType (Unknown, Commercial, Preview, Recap, Outro, Intro)
  - id: jf-tvshows
    resource: https://github.com/jellyfin/jellyfin/blob/4fbb2a239c1527e44e0c99c44853500f6b2514e3/Jellyfin.Api/Controllers/TvShowsController.cs
    title: Jellyfin server, TvShowsController.GetEpisodes (startItemId, isMissing)
  - id: jf-trickplay-controller
    resource: https://github.com/jellyfin/jellyfin/blob/877251bcaec3780d44b7657c54684dc28646b1c3/Jellyfin.Api/Controllers/TrickplayController.cs
    title: Jellyfin server 10.11.0, TrickplayController (GET /Videos/{itemId}/Trickplay/{width}/{index}.jpg)
  - id: jf-trickplay-info
    resource: https://github.com/jellyfin/jellyfin/blob/877251bcaec3780d44b7657c54684dc28646b1c3/MediaBrowser.Model/Dto/TrickplayInfoDto.cs
    title: Jellyfin server 10.11.0, TrickplayInfoDto (the fields of one width)
  - id: jf-trickplay-manager
    resource: https://github.com/jellyfin/jellyfin/blob/877251bcaec3780d44b7657c54684dc28646b1c3/Jellyfin.Server.Implementations/Trickplay/TrickplayManager.cs
    title: Jellyfin server 10.11.0, TrickplayManager (manifest, tiles, ThumbnailCount)
  - id: jf-trickplay-tile
    resource: https://github.com/jellyfin/jellyfin/blob/877251bcaec3780d44b7657c54684dc28646b1c3/src/Jellyfin.Drawing.Skia/SkiaEncoder.cs
    title: Jellyfin server 10.11.0, SkiaEncoder.CreateTrickplayTile (the order of the pictures in a tile)
  - id: phosh-rotation
    resource: https://gitlab.gnome.org/World/Phosh/phosh/-/blob/main/src/rotation-manager.c
    title: Phosh, rotation manager (orientation lock, monitor transform)
  - id: gtk-screensaver
    resource: https://docs.gtk.org/gtk4/property.Application.screensaver-active.html
    title: GTK 4, Gtk.Application:screensaver-active (since 4.4, needs register-session)
  - id: portal-inhibit
    resource: https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Inhibit.html
    title: XDG Desktop Portal, Inhibit.CreateMonitor and StateChanged (screensaver-active)
  - id: phosh-monitors
    resource: https://gitlab.gnome.org/World/Phosh/phosh/-/blob/main/src/monitor-manager.c
    title: Phosh, monitor manager (org.gnome.Mutter.DisplayConfig, ApplyMonitorsConfig)
---

# What the controls do

The player follows what phone users know from Netflix, YouTube, Prime
Video and Jellyfin's own Android app, within libadwaita's look:

| Input | Where | Action |
| --- | --- | --- |
| Tap | anywhere | show or hide the controls |
| Double tap | left third | back 10 s; every further quick tap another 10 s |
| Double tap | right third | forward 30 s; every further quick tap another 30 s |
| Double tap | middle | nothing more than the first tap |
| Click (mouse) | anywhere | play or pause |
| Double click (mouse) | anywhere | fullscreen on/off |
| Keys | | Space, ←/→ (−10/+30 s), F or F11, Escape |

- **Big buttons in the middle** (video only): back, play/pause and
  forward as round `osd` buttons (56 and 72 px), shown and hidden
  together with the header and the seek bar. Music has its buttons in
  the bottom bar instead ([albums](#albums)). While the stream stands
  still a spinner takes their place
  ([stalled stream](playback.md#connection-lost)). Back and forward,
  also those for music, have their seconds under the arrow ("10", "30",
  #127): they look alike otherwise, and touch never shows a tooltip.
- **Header** (#127): Playback Settings, Rotate and Fullscreen, 44 px
  like Back. A narrow player (below 600 px, `Rotator.narrow`) has no
  Fullscreen button, since Rotate goes fullscreen, except to leave
  fullscreen. That leaves the title about 60 px more.
- **Seek feedback**: a double tap hides the controls and shows a round
  bubble on the tapped side with an arrow and the seconds skipped so far
  ("20 s"); it fades after 0.8 s.
- **Skip lengths** stay at 10 s back and 30 s forward, Jellyfin's
  defaults, the same for buttons, keys and double taps.
- A single tap on the sides waits for GTK's double-click time (400 ms by
  default) so it can still become a double tap; a tap in the middle acts
  at once. The tap gesture is on the overlay, so taps on the buttons stay
  with the buttons.
- Touch and mouse are told apart by the event's input source
  (`Gdk.InputSource.TOUCHSCREEN`). A mouse click plays or pauses as in
  web players; touch never pauses by accident.

# Seek bar

Code: `ephyra/seek_bar.py` (the bar and the time above it), `PlayerPage`
(`_seek_from_bar`, `_on_bar_held`). The same for videos and music (#126).

- **Dragging** moves only the thumb. The time it stands for is above it
  in large digits ("1:12:40"), kept inside the player's sides; the
  jump comes once, when the bar is let go. Before, every small movement
  was a jump, for a stream a new request each and for a converted one
  possibly a new conversion.
- **A tap** on the bar jumps when the finger lifts: at the press nobody
  knows yet whether it becomes a drag. **Keys and the mouse wheel** jump
  at once.
- **While the bar is held** the video plays on, but does not move the
  thumb; the time under the bar stays the video's, to compare with. The
  controls stay visible, the countdown to the next episode waits, and a
  video that ends meanwhile neither closes the player nor starts the
  next one until the bar is let go: a jump back then plays on, anything
  else ends it.
- Touching the thumb without moving it does not jump, nor does a touch
  the system takes over (`TOUCH_CANCEL`); the thumb then goes back to
  where the video is, also while paused. A stream that can't jump keeps
  its thumb where the video is.
- Press and release come from a `GtkEventControllerLegacy` in the capture
  phase: `GtkRange`'s own gestures claim the press, which ends any other
  gesture on the bar. The time is a label over the video, not a popover,
  so it turns with the player.

## Preview picture

Code: `ephyra/trickplay.py` (which picture belongs to a time, no GTK),
`ephyra/seek_preview.py` (loading and drawing), `SeekBar` places it (#153).

While the bar of a video is dragged, a picture of the target is above the
time when the server has trickplay images: 160 px wide, at most 120 px
high, kept inside the player's sides like the time.

- **Only the time**, as before, without trickplay images, offline, for a
  video the server does not know, and for music. Also while the bar is
  touched but not moved further than GTK's drag threshold: a tap jumps at
  once and would load a tile for nothing.
- **One request at a time**: a tile that is not here yet leaves a black
  frame. When its answer comes and the thumb is on another tile by then,
  that one is asked for next, not the ones passed on the way. A tile the
  server does not send is not asked for again during the same drag.
- Up to three tiles, at most 96 MB together, stay in memory while the
  player is open (one of the server's default size takes about 23 MB);
  nothing is written to the disk. Leaving the player drops them.
- A width whose tiles have more than 25 million pixels is not used (640 px
  at 16:9 and 10 × 10 just fits): a tile is decoded as a whole.
- **Turned player** (360 px high): there are only 56 px between the round
  buttons in the middle and the time's place, too few for a picture one
  can recognise a scene in. The buttons fade out while the picture is
  there and come back when the bar is let go or the tile does not come.
  Upright and on the desktop
  there is room for both.
- The outermost pixels of a picture are left out: scaling mixes the
  neighbours in the tile into them.

What the server has (10.9 or newer, read in 10.9.0, `327f92bb`, and
10.11.0, `877251bc`):

- An item's field `Trickplay`: `{media source id: {width: info}}`, `{}`
  without images. `GET /Items/{id}` sends it always, lists only when asked
  with `fields=Trickplay`; so the player asks for the item once when a
  video starts from a list, and not when it comes from its detail page.
- `info`[^jf-trickplay-info]: `Width` and `Height` of one picture in
  pixels, `TileWidth` and `TileHeight` in **pictures** per row and column
  of a tile, `ThumbnailCount`, `Interval` in ms. The server's defaults are
  320 px, 10 × 10 and 10 s. With several widths Ephyra takes the smallest
  of at least 320 px (160 px on a HiDPI screen), else the largest.
- The picture at a time is number ⌊ms / `Interval`⌋, counted from the left
  and then down through a tile[^jf-trickplay-tile], then on in the next.
  Every tile has the full size; what the last one does not fill is black.
- `GET /Videos/{itemId}/Trickplay/{width}/{index}.jpg`[^jf-trickplay-controller]
  is one tile. The token goes into the header, as for posters. The route
  takes a `mediaSourceId` but does not use it, so the media source's id is
  the item id in the path: every version of a film is an item of its own.
- `ThumbnailCount` is the number of **tiles** when the server took over
  tiles it found on the disk[^jf-trickplay-manager]. Ephyra uses it only
  to repeat the last picture until the end of the video, and only when it
  covers at least half of it.

# End time, skipping and the next episode

Code: `ephyra/segments.py` (rules, no GTK), `ephyra/skipper.py` (what
shows when), `ephyra/upnext.py` (the card), `Window.play_instead`.

- **End time**: "Ends at 22:14" left of the duration in the bottom bar,
  from now plus the remaining time, updated every second (also while
  paused, when the end moves on). Same wording as on the detail page
  (`text.ends_after`).
- **Next Episode** (`media-skip-forward-symbolic`) at the right end of
  the row under the seek bar, for an episode that has a next one. It
  plays it at once. It is there at every width (#127), so it stays in its
  place when the phone is turned and is never next to Fullscreen, where
  it was hit by mistake. Its room is kept for every episode, so the seek
  bar does not move when the answer arrives; its 44 px reach over the
  edges of its 26 px row (`.ephyra-next`).
  The bar is hidden on the "Can't Play This" page, so that page has a
  Next Episode button of its own.
  The next one comes from `GET /Shows/{seriesId}/Episodes?startItemId=…
  &isMissing=false&limit=2`: the server skips the list up to the given
  episode, so the second item is the next one, across seasons[^jf-tvshows].
  Not `/Shows/NextUp`, which answers the next *unwatched* episode, not the
  one after the episode playing.
- **Skip buttons**: Jellyfin 10.10 lists an item's segments at
  `GET /MediaSegments/{itemId}`[^jf-segments] (filled by segment
  providers such as the intro skipper plugin; empty without one). Types
  `Intro`, `Recap`, `Preview`, `Commercial`, `Outro`[^jf-segment-types]
  get a **Skip Intro / Recap / Preview / Ad / Credits** pill (accent
  colour, bottom right) while the position is inside the segment,
  hidden in its last second; it jumps to the segment's end. `Unknown`
  and segments shorter than 1 s are ignored. Jellyfin 10.9 answers 404,
  which counts as no segments.
- **Up next** (episodes with a next one): from the start of the credits
  (an `Outro` starting in the last quarter) or, without marked credits,
  30 s before the end, a card in the bottom right shows "Next episode in
  10 s", `S2:E1 · Name`, **Play Now** and **Cancel**; the episode's still
  only from 480 px width (at 360 px it pushed the card off the screen).
  It counts down only while playing; at 0, or when the episode ends, the
  next one starts. Cancel hides it and the episode ends as before (the
  player closes). Seeking back before the credits offers it again. While
  the card shows, Skip Credits does not.
- **Changing episodes** replaces the player page in the navigation stack
  without an animation (`AdwNavigationView.replace`), so back leads to
  the page the first episode was started from. The old stream is stopped
  on the server first (as always, [playback](playback.md#stopping-streams-on-the-server-sessionspy)),
  fullscreen stays, and a player turned sideways stays turned. The next
  episode starts at its own resume position.
- The skip pill and the card take taps only while shown (`can_target`),
  like the track sheet below, and sit, as the subtitles do, above the bar
  while the controls show (`PlayerPage._lift` measures it), near the edge
  otherwise.
- **Play Now** keeps the accent through a rule in `style.css`: from
  libadwaita 1.6 on, `.osd` sets the accent variables to white for all it
  holds, which made it as grey as Cancel (#127).
- Found while testing: a player created turned inside a landscape window
  kept laying itself out and starved the main loop (idle callbacks never
  ran). The rotation is carried over only while the window is portrait,
  the only case the rotate button is offered in.

# Autoplay and the screen turning off

Code: `Account.auto_next` and `Account.play_screen_off`
(`ephyra/settings.py`), Preferences → General → **Playback**,
`Skipper.auto_next`, `ephyra/screen_off.py`.

- **Play Next Episode Automatically** (on by default, as before): with
  it off there is no up-next card, Skip Credits shows over the credits
  instead, and the player closes at the end. The Next Episode button
  in the header still plays the next one on request.
- The same setting is the **Autoplay Next Episode** switch on top of
  the player's [Playback Settings](#playback-settings) sheet, for an
  episode with a next one, as streaming apps such as Crunchyroll keep
  it in their player's settings menu (owner, 2026-11-08). Changing it
  there saves the preference and takes effect at once (the card goes
  away or comes back). A first version had a toggle button in the
  bottom bar; the owner preferred the settings sheet.
- **Keep Playing With Screen Off** (off by default, the owner's choice):
  off, a playing video pauses when the screen turns off and stays paused
  until Play is pressed. Music always plays on. While the player is open
  Ephyra inhibits idle and suspend, so the screen only turns off by the
  power button.
- How the screen state is known: `Gtk.Application:screensaver-active`,
  which GTK tracks only with `register-session` set[^gtk-screensaver];
  the application sets it. Outside a sandbox GTK follows
  `org.gnome.ScreenSaver`, in the Flatpak the Inhibit portal's
  monitor (`StateChanged` with `screensaver-active`)[^portal-inhibit],
  so no extra `--talk-name` is needed. Phosh implements
  `org.gnome.ScreenSaver`; whether its power-button blank sets it
  active is not yet checked on the phone.
- With the setting on, GStreamer goes on decoding the picture while
  the screen is off; dropping the video track then would save battery
  but is not done.

# Playback settings

The header's **Playback Settings** button (`emblem-system-symbolic`;
always there for a streamed video; for a file on this device only with
more than one audio track, any subtitle, or a next episode) opens a sheet inside the player
(`ephyra/settings_sheet.py`, formerly the Audio and Subtitles sheet):
the Autoplay Next Episode switch on top across the whole width, then
radio rows for the subtitles with **Off** first, the audio tracks (both
with their [names](#track-names)) and the
[quality](#quality): what is used most comes first (#125). Side by side when the player is at least
600 px wide (turned phone, desktop), stacked otherwise; long lists
scroll. A choice in a group (not the switch), a tap beside the sheet, its close button or Escape
closes it (it covers the bottom of the video, where the subtitle shows).
While closed it takes no taps (`can_target` false): the closed revealer
still covered the whole video and swallowed the taps meant for the
buttons in the middle (owner, on the phone, 2026-11-04;
`tests/test_ui.py` now picks the widget under each button).
While it is open the header bar, the timeline and the buttons in the
middle stay hidden, also when playback events or pointer movement would
show them, and come back when it closes, as in phone players: the bars
are drawn over the video, so they covered the bottom of the sheet
(owner, on the phone, 2026-11-04). libadwaita 1.6's `AdwBottomSheet`
would be the stock widget for this, but the host's libadwaita 1.5 (tests,
screenshots) doesn't have it.
It is a sheet in the player and not a popover, because popovers are
separate surfaces and would not turn with the player. What happens on
a choice: [playback](playback.md#audio-and-subtitles).

## Quality

The choices of Preferences → General → Streaming Quality
(`settings.QUALITIES`), the one the stream was asked for with checked,
so nobody has to know whether the phone counts as At Home or Away (#125).

- A choice asks the server for the stream again and goes on at the same
  position, with the same tracks, and paused if it was paused.
- It counts for this video and the next episodes played on from it
  (`PlayerPage.quality`), also when the route changes meanwhile. The
  preferences stay as they are and count again for the next video that
  is opened.
- A file on this device has no such group.
- When the user's account may not have videos converted, the group says
  so and its rows can't be chosen: the server would send the video as it
  is, whatever the limit, or nothing at all. The user's policy is asked
  for once per video (`Jellyfin.may_convert_videos`), because the
  stream's `SupportsTranscoding` mostly stays true
  ([playback](playback.md#what-to-play-playbackpy)). The group stays visible, so
  there is a place that explains it.

## Track names

`ephyra/track_names.py` (#127). Jellyfin's `DisplayTitle` reads "English -
AAC - Stereo - Default". The row's title is the language, "German
(Forced)" for forced subtitles, and dimmed below it is what else matters:
the track's own title ("Commentary"), "Stereo" or "5.1", "Hearing
impaired", "Converted on the server". Codec and subtitle format are left
out; only audio tracks that would look the same get their codec, and
tracks still the same after that "Track 1", "Track 2".

The server sends the language's name only inside `DisplayTitle`: after
the track's own title, before the codec, and not at all when the title
has it already[^jf-mediastream]. Versions after 10.11 also send
`LocalizedLanguage`. For the 20 languages with two ISO 639-2 codes
("ger", "deu") Jellyfin 10.10 may show the code; those have a table.
Without a language the track's own title is the row's title, else
"Unknown Language". Subtitles beside a file in a video folder keep the
code from the file name ("DE").

# Rotate to landscape

A **Rotate to Landscape** button in the header (video only, shown while
the window is portrait) turns the whole player a quarter clockwise and
goes fullscreen; the phone is then held turned counter-clockwise, as
Android apps do in landscape. **Rotate Back** undoes it and leaves
fullscreen if rotating entered it. If the display itself turns to
landscape (auto-rotate), Ephyra drops its own rotation; in a landscape
window the button is hidden.

`ephyra/rotator.py` allocates the player with a `Gsk.Transform`
(translate by the width, rotate 90°) and swapped width and height. GTK
applies the transform to drawing and to input, so taps, the seek bar
and the double-tap zones work in the turned player
(`tests/test_player.py` checks the corner mapping and picking).

Why not turn the display: Phosh turns outputs only in its rotation
manager, following the accelerometer unless the orientation lock
(`org.gnome.settings-daemon.peripherals.touchscreen orientation-lock`)
is set[^phosh-rotation]; other programs can only change the transform
through `org.gnome.Mutter.DisplayConfig.ApplyMonitorsConfig`[^phosh-monitors].
A Flatpak needs `--talk-name=org.gnome.Mutter.DisplayConfig` for that,
the change is global (it stays if the app crashes) and auto-rotate turns
it back. Decision: [rotate in the app](decisions/rotate-in-app.md).

# Albums

Issue #49: an album plays as an album, and the player for music has
touch-sized controls.

- **Queue**: a track started from an album's page (its row, its play
  button, or the page's Play / Resume) plays the album's tracks after
  it, in the page's order (`ParentIndexNumber,IndexNumber,SortName`, disc
  by disc). `ephyra/track_queue.py` holds the tracks and the index; at a
  track's end the player is replaced by one for the next track (no
  animation, as for the next episode, `window.play_instead`), so back
  still leads to the album page, and each track has its own stream,
  start, progress and stop report. After the last track the player
  closes. A track played from elsewhere (search, home) plays alone.
- **Previous Track / Next Track** (`media-skip-backward/forward-symbolic`)
  around back 10 s, play/pause and forward 30 s, shown only with more
  than one track; Next Track is greyed on the last one. Previous Track
  in the first 5 s goes to the track before, later (or on the first
  track) back to the start of this one, as music players do.
- **Album page Play**: plays the album from its first track. **Resume**
  instead when a track was listened to (played or started): it goes on
  with the track listened to last (`UserData.LastPlayedDate`, else the
  highest number), at its position if the server kept one, else with the
  track after it; the line under the button names that track ("From 3.
  Slack Water"). Play from Start (round button) starts at track 1. When
  the last track was listened to last, the button says Play again.
- **Music player**: the bars stay (they never hide, there is nothing
  under them) and the content sits between them: the square cover
  (240 px), the track's name in `title-2` and its artists (else the
  album artist) under it. The header shows the album and "Track 2 of
  4". Bottom bar: seek bar, elapsed time and duration under its ends,
  "Ends at …" on its own line, then the five buttons, round, at least
  48 px (play/pause 56 px, `suggested-action`; `.ephyra-audio-transport`
  in `style.css`, toolkit adaptive rules 10/11 ask for 44 px). No
  fullscreen button, double click or F key for music. `ephyra/audio_view.py`.
- **Short windows** (a landscape phone, 720×360, leaves about 165 px
  between the bars): an `AdwBreakpointBin` over the space between the
  bars puts a 112 px cover beside the names below 340 px of height, and
  leaves the cover out below 150 px (the 360×294 minimum window), so
  nothing runs under the header or the bottom bar.
- Tracks the server sends without their album's fields (the demo
  library's) get the album's id, name, artist and cover from the album
  page, so the player shows the cover.
- Tested by `tests/test_track_queue.py` and `tests/test_album_ui.py`
  (album page, the next track at the end of a 3 s clip, Next and
  Previous Track, button sizes, the player at 720×360).

# Verified (2026-11-04)

- Headless phoc at 360×720 (scale 2) and 1000×700 on the owner's phone
  host with a colour-bar clip: buttons readable over the picture, bubble
  on the tapped side, the turned player fills the screen; at 1000×700
  the rotate button is hidden.
- `tests/test_ui.py`: double tap seeks back and counts up the bubble,
  the controls hide, rotating enters and leaves fullscreen.

- Audio and subtitle sheet at 360×720, turned (two columns) and
  1000×700; the subtitles stay above the controls while they show.

- 2026-11-05, cloud container (GTK 4.14, libadwaita 1.5, GStreamer
  1.24): `tests/test_ui.py::test_skip_intro_end_time_and_next_episode`
  plays a 30 s clip as a demo episode with an intro and credits: Skip
  Intro jumps past the intro, the end time shows, the card appears at the
  credits, Cancel and seeking back work, the countdown starts S2:E1 in
  place of the player and keeps it turned. `tests/test_segments.py`
  covers the rules and the API calls against the demo server (next
  episode across seasons, none after the last, 404 on old servers).
  Broadway screenshots at 360×720 and 1000×700 of the skip pill and the
  card (the header bar does not show in Broadway screenshots of the
  player, also on `main`).

- 2026-11-08, cloud container (GTK 4.14, libadwaita 1.5): the UI test
  turns autoplay off in the player (card gone, Skip Credits shown, the
  player closes at the end, the preference saved) and checks the
  preference rows; `tests/test_screen_off.py` checks the pause with a
  stand-in for the application's property. Preferences screenshot at
  360×720; the Playback Settings sheet rendered at 360×720 upright and
  turned under Xvfb with Phosh's button layout (`:close`). Measured
  there: the player's header needs 321 px with back, Playback Settings,
  Rotate, Next Episode, Fullscreen and close; Xvfb's default layout
  with minimize and maximize adds 74 px and overflows 360 px, which
  Phosh does not show.

- 2026-12-23, cloud container (GTK 4.14, libadwaita 1.5):
  `tests/test_player_quality_ui.py` against the demo server, which
  records the bitrate asked for but converts nothing. Sheet rendered
  under Xvfb at 360×720, 720×360 (dark) and 1000×700.
- 2026-12-23, cloud container (GTK 4.14, libadwaita 1.5):
  `tests/test_seek_bar_ui.py` drags with a real X pointer (XTEST) over a
  playing 30 s clip. Looked at with the bar held at 360×720 upright and
  turned, 1000×700, and for music in the light style.
  A press that lands on the thumb keeps its distance to the thumb's
  middle for the whole drag (`GtkRange`), so tests drag past the ends to
  reach them (`START`, `END` in `tests/seeking.py`, #173).

- 2026-12-23, cloud container (#127), both with GTK 4.14 / libadwaita 1.5
  and with GTK 4.24 / libadwaita 1.9 ([how](dev-environment.md#a-newer-libadwaita)):
  `tests/test_player_buttons_ui.py`, and pictures of the player, the
  sheet and music at 360×720 upright and turned and at 1000×700. The
  test for Play Now's colour fails with 1.9 without the rule; 1.5 passes
  either way. Track names were made up from Jellyfin's source, not taken
  from a real server.
- 2026-12-23, cloud container (#153, GTK 4.14, libadwaita 1.5):
  `tests/test_seek_preview_ui.py` with a mouse pointer and tiles made by
  the test. Looked at with 16:9, 4:3 and upright pictures at 360×720
  upright and turned and at 1000×700, light and dark.

# Open

- On the phone, with a real server: changing the quality while a video
  stutters on mobile data, and how long the converted stream takes to go
  on.
- The preview picture with a real server's tiles and on the phone: how
  long a tile takes on mobile data, and whether drawing from it is smooth.
- Dragging the seek bar with a finger on the phone: the tests have a mouse
  pointer only. Touch events from Chromium through GTK's Broadway backend
  dragged it with one jump (2026-12-23, by hand); a cancelled touch did not
  come through there.

- Albums with a real server: whether Jellyfin keeps a position for
  music tracks (Resume then goes on inside the track) or only marks
  them played (Resume goes on with the next track); both are handled.

- On the phone: does the power button make `screensaver-active` true
  (through the portal in the Flatpak), so the video pauses; and does a
  video kept playing go on with the screen off.

- On the phone: the countdown and the switch to the next episode with a
  real server and the intro skipper plugin's segments.
- Real touch on the phone: the 400 ms wait before a side tap shows the
  controls, and whether phoc's touch events reach the gesture as
  `TOUCHSCREEN`.

[^jf-mediastream]: Jellyfin server, MediaStream.DisplayTitle
[^jf-trickplay-controller]: Jellyfin server, TrickplayController
[^jf-trickplay-info]: Jellyfin server, TrickplayInfoDto
[^jf-trickplay-manager]: Jellyfin server, TrickplayManager
[^jf-trickplay-tile]: Jellyfin server, SkiaEncoder.CreateTrickplayTile
[^phosh-rotation]: Phosh, rotation manager
[^phosh-monitors]: Phosh, monitor manager
