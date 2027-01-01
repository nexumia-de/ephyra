---
type: Playbook
title: Development environment
description: Hosts the cloud environment needs, host packages, and how to run, test, screenshot and build Ephyra.
tags: [development, environment, hosts, testing]
generated: { by: claude-code/2.1.358, at: 2027-01-01T20:00:00Z }
---

# Hosts

Unreachable from the cloud environment on 2026-11-03 (proxy `403`):

| Host | Needed for |
|---|---|
| `api.jellyfin.org`, `jellyfin.org`, `repo.jellyfin.org` | Jellyfin API reference and docs |
| `developer.gnome.org`, `gnome.pages.gitlab.gnome.org` | GNOME HIG and libadwaita docs |

`dl.flathub.org` was reachable on 2026-11-04: `flatpak --user install
flathub org.gnome.Platform//51 org.freedesktop.Platform.codecs-extra//26.08-extra`
works, but `flatpak run` does not (no usable session bus in the
container). Run the runtime's tools with bwrap instead, the extension
mounted where the runtime's metadata says:

```sh
R=~/.local/share/flatpak/runtime
bwrap --ro-bind $R/org.gnome.Platform/x86_64/51/active/files /usr --ro-bind $R/org.freedesktop.Platform.codecs-extra/x86_64/26.08-extra/active/files /usr/lib/x86_64-linux-gnu/codecs-extra --symlink usr/lib /lib --symlink usr/lib64 /lib64 --symlink usr/bin /bin --symlink usr/etc /etc --proc /proc --dev /dev --tmpfs /tmp --setenv HOME /tmp --setenv LD_LIBRARY_PATH /usr/lib/x86_64-linux-gnu/codecs-extra/lib --setenv GST_PLUGIN_SYSTEM_PATH /usr/lib/x86_64-linux-gnu/codecs-extra/lib/gstreamer-1.0:/usr/lib/x86_64-linux-gnu/gstreamer-1.0 gst-inspect-1.0 avdec_truehd
```

Workaround used: the Jellyfin sources are cloned with git
(`github.com/jellyfin/jellyfin`, `jellyfin-web`), which works.

# Host packages (Ubuntu 24.04)

`scripts/check.sh` installs what the app and its tests need (the list
`packages` in it); `libxtst6` there moves the real pointer of the seek
bar tests (`tests/pointer.py`), without it they are skipped.
`bash ../phosh-toolkit/setup.sh` adds the screenshot and build tools.
Only for more media formats and for `build-aux/make-demo-data.py`:

```sh
sudo apt-get install gstreamer1.0-libav python3-cairo
```

The cloud image's default `python3` (3.13) has no `gi`; use
`/usr/bin/python3.12`.

# Check

```sh
scripts/check.sh
```

The `test` job's command, to run before every push: installs missing
packages, fetches phosh-toolkit at the commit the manifest pins into
`.phosh-toolkit/` (ignored by Git), validates the metadata and runs all
tests in a session of their own (the pinned toolkit's
`scripts/test-session.sh`: session bus, virtual display and an empty
private `XDG_RUNTIME_DIR`), so it can also run inside a real desktop or
Phosh session. Arguments go to pytest
(`scripts/check.sh tests/test_ui.py -k header`). The whole run took five
minutes in a cloud session (2026-12-23); runs with different test files
can go side by side (four at once: 90 seconds). Never start the tests with `dbus-run-session` alone
inside a real session: the user's document portal may be unmounted
([why](../../phosh-toolkit/docs/check-command.md#the-session-of-the-tests)).

# Tests in the shipped runtime

`scripts/check.sh` tests on Ubuntu's GTK 4.14; users get the GNOME 51
runtime. To run the suite, or the named files, inside the built app
([how it works](../../phosh-toolkit/docs/runtime-tests.md)):

```sh
dbus-run-session flatpak-builder --user --install --disable-rofiles-fuse --force-clean build-dir de.nexumia.Ephyra.yml
../phosh-toolkit/scripts/test-in-runtime.sh de.nexumia.Ephyra tests/test_ui.py
```

It tests the checkout's code with the `phosh_toolkit` of the installed
build.

CI runs the whole suite this way on every pull request and push to
`main`, on x86_64 and aarch64 (`runtime-tests: require` in
`.github/workflows/flatpak.yml`): the jobs *Tests in the runtime*. A
failure there fails *Flatpak OK*, which the ruleset requires, so a test
has to pass on both GTK versions. One that needs something only the host
has is skipped there with the reason. The step stops after 20 minutes.

What differs there and matters to a test:

- The video has a sink that draws and keeps time. On Ubuntu the frames
  are dropped and the position runs ahead of the clock, so "the position
  has passed x" can be true there without a reason.
- A jump lands on the key frame before its target, in both, or on the
  target itself when that key frame is before the place a jump forward
  started from ([player](playback.md#player-playerpy-phosh_toolkitmedia)).
  In `tests/data/media/tracks.mkv` the key frames are at 0, 12.8 and
  25.6 s.
- Each frame of the video makes the widgets around it redraw, and until
  that is done a `Gtk.WidgetPaintable` of them is empty.

# Run, test, screenshot

```sh
export PYTHONPATH=$PWD/../phosh-toolkit/lib                     # shared package
EPHYRA_DEMO=$PWD/tests/data/demo /usr/bin/python3.12 -m ephyra   # demo library
/usr/bin/python3.12 -m ephyra                                    # real server
../phosh-toolkit/scripts/screenshot.sh -e EPHYRA_DEMO=$PWD/tests/data/demo -e PYTHONPATH=$PYTHONPATH -o shot.png -- /usr/bin/python3.12 -m ephyra
```

A plain pytest run takes the shared package from `PYTHONPATH`, without it
from the sibling checkout `../phosh-toolkit`, to try a toolkit change
before it is released; [`scripts/check.sh`](#check) uses the pinned
commit.

`EPHYRA_DEBUG=1` logs the route, API calls and their answers, proxy
requests and playback. A failing `test_setup_sign_in_browse_and_play`
shows the same lines with times under "Captured log call".
`EPHYRA_KEYRING=memory` keeps secrets in memory (tests, screenshots).
The UI tests share one application (a second one with the same id can't
register on the session bus). The tests make their own CA and
certificates with `openssl` and run the demo server behind mutual TLS.
Tests that play media own GLib's default context while they do, as
the app's main loop does: the `main_context` fixture for whole tests,
`owning_main_context()` around the player parts of the UI test. Without
it gtk4paintablesink sometimes aborts ("Value accessed from different
thread than where it was created"), about one run in three.

Host screenshots use libadwaita 1.5: the CSS variables in `style.css`
print parser warnings and `.dimmed` has no effect; the `@define-color`
fallback keeps the accent.

## A newer libadwaita

What looks different with the runtime's libadwaita (CSS variables,
`.osd`) and what its PyGObject does differently (a shown widget may have
no Python object, `tests/test_shared_buttons_ui.py`) can be tested here with conda-forge's packages (GTK 4.24 and
libadwaita 1.9 on 2026-12-23; host `conda.anaconda.org`; about 1 min).
Nothing of it is part of the app.

```sh
mkdir -p /tmp/mm && cd /tmp/mm
curl -sSL https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.0.5-0.tar.bz2 | tar xj bin/micromamba
MAMBA_ROOT_PREFIX=/tmp/mm/root ./bin/micromamba create -y -n gtk -c conda-forge python=3.12 pygobject libadwaita=1.9 "gtk4>=4.20" libsoup libsecret glib-networking gstreamer gst-plugins-base gst-plugins-good adwaita-icon-theme pytest
```

Then, in the checkout, with `PYTHONPATH` as above:

```sh
E=/tmp/mm/root/envs/gtk
PATH=$E/bin:$PATH GI_TYPELIB_PATH=$E/lib/girepository-1.0 XDG_DATA_DIRS=$E/share:/usr/share GSETTINGS_SCHEMA_DIR=$E/share/glib-2.0/schemas GIO_MODULE_DIR=$E/lib/gio/modules GSK_RENDERER=cairo xvfb-run -a python -m pytest tests/test_player_buttons_ui.py
```
