"""The player's look for music: the cover with the track and artist under
it, and a bottom bar with the end time on its own line and large
transport buttons (docs/player-controls.md#albums)."""
from gi.repository import Adw, Gtk, Pango

from ephyra import images, widgets

COVER = 240
# The space between the bars of a landscape phone (720×360) or a short
# window: the cover goes left of the names and shrinks; below TINY it
# is left out, so nothing runs under the bars.
SHORT, SMALL_COVER, TINY = 340, 112, 150


def now_playing(images_, track):
    """Cover, track name and artist, centred in the space between the
    player's bars (the whole overlay, so breakpoints see its height)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                  halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                  margin_start=24, margin_end=24)
    art = widgets.Artwork(1, natural_width=COVER, max_height=COVER)
    art.set_halign(Gtk.Align.CENTER)
    art.set_valign(Gtk.Align.CENTER)
    art.set_margin_bottom(12)
    art.show(images_, images.primary(track), 360, widgets.icon_for(track))
    box.append(art)
    names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                    valign=Gtk.Align.CENTER)
    for text, css in ((track.get("Name", ""), "title-2"),
                      (artist(track), "dimmed")):
        if not text:
            continue
        label = Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.CENTER,
                          wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=28)
        label.add_css_class(css)
        names.append(label)
    box.append(names)
    # Taps go to the player's overlay below (play/pause, seek).
    bin_ = Adw.BreakpointBin(child=box, width_request=1, height_request=1,
                             can_target=False)
    short = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(
        f"max-height: {SHORT}px"))
    # Weakly: with libadwaita 1.9 a handler that refers to them keeps them
    # after the player closed (docs/closed-pages.md).
    known = box.weak_ref()
    short.connect("apply", lambda *_: _layout(known(), True))
    short.connect("unapply", lambda *_: _layout(known(), False))
    bin_.add_breakpoint(short)
    tiny = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(
        f"max-height: {TINY}px"))
    tiny.add_setter(art, "visible", False)
    bin_.add_breakpoint(tiny)
    return bin_


def _layout(box, short):
    """Cover above the names, or a small one beside them."""
    if box is None:
        return      # the player was closed
    art, names = box.get_first_child(), box.get_last_child()
    box.set_orientation(Gtk.Orientation.HORIZONTAL if short
                        else Gtk.Orientation.VERTICAL)
    box.set_spacing(18 if short else 6)
    art.set_margin_bottom(0 if short else 12)
    size = SMALL_COVER if short else COVER
    art.frame.natural_width = art.frame.max_height = size
    art.frame.queue_resize()
    for label in names:
        label.set_xalign(0 if short else 0.5)
        label.set_justify(Gtk.Justification.LEFT if short
                          else Gtk.Justification.CENTER)


def artist(track):
    return ", ".join(track.get("Artists") or []) or track.get("AlbumArtist", "")


def window_title(track, queue):
    """(title, subtitle) of the header: the album and the track's place
    in it."""
    subtitle = ""
    if queue is not None and len(queue.tracks) > 1:
        subtitle = f"Track {queue.index + 1} of {len(queue.tracks)}"
    return track.get("Album") or track.get("Name", ""), subtitle


def bar(scale, position, duration, ends, transport):
    """Seek bar; elapsed time and duration under its ends; "Ends at …"
    on its own line; the transport buttons."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0,
                  margin_start=12, margin_end=12, margin_bottom=12)
    box.append(scale)
    times = Gtk.CenterBox(margin_start=12, margin_end=12)
    times.set_start_widget(position)
    times.set_end_widget(duration)
    box.append(times)
    ends.set_halign(Gtk.Align.CENTER)
    ends.add_css_class("caption")
    box.append(ends)
    transport.set_halign(Gtk.Align.CENTER)
    transport.set_margin_top(6)
    box.append(transport)
    return box


def track_buttons(buttons, play_button, make_button, queue, previous, next_):
    """Previous Track and Next Track around back, play/pause and forward
    in `buttons`, all round and at least 48 px (style.css); hidden for a
    single track. Returns (previous, next) button."""
    buttons.add_css_class("ephyra-audio-transport")
    play_button.remove_css_class("flat")
    play_button.add_css_class("suggested-action")
    before = make_button("media-skip-backward-symbolic", "Previous Track", previous)
    after = make_button("media-skip-forward-symbolic", "Next Track", next_)
    buttons.prepend(before)
    buttons.append(after)
    several = queue is not None and len(queue.tracks) > 1
    before.set_visible(several)
    after.set_visible(several)
    after.set_sensitive(several and queue.has_next)
    child = buttons.get_first_child()
    while child is not None:
        child.add_css_class("circular")
        child.set_valign(Gtk.Align.CENTER)
        child = child.get_next_sibling()
    return before, after
