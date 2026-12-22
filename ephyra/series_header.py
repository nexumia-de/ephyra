"""The parts of a series', season's and episode's page that a movie's page
has differently (docs/design.md, rule 6): Play or Resume for the Next Up
episode, the season under its show's name, and the show's name as a link
above an episode's title."""
from gi.repository import Adw, Gtk, Pango

from ephyra import text


def play_label(episode):
    """"Play S1:E4" or "Resume S1:E4 · 12:00"."""
    code = text.episode_code(episode) or episode.get("Name", "")
    resume = text.resume_seconds(episode)
    if resume:
        return f"Resume {code} · {text.clock(resume)}"
    return f"Play {code}"


def next_up_button(window, episode):
    """The series page's main button: the Next Up episode from where it
    was left."""
    button = Gtk.Button(halign=Gtk.Align.START)
    button.add_css_class("pill")
    button.add_css_class("suggested-action")
    button.set_child(Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                       label=play_label(episode)))
    button.connect("clicked", lambda *_: window.play(
        episode, text.resume_seconds(episode)))
    return button


def title(item):
    """A season's page is titled with its show; the header keeps
    "Season 1"."""
    if item.get("Type") == "Season" and item.get("SeriesName"):
        return item["SeriesName"]
    return item.get("Name", "")


def series_link(window, episode):
    """The show's name above an episode's title, in line with it. A long
    name wraps instead of widening the page past 360 px."""
    name = Gtk.Label(label=episode["SeriesName"], xalign=0, wrap=True,
                     natural_wrap_mode=Gtk.NaturalWrapMode.NONE,
                     wrap_mode=Pango.WrapMode.WORD_CHAR)
    button = Gtk.Button(child=name, halign=Gtk.Align.START)
    button.add_css_class("ephyra-series-link")
    button.connect("clicked", lambda *_: window.show_item(
        {"Id": episode["SeriesId"], "Type": "Series",
         "Name": episode["SeriesName"]}))
    return button
