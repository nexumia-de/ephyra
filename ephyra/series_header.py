"""The parts of a series', season's and episode's page that a movie's page
has differently (docs/design.md, rule 6): Play or Resume for the Next Up
episode or the season's first unwatched one, the season under its show's name, and the show's name as a link
above an episode's title."""
from gi.repository import Adw, Gtk, Pango

from ephyra import detail_marks, text


def season_episode(episodes):
    """The episode a season's page plays: the first unwatched one, the
    first one when all are watched, None without any. Jellyfin can list
    episodes it has no file for (LocationType Virtual); those are left
    out."""
    there = [e for e in episodes if e.get("LocationType") != "Virtual"]
    unwatched = [e for e in there if not (e.get("UserData") or {}).get("Played")]
    return next(iter(unwatched or there), None)


def play_label(episode, in_season=False):
    """"Play S1:E4" or "Resume S1:E4 · 12:00"; on the season's own page
    "Play E4"."""
    code = text.episode_code(episode) or episode.get("Name", "")
    if in_season and episode.get("IndexNumber") is not None:
        code = f"E{episode['IndexNumber']}"
    resume = text.resume_seconds(episode)
    if resume:
        return f"Resume {code} · {text.clock(resume)}"
    return f"Play {code}"


def play_button(window, episode, in_season=False):
    """The main button of a series' or season's page: `episode` from
    where it was left."""
    button = Gtk.Button(halign=Gtk.Align.START)
    button.add_css_class("pill")
    button.add_css_class("suggested-action")
    button.set_child(Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                       can_shrink=True,
                                       label=play_label(episode, in_season)))
    button.connect("clicked", lambda *_: window.play(
        episode, text.resume_seconds(episode)))
    return button


def buttons(window, item, children, next_up):
    """Play and the round marks of a series' or season's page. A season
    has no favourite."""
    season = item.get("Type") == "Season"
    row = Gtk.Box(spacing=8, css_classes=["ephyra-play-row"])
    episode = season_episode(children if season else next_up)
    if episode:
        row.append(play_button(window, episode, season))
    for button in detail_marks.buttons(window, item, favorite=not season):
        row.append(button)
    return row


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
