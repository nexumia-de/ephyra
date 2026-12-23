"""The parts of an album's page above its tracks that a movie's page has
differently: the square cover instead of a backdrop, and Play or Resume
for the whole album (docs/design.md, docs/player-controls.md#albums)."""
from gi.repository import Adw, Gtk

from ephyra import images, text, widgets
from ephyra.track_queue import TrackQueue, resume_point

COVER = 240   # at most, centred; 240 px leaves the margins at 360 px


def cover(window, album):
    art = widgets.Artwork(1, natural_width=COVER, max_height=COVER)
    art.set_halign(Gtk.Align.CENTER)
    art.show(window.images, images.primary(album), COVER,
             widgets.icon_for(album))
    return art


def play_buttons(window, tracks):
    """Play, or Resume with the track it goes on with, and Play from
    Start; each plays the album on from there."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    row = Gtk.Box(spacing=8, css_classes=["ephyra-play-row"])
    point = resume_point(tracks)
    play = Gtk.Button(halign=Gtk.Align.START)
    play.add_css_class("pill")
    play.add_css_class("suggested-action")
    play.set_child(Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                     label="Resume" if point else "Play"))
    play.connect("clicked", lambda *_: _play(window, tracks, point))
    row.append(play)
    box.append(row)
    if point is None:
        return box
    restart = Gtk.Button(icon_name="media-skip-backward-symbolic",
                         valign=Gtk.Align.CENTER, tooltip_text="Play from Start")
    restart.update_property([Gtk.AccessibleProperty.LABEL], ["Play from Start"])
    restart.add_css_class("circular")
    restart.add_css_class("ephyra-touch")
    restart.connect("clicked", lambda *_: _play(window, tracks, None))
    row.append(restart)
    index, seconds = point
    where = f"From {track_name(tracks[index])}"
    if seconds:
        where += f" at {text.clock(seconds)}"
    label = Gtk.Label(label=where, xalign=0, wrap=True)
    label.add_css_class("caption")
    label.add_css_class("dimmed")
    box.append(label)
    return box


def track_name(track):
    """"3. Slack Water" as in the track list."""
    name = track.get("Name", "")
    number = track.get("IndexNumber")
    return f"{number}. {name}" if number is not None else name


def _play(window, tracks, point):
    index, seconds = point or (0, 0)
    window.play(tracks[index], seconds, queue=TrackQueue(tracks, index))
