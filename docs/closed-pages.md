---
type: Concept
title: Closed pages are freed
description: How closed pages and dialogs leave the memory (the toolkit's closing.Closer), what a new page or widget has to observe, what still stays and what was measured.
tags: [memory, navigation, gtk, pygobject]
resource: ../ephyra/window.py
generated: { by: claude-code/2.1.332, at: 2026-12-23T17:40:00Z }
sources:
  - id: ephyra-160
    resource: https://github.com/nexumia-de/ephyra/issues/160
    title: Ephyra, free closed pages and dialogs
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
`closer.replace()`.[^ephyra-160]

# For a new page or widget

* A late answer (`connection.call`, `tasks.run`, a timer) asks
  `closing.closed(self)` before it touches the page: its widgets are gone.
  The toolkit marks an emptied page or dialog with the attribute
  `_closed`; a class of ours must not use that name, or it is never
  emptied.
* An answer that needs the form of a closed dialog: the property `waiting`
  is true until it came (`PreferencesDialog`, while Save and Reconnect
  asks the server).
* A widget whose own children call it (`Overview`, `LibraryView`, the
  Connection page) and an object whose widgets call it (`Skipper`,
  `SeekBar`, `UploadFolder`, `HomeNetworkSection`) holds itself. The
  handler gets a weak reference: `me = self.weak_ref()` for a widget,
  `weakref.ref(self)` for a plain object, then `me()._on_…()`. The
  toolkit's `widgets.weakly(self._on_…)` does the same since the pinned
  `v0.23.0`; in v0.22.0 it ignored every click with the runtime's
  PyGObject.[^toolkit-229] Python's `weakref.ref()` on a widget is wrong
  for the same reason: from PyGObject 3.56 on, a shown widget may have no
  Python object.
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

* A page that is **replaced** with the keyboard focus in it: the player at
  every next track or episode, the sign-in page. It is empty, only the
  page object and some small widgets are left. The cause is in the
  toolkit;[^toolkit-232] the tests take the focus out first.
* The **main page** after Sign Out, emptied, with Home and Downloads:
  their sections and rows call them. Once per sign-out.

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
