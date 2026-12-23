---
type: Guideline
title: Jellyfin look
description: How Ephyra looks like Jellyfin's apps on top of libadwaita - light or dark as the user chooses, Jellyfin's blue accent, poster cards, backdrops - and which toolkit design rules still apply, with a review checklist.
tags: [ui, design, jellyfin, libadwaita, guideline]
resource: ../ephyra/style.css
generated: { by: claude-code/2.1.317, at: 2026-11-03T23:30:00Z }
sources:
  - id: jf-palette
    resource: https://github.com/jellyfin/jellyfin-web/blob/master/src/themes/_base/_palette.scss
    title: jellyfin-web, base theme palette (primary #00a4dc, background #101010, paper #202020)
  - id: jf-card
    resource: https://github.com/jellyfin/jellyfin-web/blob/master/src/components/cardbuilder/card.scss
    title: jellyfin-web, card styles (rounded posters, indicators)
  - id: jf-last
    resource: https://github.com/jellyfin/jellyfin/blob/v10.9.0/MediaBrowser.Providers/Manager/MetadataService.cs
    title: jellyfin, UpdateDateLastMediaAdded (the date behind ItemSortBy.DateLastContentAdded)
---

# Why

The owner wants Ephyra to look like Jellyfin's own apps, so the library
feels familiar next to the web client and the TV apps. It still has to
be a good Phosh app: adaptive at 360×720, touch first, libadwaita
widgets. Decision and trade-offs: [Jellyfin look](decisions/jellyfin-style.md).

# Rules

1. **Light or dark: the system's, or the user's choice.** Ephyra follows
   the system style; Preferences → General → Style offers Follow System,
   Light and Dark, kept in the account file (toolkit rule 8,
   [decision](../../phosh-toolkit/docs/decisions/app-accent-colours.md)).
   Jellyfin's default theme is dark[^jf-palette], so the dark style is
   the one that looks most like Jellyfin; both are checked in reviews.
2. **Jellyfin's blue as Ephyra's accent** (the toolkit gives every app
   its own accent). `--accent-bg-color: #00a4dc` and
   dark text on it (`--accent-fg-color: rgb(0 0 0 / 87%)`, Jellyfin's
   `primary-contrastText`)[^jf-palette]. libadwaita derives the accent
   text colour, so links, checks and focus rings follow. Set only in
   `ephyra/style.css`; for libadwaita 1.5 hosts the same values are
   given as `@define-color`. White on `#00a4dc` would have too little
   contrast, hence the dark text.
3. **Surfaces stay libadwaita's.** Jellyfin's near-black `#101010`
   background is not copied: libadwaita's dark greys keep header bars,
   lists and dialogs consistent with Phosh and other apps.
4. **Posters are the content.** Libraries and home sections are grids
   of cards: 2:3 posters (1:1 for albums, 16:9 for "Continue Watching"
   and "Next Up"), rounded (`.ephyra-poster`, 8 px), title in `heading`,
   year or `S1:E4 · Episode` in `caption` + `dimmed` below. Two columns
   at 360 px, more as the window grows. 16:9 cards have the poster's
   minimum width (two per row at 360 px) but a natural width of 210 px
   (`LANDSCAPE_NATURAL_WIDTH`), so with room they are wider than posters,
   as in Jellyfin's clients: at 1000×700 three per row of about 215 px
   above four posters of about 157 px (#91). No horizontal carousels:
   Jellyfin's scrolling rows become wrapping grids.
   **Home** (#115) has the most wanted first (toolkit P10): Continue
   Watching, Next Up, Downloaded, On This Device, then Latest … of each
   library; offline only the two in the middle. A section shows two
   lines of cards, whatever fits on a line (`ephyra/card_rows.py`):
   four on the phone, where Continue Watching has three lines (six).
   One with more items has **Show All**: Downloaded opens the Downloads
   page; Continue Watching, Next Up and On This Device a page with all
   their cards (`ephyra/shelf_page.py`); Latest …, which always has the
   button, the library by Date Added (shows by Last Episode Added,
   #132), newest first and unfiltered, for that visit only: opened from the sidebar the library has its own
   order again, unless the order or a filter was changed during the
   visit.
   **Search** (#116) has a heading per kind, only for those with hits:
   Movies, Shows, Episodes, Albums, Songs, then Collections, which are
   the least searched for. Each shows two lines as on Home, episodes as
   16:9 cards; Show All opens a page with every hit of that kind, the
   search term under its title (`ephyra/search_group_page.py`). One
   request finds everything when there are at most 60 hits; with more,
   each kind is asked for by itself, so that a common word in episode
   titles cannot push out a film (`ephyra/search_groups.py`). These six
   requests run at the same time, on the shared workers with their open
   connections (#137), and the results appear once, when all are
   answered: shown before, a film found later would push the cards down
   under the finger. When one
   of these requests fails, a toast says so and what was found before
   stays; a Show All page that cannot load more has a banner with Try
   Again. While nothing is typed the page lists the last five searches
   (#134, **Recent Searches**, `ephyra/recent_searches.py`), newest first;
   a tap searches again. A term is kept when a result or a Show All page
   is opened from it; the same one again, ignoring case, moves to the
   top. **Clear** empties the list at once, with Undo in a toast. The
   terms are in the account file only and gone after Sign Out. Without
   any the page says "Search Your Library". Library grids keep Home's 12 px side
   margin (15 px with the cards' own padding) and its window background:
   `gridview.ephyra-grid { background: none; }` replaces the grid view's
   own sheet, which looked like a darker panel in dark style (#90).
   The cards are as far apart as on Home, 12 px and 18 px plus the cards'
   padding (`border-spacing`, #120), so a year belongs to the poster above it.
   **Libraries** sort and filter from a menu button in the content
   header (`view-sort-descending-symbolic`, "Sort and Filter", only on a
   library, not on Home): Sort By Name, Date Added, Release Date or
   Rating, in a library of shows also Last Episode Added (#132: Date
   Added is the day the show itself was added; Jellyfin's
   `DateLastContentAdded`[^jf-last]); Ascending or Descending; Show Only Unplayed and Favorites; and
   a **Genre** submenu (#118) with the library's own genres, one at a time,
   left out while they are not known or there are none. The header's
   subtitle names the active genre (`ephyra/genres.py`). A
   new sort key starts in its natural order (names A to Z, the newest
   and best rated first). The choice is kept per library in the account
   file (`library_options`, `ephyra/library.py`); a filter that leaves
   nothing says "No Matching Items" instead of "Empty Library", with a
   `pill` button **Show All Items** that turns the filters off
   (`library.show-all`). While a filter is on, the sort button has the
   `accent` class and its tooltip and label say "Sort and Filter
   (Filtered)". The search field's placeholder is "Search Library"
   ("Search This Device" offline).
   **Favorites** (#118), in the sidebar below Downloads, has everything
   with a star from all libraries, by name: Movies, Shows, Episodes,
   Videos, Albums, Songs, a heading only for those with any, two lines
   each and Show All as on Home (`ephyra/favorites_view.py`). Videos
   only on this device follow the server's; without the server the page
   has the starred ones among what is on the phone. It loads again when
   it is opened and when a star changes. Without any it says how to add
   one.
5. **Indicators like Jellyfin's.** A played item gets a round accent
   badge with a check in the poster's top right corner; a series gets
   its unplayed episode count there; a started item shows its position
   as a bar along the poster's bottom edge[^jf-card]. A video only on
   this device (a video folder the server does not have) gets the same
   badge with `phone-symbolic` in the top left corner, tooltip "Only on
   this device" ([local videos](local-videos.md)).
6. **Detail pages.** Backdrop at the top (16:9, at most 360 px high),
   fading into the page (`.ephyra-backdrop-fade`), then the title in
   `title-1`, a facts line (`2021 · 1 h 52 min · 12 · ★ 7.1`), the
   `suggested-action` pill "Play" or "Resume 40:00", round buttons for
   play from start (`media-skip-backward-symbolic`), played
   (`object-select-symbolic`) and favourite (`non-starred-symbolic`,
   `starred-symbolic` when on), "Ends at 22:14", overview, genres.
   Genres (#118) are buttons, 44 px high, that wrap like words
   (`ephyra/wrap_layout.py`). One opens a page with everything of that
   genre by name, in all libraries of the kind: movies, shows (also from
   an episode) or albums (`ephyra/library_page.py`); the filters kept for
   the libraries stay as they are. Offline, and on videos only on this
   phone, they are plain text: the server's libraries cannot answer.
   Played and favourite, when on, are filled with the accent like the
   played badge (`.ephyra-toggle:checked`, with Adwaita's hover and
   press shading on top), so their state reads at a glance without a
   tooltip. Seasons, episodes and tracks are `boxed-list` rows with
   thumbnails. An album's page has its square cover (240 px, centred)
   instead of a backdrop, the artist first in the facts line and Play or
   Resume for the whole album ([albums](player-controls.md#albums)).
   Series, season and episode pages look like a movie's (#52): a
   series has the pill "Play S1:E4" or "Resume S1:E4 · 12:00" for its
   Next Up episode, played and favourite (the Next Up row stays); a
   season shows the series' backdrop, the show's name in `title-1`,
   "Season 1 · 6 episodes" as facts and a played button for the whole
   season, with "Season 1" in the header. Its pill (#114) plays the first
   unwatched episode of this season, or the first one when all are
   watched: "Play E4" or "Resume E4 · 12:00"; an episode shows its own still
   (else the series' backdrop) and the show's name as an accent link in
   line with the title, still 44 px high (`.ephyra-series-link`); a
   long name wraps. Marking a series or a season played loads every
   open page and Home again, as after watching, so the episodes and
   Next Up show the change, and smart downloads look again (rule 10).
   **A mark can be taken back** (#124, `ephyra/marks.py`). On a show or a
   season Jellyfin marks every episode inside and forgets where one
   stopped, and as unplayed also when and how often it was watched, for
   all of the user's Jellyfin apps. So the button is named after what it
   marks ("Mark Show as Played", "Mark Season as Played"), and a toast
   says "7 episodes now played" (those that were not before) with
   **Undo** for 8 s; a movie or an episode has the toast only when a
   resume position was lost, as a second tap brings back the rest. Undo
   writes back mark, position, play count and date of the episodes the
   mark changed ([how](downloads.md#taking-a-mark-back)). Only the last
   mark can be undone: the next one closes the toast, and while a mark is
   being written or taken back another one is refused ("Still saving the
   last mark"), on every page. Smart downloads are held from the tap until
   the toast is gone or everything is taken back, whatever else asks for
   a run (`SmartRunner.hold`), so that nothing is deleted because of a slip.
   When the server cannot be reached the toast says so and has Try Again.
   Going on with a series comes first (#114): the series page shows
   description, Next Up and Seasons, then Smart Downloads, a setting,
   last, with "Episodes to Keep" only while it is on. A started episode's
   row has the resume bar of rule 5 on its thumbnail, "27 min left"
   instead of the run time and "Resume" as its play button's tooltip and
   label. A description on any detail page shows four lines (its
   paragraphs run together), then
   **Show More** / **Show Less** (`ephyra/overview.py`, an accent link in
   line with the text, 44 px high); one that fits has no button, which
   depends on the window's width.
7. **Player.** Black letterbox (`.ephyra-video`, content colour), `osd`
   header and controls, light on dark in both styles, that hide after 3 s
   while a video plays and come back on a tap; on the loading and error
   pages the header has the window's colours (`PlayerPage._update_top_bar`:
   the `osd` class is on a box around the header bar, which inherits its
   colour inside a toolbar view and ignores the class itself); seek bar, back 10 s, play/pause, forward 30 s,
   fullscreen. Music: cover, track and artist between bars that stay,
   round buttons of at least 48 px with Previous / Next Track, no
   fullscreen.
8. **Everything else from the toolkit**: style classes before CSS,
   colours only through variables (data colours excepted), symbolic
   icons with tooltips and accessible labels, `AdwStatusPage`,
   `AdwToast` and `AdwBanner` for states, header capitalisation for
   titles and buttons. See the toolkit's
   [visual design](../../phosh-toolkit/docs/design.md) and
   [adaptive UI](../../phosh-toolkit/docs/adaptive-libadwaita.md).
   No text field takes the focus when a page opens (toolkit rule 11):
   when the focus is inside the preferences page left behind (on the
   phone the dialog opens with it on a General row), the view stack
   moves it into the next page, on Connection into Server Address with
   its text selected and the on-screen keyboard over the page.
   `PreferencesDialog` clears such a focus and the text selection on
   `notify::visible-page` (#51).
   Preferences save at once; what can't (Connection, a wrong upload
   address) is never dropped silently: `PreferencesDialog` sets
   `can-close` to false while something is unsaved and asks on
   `close-attempt`, since undo is not possible there (#117).
   One Try Again per error, and only that word for it (#120): while the
   content shows an error page with its own button, the "Can’t reach the server" banner hides (`MainPage.
   _update_banner`); the page's button also looks for the server again.
   Texts use typographic quotes and apostrophes (’, “ ”), toolkit rule 7;
   a name in a text is quoted (the Undo toast "Removed “Title”", #92).
   Icon-only buttons set an accessible label besides the tooltip, which
   GTK 4 reads only as the description (the main menu, #92). Dimmed
   icons (the artwork placeholder) use the `dimmed` class, not a
   hand-set opacity, so high contrast can override it.
   Touch targets (#120): sidebar rows (`.ephyra-sidebar`) and round
   buttons (`ephyra-touch` next to `circular`) are 44 px, which Adwaita
   makes 36 and 34 px. So that "Resume 1:02:00" and three of them fit at
   360 px, the row with Play (`.ephyra-play-row`) has 8 px between its
   buttons and a pill with 20 px padding. Thumbnails in rows come from
   `widgets.thumbnail`; the placeholder icon is 24 px in a 40 px poster.
   One word per thing (#120): "Movies" and "Shows", never films or
   series; "this device", not "this phone", since the app also runs on a
   desktop. "Unknown Series", the name of a show whose files do not tell
   it, stays: it is part of the ids and folders of what is kept.
   **Errors** (#127, `ephyra/errors.py`): when the server cannot be
   reached, pages, toasts and banners say "The server can’t be reached"
   instead of an address and the system's message. Error pages
   (`widgets.show_load_error`) have that message behind **Details**, as
   the player does. An answer of the server ("Server error 500") and a
   proxy that asks for its login keep their own text; the forms where
   one can correct the address (Welcome, Connection, uploads) show the
   full message. Search without the server and with nothing on this
   device shows such a page with Try Again, not "No Results"; offline
   without hits it says that only this device was searched.
9. **Not Jellyfin's brand.** No Jellyfin logo, wordmark or icon
   anywhere; the app icon is Ephyra's own (an eight-armed young
   jellyfish). The About dialog and the metainfo say Ephyra is not
   affiliated with the Jellyfin project.
10. **Pages stay right while the app is open** (#123, `ephyra/refresh.py`).
   Every page with the server's items is a `Fresh`: it can load again
   without its loading page, and what is there stays, also after an
   error. The cards that did not change stay the same objects (`widgets.
   update_store`, Home's sections), so the scroll position is kept; a
   page that replaces its content first takes the focus from it
   (`widgets.keep_place`), or GTK scrolls to its first card. The
   window's `Refresher` decides when:
   - a played mark, a star or watching something: every page one can go
     back to and Home at once, the sidebar's other pages when opened;
   - a page is opened or the window becomes active, and its last answer
     is older than five minutes (`STALE`; the clock goes on while the
     phone sleeps);
   - the server is back after being offline: the pages with an error or
     with only what is on the phone, all of them when something watched
     offline was sent, and only after that. Not on every change of route:
     a request that fails looks for the route again, and the page would
     load without end;
   - **Refresh**, first in the main menu, F5 or Ctrl+R: the page on
     screen, on the main page the sidebar's libraries too. A toast says
     "Refreshed" or what went wrong, as often nothing else changes. Offline
     it looks for the server first. On the phone the menu is in the
     sidebar; a film's or show's page loads each time it is opened.

# Review checklist

- [ ] 360×720 and 1000×700 screenshots, dark and light.
- [ ] No horizontal scrolling; cards two per row at 360 px.
- [ ] Accent only through `var(--accent-…)` or the badge/progress
      classes; no new hex colours in UI chrome.
- [ ] Played badge, unplayed count and progress bar still visible on
      the changed cards.
- [ ] Icon-only buttons have tooltips and accessible labels.
- [ ] Every icon name exists in the runtime's Adwaita theme
      (`tests/test_icons.py` checks the host's; a missing one shows
      GTK's "missing image" box).

[^jf-palette]: jellyfin-web, base theme palette
[^jf-card]: jellyfin-web, card styles
[^jf-last]: jellyfin, `ItemSortBy.DateLastContentAdded` in v10.9.0, v10.10.7,
    v10.11.0 and `17c3d43`: `GET /Items` orders by `DateLastMediaAdded`, which
    only `Series` has: the newest `DateCreated` of its episodes, set when the
    server refreshes the series. Up to 10.11.2 a scan sets it only when
    something else of the series changed too; from 10.11.3 on every scan does,
    so on an older server a new episode can move its show up late. Read from
    the source, not checked against a real server.
