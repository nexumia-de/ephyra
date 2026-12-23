"""The player's seek bar: a drag only moves the thumb and shows the time
it stands for in large digits above it, for a video with its picture; the
jump comes once, when the bar is let go (docs/player-controls.md#seek-bar)."""
import weakref

from gi.repository import Gdk, Graphene, Gtk

from ephyra import text

PRESS = (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN)
RELEASE = (Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END)
MOVE = (Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.TOUCH_UPDATE)
CANCEL = (Gdk.EventType.TOUCH_CANCEL, Gdk.EventType.GRAB_BROKEN)
SIDE = 12    # px between the time and the player's sides
ABOVE = 18   # px between the time and the bar: clear of the bar's own edge
GAP = 6      # px between the picture and the time


class SeekBar:
    """`scale` is the bar, `bubble` the time over the player's `overlay`.
    `seekable()` says whether the stream can jump, `seek(seconds)` jumps,
    `on_hold(held)` hears when the bar is touched and let go, then after
    the jump, and in between when `reach` changes. `preview`: the picture
    above the time (SeekPreview), None for music."""

    def __init__(self, overlay, seekable, seek, on_hold, preview=None):
        # Weakly: its buttons lead to the player, which holds this bar
        # (docs/closed-pages.md).
        self._overlay_ref = overlay.weak_ref()
        self._seekable = seekable
        self._seek = seek
        self._on_hold = on_hold
        self._preview = preview
        if preview:
            preview.on_gone = lambda: self._set_reach(0)
        # px from the bottom of the player to the top of the picture, 0
        # without one.
        self.reach = 0
        self._down = 0          # fingers and buttons on the bar
        self._target = None     # where a drag has got to, in seconds
        self._pressed = None    # where the bar was touched, until it is a drag
        self.scale = Gtk.Scale(adjustment=Gtk.Adjustment(upper=1,
                                                         step_increment=10),
                               draw_value=False, hexpand=True)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], ["Position"])
        self.scale.connect("change-value", self._on_change)
        self.scale.connect("unmap", lambda *_: self._release(jump=False))
        me = weakref.ref(self)
        # Not a gesture: the scale's own ones claim the press, which ends
        # every other gesture on it.
        events = Gtk.EventControllerLegacy(
            propagation_phase=Gtk.PropagationPhase.CAPTURE)
        events.connect("event", lambda *args: me()._on_event(*args))
        self.scale.add_controller(events)
        self.bubble = Gtk.Label(halign=Gtk.Align.START, valign=Gtk.Align.END,
                                can_target=False, visible=False)
        for css in ("osd", "title-1", "numeric", "ephyra-seek-time"):
            self.bubble.add_css_class(css)

    @property
    def _overlay(self):
        return self._overlay_ref()

    @property
    def held(self):
        """A finger or button is on the bar: the thumb is the person's."""
        return self._down > 0

    def show_position(self, seconds):
        """Move the thumb to where the video is, unless it is held."""
        if not self.held:
            self.scale.set_value(seconds)

    def set_duration(self, seconds):
        self.scale.get_adjustment().set_upper(seconds)

    def _on_event(self, controller, _event):
        # PyGObject hands the signal's event over as None.
        event = controller.get_current_event()
        kind = event.get_event_type()
        if kind in PRESS:
            self._down += 1
            if self._down == 1:
                self._pressed = event.get_position()[1:]
                self._on_hold(True)
                if self._seekable():
                    self._show_time(self.scale.get_value())
        elif kind in MOVE:
            if self._pressed and self.scale.drag_check_threshold(
                    *map(int, self._pressed + event.get_position()[1:])):
                self._pressed = None
        elif kind in RELEASE and self._down > 1:
            self._down -= 1
        elif kind in RELEASE:
            self._release(jump=True)
        elif kind in CANCEL:
            self._release(jump=False)
        return Gdk.EVENT_PROPAGATE

    def _release(self, jump):
        if not self.held:
            return
        target, self._target = self._target, None
        self._down = 0
        self._pressed = None
        self.bubble.set_visible(False)
        self.reach = 0
        if self._preview:
            self._preview.hide()
        if jump and target is not None:
            self._seek(target)
        self._on_hold(False)

    def _on_change(self, _scale, _scroll, value):
        """Dragged, tapped, or moved by a key or the mouse wheel."""
        if not self._seekable():
            return Gdk.EVENT_STOP       # the thumb stays with the video
        value = min(max(0, value), self.scale.get_adjustment().get_upper())
        if self.held:
            self._target = value
            self._show_time(value)
        else:
            self._seek(value)
        return Gdk.EVENT_PROPAGATE

    def _show_time(self, seconds):
        """The time above the thumb and the picture above the time, both
        kept inside the player's sides. No picture for a tap: its tile
        would be loaded for nothing."""
        self.bubble.set_label(text.clock(seconds))
        if self.bubble.get_parent() is None:
            # Now, to be above everything else, the music's cover included.
            if self._preview:
                self._overlay.add_overlay(self._preview.picture)
            self._overlay.add_overlay(self.bubble)
        self.bubble.set_visible(True)
        duration = self.scale.get_adjustment().get_upper()
        if self._preview and not self._pressed:
            self._preview.show(seconds, duration)
        # The scale's own coordinates start inside its padding, its bounds
        # outside.
        found, origin = self.scale.compute_point(self._overlay, Graphene.Point())
        outside = self.scale.compute_bounds(self._overlay)[1]
        if not found:
            return
        # Not get_slider_range(): that is the thumb before this move.
        trough = self.scale.get_range_rect()
        start, end = self.scale.get_slider_range()
        thumb = end - start
        share = seconds / (duration or 1)
        centre = origin.x + trough.x + thumb / 2 + share * (trough.width - thumb)
        above = int(max(0, self._overlay.get_height() - outside.get_y())) + ABOVE
        # The margins are part of what measure() answers.
        self.bubble.set_margin_start(0)
        self.bubble.set_margin_bottom(0)
        width, height = (self.bubble.measure(orientation, -1)[1] for orientation
                         in (Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL))
        self._place(self.bubble, width, centre, above)
        reach = 0
        if self._preview and self._preview.picture.get_visible():
            width, tall = self._preview.size
            self._place(self._preview.picture, width, centre, above + height + GAP)
            reach = above + height + GAP + tall
        self._set_reach(reach)

    def _set_reach(self, reach):
        if reach != self.reach:
            self.reach = reach
            self._on_hold(True)

    def _place(self, widget, width, centre, bottom):
        room = self._overlay.get_width() - width - SIDE
        widget.set_margin_start(int(max(SIDE, min(centre - width / 2, room))))
        widget.set_margin_bottom(bottom)
