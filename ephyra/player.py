"""The player: GStreamer plays the local proxy URL (docs/playback.md);
touch controls over the video (docs/player-controls.md), progress
reported to the server."""
import logging
from datetime import datetime

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from phosh_toolkit import route
from phosh_toolkit.media import Media

from ephyra import audio_view, connection_lost, playback, text, widgets
from ephyra.connection import OFFLINE
from ephyra.offline.local import stream_for
from ephyra.videos.stream import stream_for as video_stream_for
from ephyra.rotator import Rotator
from ephyra.screen_off import ScreenOffPause
from ephyra.seek_bar import SeekBar
from ephyra.seek_preview import SeekPreview
from ephyra.sessions import Sessions
from ephyra.skipper import Skipper
from ephyra.stream_health import StallWatch, is_connection_error
from ephyra.subtitle_view import EDGE, SubtitleView
from ephyra.taps import SeekBubbles, tap_action, tap_zone  # noqa: F401 (tests)
from ephyra.settings_sheet import SettingsSheet, quality_group, track_groups

log = logging.getLogger("ephyra.player")

REPORT_EVERY = 10      # seconds between progress reports
HIDE_AFTER = 3         # seconds until the controls hide while playing
SKIP_BACK, SKIP_FORWARD = 10, 30
STALL_CHECK = 250      # ms between looks whether the stream runs
RESTART_AFTER = 5      # seconds into a track: Previous Track restarts it


class PlayerPage(Adw.NavigationPage):
    def __init__(self, window, item, start=0, force_transcode=False,
                 rotated=False, rotation_fullscreen=False, queue=None,
                 quality=None):
        """`rotated`, `rotation_fullscreen`: carried over from the
        episode before, so the next one plays turned as it was. `queue`:
        the album's tracks (TrackQueue), played on after this one.
        `quality`: the bitrate chosen in the player, also carried over;
        None: the preferences' one for the route."""
        super().__init__(title=item.get("Name", ""), tag="player")
        self.window = window
        self.conn = window.connection
        self.item = item
        self.start = start
        self.force_transcode = force_transcode
        self.stream = None
        self.media = None
        self.started = False
        self.stopped = False
        # The person (or the screen turning off) paused: a stream asked
        # for again then waits instead of playing.
        self.paused = False
        self.stall = StallWatch()
        self.lost = connection_lost.ConnectionWait(self.conn, self._go_on)
        # The stream being replaced, and what the server could not be told
        # to stop because the connection was lost (_end_stream()).
        self._replaced = self._left = None
        self._timers = []
        self._hide_timeout = 0
        self._single_tap = 0
        self._rotation_fullscreen = rotation_fullscreen
        self._keep_window = False   # handing over to the next episode
        self._inhibit = 0
        self._media_handlers = []
        # Track choice: None lets the server pick from the user's
        # language settings, subtitle -1 is off.
        self.audio_index = None
        self.subtitle_index = None
        self.quality = quality
        self._asked_bitrate = None   # what the current stream was asked with
        self.may_convert = None      # the user's right, None: not known yet
        self.is_video = item.get("MediaType") != "Audio"
        self.queue = queue
        self.offline = window.offline
        # A downloaded file plays from the phone (docs/downloads.md).
        self.is_local = False
        self.finished = False
        self.proxy = window.proxy
        # The server side of the streams: at most one per player, stopped
        # when replaced or left (docs/playback.md).
        self.sessions = Sessions(self.conn.jellyfin, self.conn.call)

        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN,
                                   hexpand=True, vexpand=True)
        if self.is_video:
            self.picture.add_css_class("ephyra-video")
        self.stack = Gtk.Stack()
        self.stack.add_named(self._loading(), "loading")
        overlay = Gtk.Overlay(child=self.picture)
        overlay.add_overlay(self._waiting())
        # Subtitles are drawn here, not by GStreamer (docs/playback.md).
        self.subtitle_view = SubtitleView(
            self.conn.call, self.conn.jellyfin,
            lambda: self.media.position_now() if self.media else None,
            window.toast)
        self.subtitle_label = self.subtitle_view.label
        overlay.add_overlay(self.subtitle_label)
        self.seek_bubbles = SeekBubbles()
        self.bubbles = self.seek_bubbles.bubbles
        for bubble in self.seek_bubbles.overlays:
            overlay.add_overlay(bubble)
        self.transport = self._transport()
        if self.is_video:
            # Phone players put the big buttons in the middle of the video.
            self.center = Gtk.Revealer(child=self.transport, reveal_child=True,
                                       transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                       halign=Gtk.Align.CENTER,
                                       valign=Gtk.Align.CENTER)
            overlay.add_overlay(self.center)
        else:
            self.center = None
        # Skip Intro / Credits and the next episode, bottom right.
        self.skipper = Skipper(window.images, self.seek_to, self.play_next,
                               lambda: self.overlay.get_width())
        self.skipper.auto_next = self.conn.account.auto_next
        for widget in self.skipper.overlays:
            overlay.add_overlay(widget)
        self.sheet = SettingsSheet(self.close_settings)
        overlay.add_overlay(self.sheet)
        self.overlay = overlay
        self.stack.add_named(overlay, "video")

        # Music keeps its bars: the cover sits between them.
        self.view = Adw.ToolbarView(content=self.stack,
                                    extend_content_to_top_edge=self.is_video,
                                    extend_content_to_bottom_edge=self.is_video,
                                    top_bar_style=Adw.ToolbarStyle.FLAT,
                                    bottom_bar_style=Adw.ToolbarStyle.FLAT)
        if self.is_video:
            title = item.get("Name", ""), \
                text.title(item) if item.get("Type") == "Episode" else ""
        else:
            title = audio_view.window_title(item, queue)
        header = Adw.HeaderBar(title_widget=Adw.WindowTitle(
            title=title[0], subtitle=title[1]))
        header.add_css_class("ephyra-player-header")
        self.fullscreen_button = Gtk.Button(icon_name="view-fullscreen-symbolic",
                                            tooltip_text="Fullscreen",
                                            visible=self.is_video)
        self.fullscreen_button.update_property([Gtk.AccessibleProperty.LABEL],
                                               ["Fullscreen"])
        self.fullscreen_button.connect("clicked", lambda *_: self.toggle_fullscreen())
        header.pack_end(self.fullscreen_button)
        self.rotate_button = Gtk.Button(icon_name="object-rotate-left-symbolic",
                                        visible=self.is_video)
        self.rotate_button.connect("clicked", lambda *_: self.toggle_rotation())
        header.pack_end(self.rotate_button)
        # Autoplay, tracks and quality in one sheet, as in streaming apps'
        # settings menus (docs/player-controls.md#playback-settings).
        self.settings_button = Gtk.Button(icon_name="emblem-system-symbolic",
                                          tooltip_text="Playback Settings",
                                          visible=False)
        self.settings_button.update_property([Gtk.AccessibleProperty.LABEL],
                                             ["Playback Settings"])
        self.settings_button.connect("clicked", lambda *_: self.open_settings())
        header.pack_end(self.settings_button)
        for button in (self.fullscreen_button, self.rotate_button,
                       self.settings_button):
            button.add_css_class("ephyra-touch")
        # The osd colours sit on a box around the header: a header bar in a
        # toolbar view has no background and inherits its colour.
        self.top_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.top_bar.append(header)
        self.view.add_top_bar(self.top_bar)
        if self.is_video:
            self.stack.connect("notify::visible-child-name",
                               self._update_top_bar)
        self.bottom_bar = self._controls()
        self.view.add_bottom_bar(self.bottom_bar)
        self.rotator = Rotator(self.view)
        self.rotator.props.rotated = rotated
        self.rotator.connect("notify::portrait", self._on_portrait)
        self.rotator.connect("notify::narrow", self._update_fullscreen_button)
        self._update_rotate_button()
        self._update_fullscreen_button()
        self.set_child(self.rotator)

        # On the overlay, not the picture: taps on the buttons above the
        # video stay with the buttons.
        click = Gtk.GestureClick()
        click.connect("released", self._on_tap)
        overlay.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda *_: self._show_controls())
        self.view.add_controller(motion)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self.connect("hidden", self._on_hidden)
        self.screen_off = ScreenOffPause(
            window.get_application(),
            lambda: not self.is_video or self.conn.account.play_screen_off,
            self._pause_for_screen_off)
        self._fullscreen_handler = window.connect("notify::fullscreened",
                                                  self._on_fullscreened)
        self.prepare()

    # --- widgets -----------------------------------------------------

    def _update_top_bar(self, *_):
        """Light on dark over the video in both styles; the loading and
        error pages are on the window's background (#148)."""
        if self.stack.get_visible_child_name() == "video":
            self.top_bar.add_css_class("osd")
        else:
            self.top_bar.remove_css_class("osd")

    def _loading(self):
        page = widgets.loading_page()
        page.set_title(self.item.get("Name", ""))
        return page

    def _waiting(self):
        """Spinner while GStreamer starts the stream; for a converted one
        also why it takes long, so nobody taps again (each new request
        would be one more conversion on the server)."""
        self.converting = Gtk.Label(label="Converting on the server\u2026",
                                    wrap=True, justify=Gtk.Justification.CENTER)
        self.converting.add_css_class("heading")
        self.waiting = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                               can_target=False, visible=False)
        self.waiting.add_css_class("osd")
        self.waiting.add_css_class("ephyra-waiting")
        self.waiting.append(widgets.spinner())
        self.waiting.append(self.converting)
        return self.waiting

    def _controls(self):
        self.preview = SeekPreview(self.conn.call, self.conn.jellyfin) \
            if self.is_video else None
        self.seek_bar = SeekBar(
            self.overlay, lambda: bool(self.media and self.media.is_seekable()),
            self._seek_from_bar, self._on_bar_held, self.preview)
        self.scale = self.seek_bar.scale
        self.position_label = Gtk.Label(label="0:00")
        self.position_label.add_css_class("numeric")
        self.duration_label = Gtk.Label(label="")
        self.duration_label.add_css_class("numeric")
        # "Ends at 22:14", next to the duration, as Jellyfin's player has it.
        self.ends_label = Gtk.Label(label="", visible=False)
        self.ends_label.add_css_class("numeric")
        self.ends_label.add_css_class("dimmed")
        if not self.is_video:
            return audio_view.bar(self.scale, self.position_label,
                                  self.duration_label, self.ends_label,
                                  self.transport)
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0,
                      margin_start=6, margin_end=6, margin_bottom=6)
        bar.add_css_class("osd")
        bar.add_css_class("toolbar")
        bar.append(self.scale)
        end = Gtk.Box(spacing=12)
        end.append(self.ends_label)
        end.append(self.duration_label)
        # Far from Fullscreen, which was missed for it in the header (#127).
        self.next_button = self._button("media-skip-forward-symbolic",
                                        "Next Episode", self.play_next)
        self.next_button.add_css_class("circular")
        self.next_button.add_css_class("ephyra-touch")
        self.next_button.add_css_class("ephyra-next")
        self.next_button.set_visible(False)
        end.append(self.next_button)
        row = Gtk.CenterBox()
        if self.item.get("Type") == "Episode":
            # The button comes a moment after the video: keep its room, so
            # that the seek bar does not move under a finger.
            row.set_size_request(-1, 26)     # .ephyra-next in style.css
        row.set_start_widget(self.position_label)
        row.set_end_widget(end)
        bar.append(row)
        return bar

    def _transport(self):
        """Back, play/pause, forward: large round buttons over the video,
        in the bottom bar for audio, there between Previous and Next
        Track."""
        buttons = Gtk.Box(spacing=24 if self.is_video else 12)
        self.play_button = self._button("media-playback-start-symbolic", "Play",
                                        self.toggle_play)
        self.play_button.add_css_class("circular")
        buttons.append(self._skip_button("media-seek-backward-symbolic",
                                         "Back", SKIP_BACK, -SKIP_BACK))
        buttons.append(self.play_button)
        buttons.append(self._skip_button("media-seek-forward-symbolic",
                                         "Forward", SKIP_FORWARD, SKIP_FORWARD))
        if self.is_video:
            buttons.add_css_class("ephyra-transport")
            for button in (buttons.get_first_child(), buttons.get_last_child()):
                button.remove_css_class("flat")
                button.add_css_class("circular")
                button.add_css_class("osd")
                button.set_valign(Gtk.Align.CENTER)
            self.play_button.remove_css_class("flat")
            self.play_button.add_css_class("osd")
            self.play_button.add_css_class("ephyra-play")
        else:
            self.previous_button, self.next_track_button = audio_view.track_buttons(
                buttons, self.play_button, self._button, self.queue,
                self.previous_track, lambda: self.play_track(1))
        return buttons

    def _settings_groups(self):
        if not self.stream or not self.is_video:
            return []
        groups = track_groups(self.stream, self.choose_subtitle,
                              self.choose_audio)
        if not self.is_local:
            groups.append(quality_group(self.stream, self._asked_bitrate,
                                        self.choose_quality,
                                        self.may_convert is not False))
        return groups

    def _update_settings_button(self):
        self.settings_button.set_visible(bool(self._settings_groups())
                                         or self._has_next())

    def _has_next(self):
        return self.is_video and self.skipper.next_episode is not None

    def open_settings(self):
        switches = []
        if self._has_next():
            switches.append(("Autoplay Next Episode", self.skipper.auto_next,
                             self.set_auto_next))
        self._hide_controls()
        # Side by side when there is room (landscape), stacked otherwise.
        self.sheet.open(self._settings_groups(),
                        self.overlay.get_width() >= 600, switches)

    def close_settings(self):
        self.sheet.close()
        self._show_controls()

    def choose_audio(self, index):
        stream = self.stream
        if stream is None or index == stream.audio_index:
            return
        self.audio_index = index
        self.close_settings()
        if stream.method != playback.TRANSCODE:
            # The file has every track: switch inside GStreamer.
            stream.audio_index = index
            if self.media:
                self.media.select_audio(stream.audio_position)
            self._report("Progress")
        else:
            # A converted stream carries one audio track: ask again.
            self._reload()

    def choose_subtitle(self, index):
        stream = self.stream
        if stream is None:
            return
        current = stream.subtitle_index if stream.subtitle_index is not None else -1
        if index == current:
            return
        self.subtitle_index = index
        burned = playback.subtitle_method(stream.source, current) == "Encode"
        wanted = playback.subtitle_method(stream.source, index)
        log.debug("subtitle %s -> %s (%s, burned now %s)", current, index,
                  wanted, burned)
        # The sheet covers the bottom of the video, where the subtitle
        # shows: close it on a choice.
        self.close_settings()
        if burned or wanted == "Encode":
            # Burned into the picture by the server, or no longer.
            self._reload()
        else:
            stream.subtitle_index = index
            self.subtitle_view.load(self.stream)
            self._report("Progress")

    def choose_quality(self, bitrate):
        """For this video and the episodes played on from it; the
        preferences stay as they are."""
        if self.stream is None or bitrate == self._asked_bitrate:
            return
        self.quality = bitrate
        self.close_settings()
        self._reload()

    def _button(self, icon, label, callback):
        button = Gtk.Button(icon_name=icon, tooltip_text=label)
        button.add_css_class("flat")
        button.update_property([Gtk.AccessibleProperty.LABEL], [label])
        button.connect("clicked", lambda *_: callback())
        return button

    def _skip_button(self, icon, direction, seconds, step):
        """With the seconds under the arrow: the two differ, and a tooltip
        never shows on touch."""
        button = self._button(icon, f"{direction} {seconds} Seconds",
                              lambda: self.skip(step))
        number = Gtk.Label(label=str(seconds))
        number.add_css_class("caption-heading")
        number.add_css_class("numeric")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                          valign=Gtk.Align.CENTER)
        content.append(Gtk.Image(icon_name=icon))
        content.append(number)
        button.set_child(content)
        return button

    # --- start -------------------------------------------------------

    @property
    def local_only(self):
        """The video is from a video folder: the server does not know
        it (docs/local-videos.md)."""
        return self.offline.watching.local_only(self.item["Id"])

    def bitrate(self):
        if self.quality is not None:
            return self.quality
        account = self.conn.account
        return (account.quality_home if self.conn.state == route.LOCAL
                else account.quality_away)

    def prepare(self, replace=None):
        """Ask the server for a stream. `replace`: what _end_stream()
        returned for the stream being left, stopped on the server first."""
        self._replaced = replace
        local = None if self.force_transcode else (
            video_stream_for(self.offline.videos, self.item)
            or stream_for(self.offline.downloads, self.item))
        if local is not None and replace is None:
            # Default priority: an idle source waits behind every redraw
            # and never runs while slow frames keep redrawing (#21).
            GLib.idle_add(self._on_local_stream, local,
                          priority=GLib.PRIORITY_DEFAULT)
            return
        # The track indexes count only with their media source.
        source = replace[0].media_source_id if replace else None
        self._asked_bitrate = self.bitrate()
        self.sessions.open(self._on_stream, self.item, self._asked_bitrate,
                           audio=self.audio_index, subtitle=self.subtitle_index,
                           force=self.force_transcode, replace=replace,
                           source=source)

    def _on_local_stream(self, stream):
        if not self.stopped:
            self._on_stream(stream, None)
        return GLib.SOURCE_REMOVE

    def _on_stream(self, stream, error):
        if error is not None:
            if is_connection_error(error):
                # Not stopped either, and its media source is needed again.
                self._left = self._replaced
                self._show_connection_lost("The server can\u2019t be reached")
            else:
                self._fail(str(error), getattr(error, "details", ""))
            return
        self.stream = stream
        self._left = None
        self.is_local = getattr(stream, "local", False)
        self.audio_index = stream.audio_index
        self.subtitle_index = stream.subtitle_index
        log.info("%s %s", stream.method, "downloaded file" if self.is_local
                 else stream.path)
        for track in stream.source.get("MediaStreams") or []:
            if track.get("Type") == "Subtitle":
                # Never the DeliveryUrl itself: it carries the token.
                log.debug("subtitle track %s: %s, external file %s, text %s, "
                          "delivery %s, url %s, url elsewhere %s",
                          track.get("Index"), track.get("Codec"),
                          track.get("IsExternal"), track.get("IsTextSubtitleStream"),
                          track.get("DeliveryMethod"), bool(track.get("DeliveryUrl")),
                          track.get("IsExternalUrl"))
        log.debug("chosen: audio %s, subtitle %s", stream.audio_index,
                  stream.subtitle_index)
        if not self.is_video and not self._timers:
            self.overlay.add_overlay(audio_view.now_playing(self.window.images,
                                                            self.item))
        self._start_media()
        self.subtitle_view.load(self.stream)
        self._update_settings_button()
        if self.is_video and not self.is_local and self.may_convert is None:
            self.conn.call(self.conn.jellyfin.may_convert_videos,
                           self._on_may_convert)
        if not self._timers:
            self._timers.append(GLib.timeout_add_seconds(REPORT_EVERY,
                                                         self._report_progress))
            self._timers.append(GLib.timeout_add_seconds(1, self._tick))
            self._timers.append(GLib.timeout_add(STALL_CHECK, self._check_stall))
            if self.is_video:
                self._load_extras()
        if not self._inhibit:
            self._inhibit = self.window.get_application().inhibit(
                self.window, Gtk.ApplicationInhibitFlags.IDLE |
                Gtk.ApplicationInhibitFlags.SUSPEND, "Playing media")
        self._show_controls()

    def _on_may_convert(self, allowed, error):
        if error is not None:
            log.info("user policy: %s", error)
            return
        self.may_convert = allowed

    def _load_extras(self):
        """Segments, the next episode and the seek bar's pictures: from the
        server, or without it from the download (the next episode only if
        it is downloaded too, and no pictures)."""
        if self.is_local and (self.offline.offline or self.local_only):
            record = self.offline.index.get(self.item["Id"])
            self.skipper.set_local(record.segments if record else {},
                                   self.offline.catalog_for(
                                       self.item["Id"]).following(self.item),
                                   self._on_extras)
        else:
            self.skipper.load(self.conn.call, self.conn.jellyfin, self.item,
                              self._on_extras)
            self.preview.load(self.item, self.stream.media_source_id)

    def _start_media(self):
        stream = self.stream
        url = stream.uri if self.is_local else self.proxy.url(stream.path)
        # Not Gtk.MediaFile: GTK 4.20 reads http:// through GIO, which
        # the Flatpak can't (phosh_toolkit.media).
        # Media finds the serving proxy by itself (toolkit v0.13.1), so
        # stop() ends this player's streams first; a downloaded file has none.
        self.media = Media(url, video=self.item.get("MediaType") != "Audio",
                           audio_position=stream.audio_position)
        self._media_handlers = [
            self.media.connect(f"notify::{prop}", self._on_media)
            for prop in ("timestamp", "duration", "playing", "error", "prepared",
                         "ended")]
        if self.item.get("MediaType") != "Audio":
            self.picture.set_paintable(self.media.paintable)
        self.stack.set_visible_child_name("video")
        self.converting.set_visible(stream.method == playback.TRANSCODE)
        self.waiting.set_visible(True)
        self.media.set_playing(not self.paused)

    def _reload(self):
        """Ask the server again (another quality, other audio in a converted
        stream, burned subtitles on or off) and go on from the current position."""
        if self.started:
            self.start = self.position()
        replace = self._end_stream()
        self.stack.set_visible_child_name("loading")
        self.prepare(replace)

    def _fail(self, message, details=""):
        """The file can't be played; `details` (file and server answer,
        see playback.describe) are behind a Details button, selectable so
        they can be copied into an issue."""
        page = Adw.StatusPage(icon_name="dialog-error-symbolic",
                              title="Can\u2019t Play This", description=message)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        if not self.force_transcode and not (
                self.is_local and (self.offline.offline or self.local_only)):
            button = Gtk.Button(label="Convert on the Server",
                                halign=Gtk.Align.CENTER)
            button.add_css_class("pill")
            button.add_css_class("suggested-action")
            button.connect("clicked", lambda *_: self._retry_transcoded())
            box.append(button)
        if self.is_video:
            # The bar with Next Episode is hidden now.
            following = Gtk.Button(label="Next Episode",
                                   halign=Gtk.Align.CENTER)
            following.add_css_class("pill")
            following.connect("clicked", lambda *_: self.play_next())
            self.next_button.bind_property("visible", following, "visible",
                                           GObject.BindingFlags.SYNC_CREATE)
            box.append(following)
        if details:
            box.append(widgets.details_toggle(details))
            log.warning("playback details: %s", details)
        page.set_child(box)
        self._show_error(page)

    def _show_error(self, page):
        old = self.stack.get_child_by_name("error")
        if old:
            self.stack.remove(old)
        self.stack.add_named(page, "error")
        self.stack.set_visible_child_name("error")
        self.view.set_reveal_top_bars(True)
        self.view.set_reveal_bottom_bars(False)
        if self.center is not None:
            self.center.set_reveal_child(False)
        self.skipper.hide()

    def _show_connection_lost(self, description):
        self._show_error(connection_lost.page(description, self._try_again))
        # Nothing plays: the phone may sleep until the person is back.
        self._uninhibit()
        self.lost.start()

    def _try_again(self):
        self.paused = False
        self._go_on()

    def _go_on(self):
        """Ask for the stream again after the connection was lost, from
        the position where it stopped."""
        self.lost.stop()
        self.stack.set_visible_child_name("loading")
        self.view.set_reveal_bottom_bars(True)
        self.prepare(self._left)

    def _retry_transcoded(self):
        replace = self._end_stream()
        self.force_transcode = True
        self.paused = False
        self.stack.set_visible_child_name("loading")
        self.view.set_reveal_bottom_bars(True)
        self.prepare(replace)

    # --- media state ---------------------------------------------------

    def position(self):
        return self.media.get_timestamp() / 1_000_000 if self.media else 0

    def duration(self):
        if self.media and self.media.get_duration() > 0:
            return self.media.get_duration() / 1_000_000
        return self.stream.duration if self.stream else 0

    def _on_media(self, media, pspec):
        name = pspec.name
        if name == "error" and media.get_error():
            message = media.get_error()
            log.warning("playback: %s", message)
            # GStreamer's message is long and technical: it goes into the
            # copyable details line, the page says what to do.
            details = f"{self.stream.method} · {self.stream.details}" \
                if self.stream else ""
            details = f"{details} · GStreamer: {gst_reason(message)}"
            lost = not self.is_local and (
                self.conn.stream_lost or self.conn.state == OFFLINE)
            played = self.started
            if played:
                self.start = self.position()
            if lost:
                # The server learns of it when it can be reached again.
                self._left = self._end_stream()
                what = "video" if self.is_video else "music"
                self._show_connection_lost(
                    f"The {what} stopped because the server can\u2019t be reached"
                    if played else "The server can\u2019t be reached")
                return
            # Nothing plays any more: end the server's side now, not only
            # when the page is left.
            self._stop_stream()
            self._fail("This device can\u2019t play the file as it is. The "
                       "server can convert it to a format it plays.",
                       details)
            return
        if name == "prepared" and media.is_prepared():
            resumes = self.start > 1
            self.stall.start(GLib.get_monotonic_time(),
                             waiting=resumes and media.get_playing())
            if resumes:
                self._seek(self.start)
            self._show_waiting(self.stall.stalled)
            if not self.started:
                self._report("")
                self.started = True
        if name in ("timestamp", "duration", "prepared"):
            duration = self.duration()
            if duration:
                self.seek_bar.set_duration(duration)
                self.duration_label.set_label(text.clock(duration))
            self.seek_bar.show_position(self.position())
            self.position_label.set_label(text.clock(self.position()))
            self._update_ends()
            if self.is_video and self.started:
                self.skipper.update(self.position(), duration)
        if name in ("playing", "prepared"):
            playing = media.get_playing()
            self.play_button.set_icon_name("media-playback-pause-symbolic"
                                           if playing else
                                           "media-playback-start-symbolic")
            label = "Pause" if playing else "Play"
            self.play_button.set_tooltip_text(label)
            self.play_button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            if self.started:
                self._report("Progress")
            self._show_controls()
        if name == "ended" and media.get_ended() and not self.seek_bar.held:
            self._on_ended()

    def _on_ended(self):
        self.finished = True
        if self.skipper.wants_next():
            self.play_next()
        elif self.queue is not None and self.queue.has_next:
            self.play_track(1)
        else:
            self._say_next_missing()
            self.window.nav.pop()

    def _update_ends(self):
        duration = self.duration()
        ends = text.ends_after(datetime.now(), duration - self.position()) \
            if duration else ""
        self.ends_label.set_label(ends)
        self.ends_label.set_visible(bool(ends))

    def _tick(self):
        """Once a second: the end time moves on while paused, the up-next
        card counts down while playing."""
        if self.stopped:
            return GLib.SOURCE_REMOVE
        if self.started and self.media is not None:
            self._update_ends()
            if (self.media.get_playing() and not self.stall.stalled
                    and not self.seek_bar.held):
                self.skipper.tick()
        return GLib.SOURCE_CONTINUE

    def _check_stall(self):
        """The spinner while the stream stands still: a slow server, or a
        jump to a part that is still on its way."""
        if self.started and self.media is not None:
            stalled = self.stall.update(GLib.get_monotonic_time(),
                                        self.media.position_now(),
                                        self.media.get_playing())
            if self.stall.ran:
                self.lost.played()
            if stalled != self.waiting.get_visible():
                self._show_waiting(stalled)
        return GLib.SOURCE_CONTINUE

    def _show_waiting(self, waiting):
        """The spinner in place of the buttons in the middle, once the
        stream had started (before that: _start_media)."""
        self.converting.set_visible(False)
        self.waiting.set_visible(waiting)
        self._reveal_center()

    def _on_extras(self):
        """Segments and the next episode arrived."""
        if self.stopped:
            return
        has_next = self.skipper.next_episode is not None
        self.next_button.set_visible(has_next)
        self._update_settings_button()
        if self.started:
            self.skipper.update(self.position(), self.duration())

    # --- next episode ----------------------------------------------------

    def play_next(self):
        """Replace this player by one for the next episode, turned,
        fullscreen and in the quality chosen here as this one."""
        episode = self.skipper.next_episode
        if episode is None or self.stopped:
            return
        # Turning is for a portrait window only (the button shows only
        # then); a player made turned in a landscape one kept re-laying
        # itself out and starved the main loop (tests/test_ui.py).
        rotated = self.rotator.props.rotated and self.rotator.props.portrait
        rotation_fullscreen = self._rotation_fullscreen and rotated
        self._keep_window = True
        self._on_hidden()
        self.window.play_instead(self, episode, rotated=rotated,
                                 rotation_fullscreen=rotation_fullscreen,
                                 quality=self.quality)

    def play_track(self, step):
        """Replace this player by one for the album's track `step` on."""
        queue = self.queue.moved(step) if self.queue else None
        if queue is None or self.stopped:
            return
        self._on_hidden()
        self.window.play_instead(self, queue.current, start=0, queue=queue)

    def previous_track(self):
        """Back to the start of this track, or within its first seconds
        to the track before, as music players do."""
        if self.position() > RESTART_AFTER or not (self.queue and self.queue.has_previous):
            self.seek_to(0)
        else:
            self.play_track(-1)

    def _say_next_missing(self):
        """Offline, the next episode exists but is not on the phone."""
        record = self.offline.index.get(self.item["Id"])
        if (self.offline.offline and record is not None and record.next_id
                and record.next_id not in self.offline.index):
            self.window.toast("Next episode not downloaded")

    def set_auto_next(self, on):
        """The switch in the settings sheet: the same setting as in the
        preferences, kept for the next videos."""
        account = self.conn.account
        if on != account.auto_next:
            account.auto_next = on
            self.conn.save()
        self.skipper.auto_next = on
        if self.started:
            self.skipper.update(self.position(), self.duration())

    def _pause_for_screen_off(self):
        if self.media is None:
            # Still asked for, or the connection is lost: don't start by
            # itself in a pocket.
            self.paused = True
        if self.media and self.media.get_playing():
            log.info("screen off: pausing")
            self.paused = True
            self.media.set_playing(False)

    # --- controls ------------------------------------------------------

    def toggle_play(self):
        if self.media:
            self.paused = self.media.get_playing()
            self.media.set_playing(not self.paused)

    def _seek(self, seconds):
        self.media.seek(int(seconds * 1_000_000))
        self.stall.jumped(GLib.get_monotonic_time())

    def seek_to(self, seconds):
        if self.media and self.media.is_seekable():
            target = min(max(0, seconds), self.duration() or 1e9)
            self._seek(target)
        self._show_controls()

    def skip(self, seconds, show=True):
        if self.media and self.media.is_seekable():
            target = min(max(0, self.position() + seconds), self.duration() or 1e9)
            self._seek(target)
        if show:
            self._show_controls()

    def _on_bar_held(self, held):
        """The seek bar was touched or let go."""
        if self.stopped:
            return
        self._show_controls()
        if held or not self.media:
            return
        # Let go without a jump (a touch the system took over): paused,
        # nothing else would bring the thumb back to the video.
        self.seek_bar.show_position(self.position())
        if self.media.get_ended():
            # It ended meanwhile, and no jump back made it play again.
            self._on_ended()

    def _seek_from_bar(self, seconds):
        if self.media and self.media.get_ended():
            if seconds >= self.duration() - 1:
                return      # still the end
            self.media.set_playing(True)
        self.seek_to(seconds)

    def toggle_fullscreen(self):
        if not self.is_video and not self.window.is_fullscreen():
            return   # nothing to see bigger
        if self.window.is_fullscreen():
            self.window.unfullscreen()
        else:
            self.window.fullscreen()

    def _on_fullscreened(self, *_):
        full = self.window.is_fullscreen()
        icon = "view-restore-symbolic" if full else "view-fullscreen-symbolic"
        label = "Leave Fullscreen" if full else "Fullscreen"
        self.fullscreen_button.set_icon_name(icon)
        self.fullscreen_button.set_tooltip_text(label)
        self.fullscreen_button.update_property([Gtk.AccessibleProperty.LABEL],
                                               [label])
        self._update_fullscreen_button()

    def _update_fullscreen_button(self, *_):
        """Not on a narrow player, where Rotate goes fullscreen; but always
        a way out of fullscreen."""
        self.fullscreen_button.set_visible(self.is_video and (
            not self.rotator.props.narrow or self.window.is_fullscreen()))

    def toggle_rotation(self):
        """Turn the player sideways in a portrait window, and back. Turning
        also goes fullscreen, like a phone app switching to landscape."""
        rotated = not self.rotator.props.rotated
        self.rotator.props.rotated = rotated
        if rotated and not self.window.is_fullscreen():
            self._rotation_fullscreen = True
            self.window.fullscreen()
        elif not rotated and self._rotation_fullscreen:
            self._rotation_fullscreen = False
            if self.window.is_fullscreen():
                self.window.unfullscreen()
        self._update_rotate_button()
        self._show_controls()

    def _on_portrait(self, *_):
        # The display itself turned to landscape (auto-rotate): undo ours.
        if not self.rotator.props.portrait and self.rotator.props.rotated:
            self.toggle_rotation()
        self._update_rotate_button()

    def _update_rotate_button(self):
        rotated = self.rotator.props.rotated
        label = "Rotate Back" if rotated else "Rotate to Landscape"
        self.rotate_button.set_icon_name("object-rotate-right-symbolic" if rotated
                                         else "object-rotate-left-symbolic")
        self.rotate_button.set_tooltip_text(label)
        self.rotate_button.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.rotate_button.set_visible(self.is_video and
                                       (rotated or self.rotator.props.portrait))

    def _on_tap(self, gesture, n, x, y):
        if self.sheet.is_open:
            # A tap beside the open track sheet closes it.
            if not self.sheet.holds(self.overlay.pick(x, y, Gtk.PickFlags.DEFAULT)):
                self.close_settings()
            return
        device = gesture.get_current_event_device()
        touch = (device is not None and
                 device.get_source() == Gdk.InputSource.TOUCHSCREEN)
        self.tap(n, tap_zone(x, self.overlay.get_width()), touch)

    def tap(self, n, zone, touch):
        """A tap or click on the video, `n` counting quick repeats."""
        if self._single_tap:
            GLib.source_remove(self._single_tap)
            self._single_tap = 0
        action = tap_action(n, zone, touch)
        if action == "wait":
            # Might become a double tap; act once the double-tap time passed.
            delay = Gtk.Settings.get_default().props.gtk_double_click_time
            self._single_tap = GLib.timeout_add(delay, self._on_single_tap, touch)
        elif action in ("back", "forward"):
            self._double_tap_seek(action)
        elif action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "controls":
            self._toggle_controls()

    def _on_single_tap(self, touch):
        self._single_tap = 0
        if touch:
            self._toggle_controls()
        else:
            self.toggle_play()
            self._show_controls()
        return GLib.SOURCE_REMOVE

    def _toggle_controls(self):
        if self.view.get_reveal_bottom_bars():
            self._hide_controls()
        else:
            self._show_controls()

    def _double_tap_seek(self, side):
        seconds = SKIP_BACK if side == "back" else SKIP_FORWARD
        if not (self.media and self.media.is_seekable()):
            return
        self.skip(-seconds if side == "back" else seconds, show=False)
        # The bubble takes the place of the controls, as in phone players.
        self._hide_controls()
        self.seek_bubbles.show(side, seconds)

    def _show_controls(self):
        if self.sheet.is_open:
            # The bars are drawn over the video, so they would cover the
            # open track sheet: they stay hidden until it closes, as in
            # phone players (docs/player-controls.md).
            return
        visible = self.stack.get_visible_child_name() != "error"
        self.view.set_reveal_top_bars(True)
        self.view.set_reveal_bottom_bars(visible)
        self._reveal_center()
        self._lift(visible)
        self.set_cursor(None)
        if self._hide_timeout:
            GLib.source_remove(self._hide_timeout)
        self._hide_timeout = GLib.timeout_add_seconds(HIDE_AFTER, self._autohide)

    def _reveal_center(self):
        """The round buttons show with the bar, but not while the stream
        starts or stands still: nothing to play or skip, and they would
        cover the waiting message. In the turned player they also make
        room for the seek bar's picture until the bar is let go."""
        if self.center is None:
            return
        reach = self.seek_bar.reach
        height = self.transport.measure(Gtk.Orientation.VERTICAL, -1)[1]
        below = (self.overlay.get_height() - height) / 2
        self.center.set_reveal_child(self.view.get_reveal_bottom_bars()
                                     and not self.waiting.get_visible()
                                     and (not reach or reach <= below))

    def _lift(self, controls):
        """Subtitles, skip button and up-next card stay above the controls
        while they show; the bar is higher with Next Episode in it."""
        margin = EDGE
        if controls:
            margin = 17 + self.bottom_bar.measure(Gtk.Orientation.VERTICAL, -1)[0]
        self.subtitle_view.set_bottom(margin)
        self.skipper.set_bottom(margin)

    def _autohide(self):
        if self.seek_bar.held:
            return GLib.SOURCE_CONTINUE
        self._hide_timeout = 0
        if (self.media and self.media.get_playing()
                and self.item.get("MediaType") == "Video"):
            self._hide_controls()
        return GLib.SOURCE_REMOVE

    def _hide_controls(self):
        if not self.is_video or self.seek_bar.held:
            return   # nothing under the bars to show, or the bar is in use
        self.view.set_reveal_top_bars(False)
        self.view.set_reveal_bottom_bars(False)
        if self.center is not None:
            self.center.set_reveal_child(False)
        self._lift(False)
        self.set_cursor(Gdk.Cursor.new_from_name("none"))

    def _on_key(self, controller, keyval, keycode, state):
        if keyval == Gdk.KEY_space:
            self.toggle_play()
        elif keyval == Gdk.KEY_Left:
            self.skip(-SKIP_BACK)
        elif keyval == Gdk.KEY_Right:
            self.skip(SKIP_FORWARD)
        elif keyval in (Gdk.KEY_f, Gdk.KEY_F11):
            self.toggle_fullscreen()
        elif keyval == Gdk.KEY_Escape and self.sheet.is_open:
            self.close_settings()
        elif keyval == Gdk.KEY_Escape and self.window.is_fullscreen():
            self.toggle_fullscreen()
        else:
            return False
        return True

    # --- reporting -----------------------------------------------------

    def _report(self, event):
        if not self.stream:
            return
        if self.is_local:
            # What was watched stays on the phone, and the server is told
            # when it can be reached (ephyra/offline/watching.py).
            self.offline.watching.progress(self.item["Id"], self.position(),
                                           self.duration())
            if not self.offline.watching.online or self.local_only:
                return
        payload = self.stream.report(self.position(),
                                     paused=not (self.media and self.media.get_playing()),
                                     event=event)
        self.conn.call(self.conn.jellyfin.report, _ignore, event, payload)

    def _report_progress(self):
        if self.started and not self.stopped:
            self._report("Progress")
        return GLib.SOURCE_CONTINUE

    def _stop_media(self):
        """Stop GStreamer; the server's side is _end_stream's job."""
        self.waiting.set_visible(False)
        if self.media:
            for handler in self._media_handlers:
                self.media.disconnect(handler)
            self._media_handlers = []
            self.media.stop()
            self.media = None
        self.picture.set_paintable(None)

    def _end_stream(self):
        """Leave the current stream: stop GStreamer and return what the
        server must stop, (stream, position, failed), or None. Also before
        `prepared`: a converted stream's ffmpeg runs on the server from
        the first segment request, and an HLS request given up while
        ffmpeg starts never lets the server's own kill timer start
        (docs/playback.md)."""
        stream, started = self.stream, self.started
        position = self.position() if started else self.start
        self._stop_media()
        self.stream = None
        self.started = False
        self.settings_button.set_visible(False)
        return (stream, position, not started) if stream else None

    def _stop_stream(self):
        replace = self._end_stream()
        if replace is None:
            return
        if getattr(replace[0], "local", False):
            self._stop_local(*replace)
        else:
            self.sessions.stop(*replace)

    def _stop_local(self, stream, position, failed):
        """A downloaded video stopped: tell the server, or keep it for
        later. A file that never played changes nothing."""
        if failed:
            return
        watching = self.offline.watching
        played, ticks = watching.stopped(stream.item_id, position,
                                         stream.duration, self.finished)
        if not watching.online or self.local_only:
            return

        def done(result, error):
            if error is not None:
                log.info("stop report: %s", error)
                watching.defer(stream.item_id, played, ticks)
        self.conn.call(self.conn.jellyfin.report, done, "Stopped",
                       stream.stop_report(position))

    def _uninhibit(self):
        if self._inhibit:
            self.window.get_application().uninhibit(self._inhibit)
            self._inhibit = 0

    def _on_hidden(self, *_):
        if self.stopped:
            return
        self.stopped = True
        for timer in self._timers:
            GLib.source_remove(timer)
        for source in (self._hide_timeout, self._single_tap):
            if source:
                GLib.source_remove(source)
        self._hide_timeout = self._single_tap = 0
        self.seek_bubbles.stop()
        self.subtitle_view.stop()
        if self.preview:
            self.preview.stop()
        self.screen_off.stop()
        self.lost.stop()
        self._uninhibit()
        self.window.disconnect(self._fullscreen_handler)
        if self.window.is_fullscreen() and not self._keep_window:
            self.window.unfullscreen()
        # Answers still on the way are stopped when they arrive.
        self.sessions.close()
        if self._left is not None:
            self.sessions.stop(*self._left)
        self._stop_stream()
        self.window.after_playback(self.item)


def gst_reason(message):
    """The readable part of a GStreamer error ("Could not determine type
    of stream."), without element paths and source locations."""
    text = message.split("\n")[0]
    if text.startswith("Error from element") and ": " in text:
        text = text.split(": ", 1)[1]
    for cut in (" ../", " /Gst"):
        index = text.find(cut)
        if index > 0:
            text = text[:index]
    return text.strip() or message[:120]


def _ignore(result, error):
    if error is not None:
        log.info("report: %s", error)

