---
type: Concept
title: Closed pages are freed
description: How closed pages and dialogs leave the memory (the toolkit's closing.Closer), what a new page or widget has to observe, what still stays and what was measured.
tags: [memory, navigation, gtk, pygobject]
resource: ../ephyra/window.py
generated: { by: claude-code/2.1.332, at: 2026-12-23T20:40:00Z }
sources:
  - id: ephyra-160
    resource: https://github.com/nexumia-de/ephyra/issues/160
    title: Ephyra, free closed pages and dialogs
  - id: ephyra-170
    resource: https://github.com/nexumia-de/ephyra/issues/170
    title: Ephyra, free the main page after Sign Out
  - id: toolkit-229
    resource: https://github.com/nexumia-de/phosh-toolkit/issues/229
    title: phosh-toolkit, weakly() does nothing with PyGObject 3.56
  - id: toolkit-232
    resource: https://github.com/nexumia-de/phosh-toolkit/issues/232
    title: phosh-toolkit, a page replaced with the focus in it stays
---

Why a closed page stays without help, and how the toolkit frees it:
[closed pages](../../phosh-toolkit/docs/closed-pages.md). `Window` makes
one `closing.Closer("ephyra")`; it follows the navigation view and the
window's dialogs, and every `nav.replace()` goes through
`closer.replace()`.[^ephyra-160] That frees the main page after Sign Out
too, with Home, Downloads, Favorites and the libraries in it.[^ephyra-170]
A page replaced with the keyboard focus in its back button (the player at
every next track or episode, the sign-in page) is freed since the pinned
`v0.24.0`: the toolkit moves the focus to the new page first.[^toolkit-232]

# For a new page or widget

* A late answer (`connection.call`, `tasks.run`, a timer) asks
  `closing.closed(self)` before it touches the page: its widgets are gone.
  The toolkit marks an emptied page or dialog with the attribute
  `_closed`; a class of ours must not use that name, or it is never
  emptied.
* An answer that needs the form of a closed dialog: the property `waiting`
  is true until it came (`PreferencesDialog`, while Save and Reconnect
  asks the server or the keyring, or the keyring keeps the login of the
  upload folder).
* A widget whose own children call it (`Overview`, `LibraryView`, the
  sections of `HomeView`, the rows of `DownloadsPage`), an object whose
  widgets call it (`Skipper`, `SeekBar`, `HomeNetworkSection`) and an
  action group whose actions call it (`SortActions`) holds itself. The
  handler is connected with the toolkit's `widgets.weakly(self._on_…)`,
  which passes the signal's arguments on and does nothing once the object
  is gone; in `v0.22.0` it ignored every click with the runtime's
  PyGObject.[^toolkit-229] A handler that needs only the window or the
  queue takes that in a local variable instead of `self`. `weakly()` takes
  a method of ours, not `emit` (`UpNextCard`) or a widget that is only
  looked up (`UploadFolder.dialog`): those use `widget.weak_ref()`.
  Python's `weakref.ref()` on a widget is wrong: from PyGObject 3.56 on, a
  shown widget may have no Python object.
* A page inside the main page (`HomeView`, `LibraryView`) is not emptied
  itself: an answer after Sign Out still fills it. What it calls on the
  main page asks `closing.closed()`; `MainPage` drops its own answers once
  `window.main` is another page or none.
* A test that clicks a button of a dialog or row must not hold that dialog
  or row, or it passes although the app's button is dead:
  `tests/test_shared_buttons_ui.py`, and only with a
  [newer PyGObject](dev-environment.md#a-newer-libadwaita).
* The handler of an `Adw.Breakpoint` in a page refers to widgets only
  weakly: with libadwaita 1.9.3 those widgets stay after the
  `AdwBreakpointBin` around them is gone (tried in a bare window; with
  1.5.0 they are freed).
* Add the page to `tests/test_closed_pages_ui.py`.

# What still stays

* With GTK 4.14, not 4.24: a page of the main page whose Try Again has the
  focus while another page takes its place, now and then on a busy machine.
* With libadwaita 1.5, not 1.9: the emptied frame of a dialog that has the
  focus while it closes, now and then on a busy machine.

The toolkit moves the focus only for pages of the navigation view, so the
tests of these two take it out themselves (`window.set_focus(None)`).

# Measured

2026-12-23, demo library, memory of the process, one run each, GTK 4.14.5
and libadwaita 1.5.0 on Ubuntu 24.04:

| Opened and closed | Before | After |
|---|---|---|
| Series page, 5th to 30th time | 293 → 309 MB | 287 → 294 MB |
| Player with a film, 5th to 20th time | 275 → 293 MB | 273 → 280 MB |

The tests in `tests/test_closed_pages_ui.py` also pass with GTK 4.24.2,
libadwaita 1.9.3 and PyGObject 3.58.2
([a newer libadwaita](dev-environment.md#a-newer-libadwaita)). Not
measured on a phone.
