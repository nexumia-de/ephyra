project('ephyra',
  version: '0.8.0',
  meson_version: '>= 1.0',
  license: 'AGPL-3.0-or-later',
)

base_id = 'de.nexumia.Ephyra'
# Nightly app next to the stable one (docs/release-channels.md).
nightly = get_option('profile') == 'development'
app_id = nightly ? base_id + '.Devel' : base_id

python = import('python').find_installation('python3')
pythondir = python.get_install_dir()

python.install_sources(
  'ephyra/__init__.py',
  'ephyra/__main__.py',
  'ephyra/album_header.py',
  'ephyra/api.py',
  'ephyra/audio_view.py',
  'ephyra/browse.py',
  'ephyra/card_rows.py',
  'ephyra/connection.py',
  'ephyra/connection_lost.py',
  'ephyra/demo.py',
  'ephyra/detail.py',
  'ephyra/detail_downloads.py',
  'ephyra/detail_marks.py',
  'ephyra/detail_uploads.py',
  'ephyra/download_actions.py',
  'ephyra/downloads_page.py',
  'ephyra/errors.py',
  'ephyra/favorites.py',
  'ephyra/favorites_view.py',
  'ephyra/genres.py',
  'ephyra/home.py',
  'ephyra/images.py',
  'ephyra/keyring.py',
  'ephyra/library.py',
  'ephyra/library_page.py',
  'ephyra/main.py',
  'ephyra/main_menu.py',
  'ephyra/marks.py',
  'ephyra/overview.py',
  'ephyra/playback.py',
  'ephyra/player.py',
  'ephyra/preferences.py',
  'ephyra/preferences_connection.py',
  'ephyra/preferences_downloads.py',
  'ephyra/preferences_folder.py',
  'ephyra/preferences_library.py',
  'ephyra/preferences_uploads.py',
  'ephyra/recent_searches.py',
  'ephyra/recent_searches_view.py',
  'ephyra/refresh.py',
  'ephyra/rotator.py',
  'ephyra/screen_off.py',
  'ephyra/search_group_page.py',
  'ephyra/search_groups.py',
  'ephyra/search_page.py',
  'ephyra/seek_bar.py',
  'ephyra/seek_preview.py',
  'ephyra/segments.py',
  'ephyra/series_header.py',
  'ephyra/sessions.py',
  'ephyra/settings.py',
  'ephyra/settings_sheet.py',
  'ephyra/setup.py',
  'ephyra/setup_home.py',
  'ephyra/shelf_page.py',
  'ephyra/skipper.py',
  'ephyra/start_page.py',
  'ephyra/stored_login.py',
  'ephyra/stored_token.py',
  'ephyra/stream_health.py',
  'ephyra/subtitle_view.py',
  'ephyra/subtitles.py',
  'ephyra/taps.py',
  'ephyra/text.py',
  'ephyra/track_names.py',
  'ephyra/track_queue.py',
  'ephyra/trickplay.py',
  'ephyra/upnext.py',
  'ephyra/upload_actions.py',
  'ephyra/upload_library.py',
  'ephyra/uploads_group.py',
  'ephyra/video_folder_group.py',
  'ephyra/widgets.py',
  'ephyra/window.py',
  'ephyra/wrap_layout.py',
  subdir: 'ephyra',
)
python.install_sources(
  'ephyra/offline/__init__.py',
  'ephyra/offline/catalog.py',
  'ephyra/offline/demo_seed.py',
  'ephyra/offline/download_folder.py',
  'ephyra/offline/engines.py',
  'ephyra/offline/index.py',
  'ephyra/offline/local.py',
  'ephyra/offline/manager.py',
  'ephyra/offline/naming.py',
  'ephyra/offline/outbox.py',
  'ephyra/offline/plan.py',
  'ephyra/offline/quality.py',
  'ephyra/offline/relocate.py',
  'ephyra/offline/search.py',
  'ephyra/offline/service.py',
  'ephyra/offline/smart.py',
  'ephyra/offline/smart_run.py',
  'ephyra/offline/summary.py',
  'ephyra/offline/watching.py',
  subdir: 'ephyra/offline',
)
python.install_sources(
  'ephyra/videos/__init__.py',
  'ephyra/videos/after_upload.py',
  'ephyra/videos/catalog.py',
  'ephyra/videos/folders.py',
  'ephyra/videos/handover.py',
  'ephyra/videos/items.py',
  'ephyra/videos/library.py',
  'ephyra/videos/matching.py',
  'ephyra/videos/names.py',
  'ephyra/videos/nfo.py',
  'ephyra/videos/scanner.py',
  'ephyra/videos/server.py',
  'ephyra/videos/stream.py',
  'ephyra/videos/upload_keyring.py',
  'ephyra/videos/upload_login.py',
  'ephyra/videos/upload_plan.py',
  'ephyra/videos/uploads.py',
  subdir: 'ephyra/videos',
)
# Loaded next to the Python files, also from the source tree.
install_data('ephyra/style.css', install_dir: pythondir / 'ephyra')

conf = configuration_data()
conf.set('PYTHON', python.full_path())
conf.set('PYTHONDIR', get_option('prefix') / pythondir)
configure_file(
  input: 'data/ephyra.in',
  output: 'ephyra',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

config = configuration_data()
config.set('APP_ID', app_id)
config.set('BUILD_LABEL', get_option('build_label'))
configure_file(
  input: 'ephyra/config.py.in',
  output: 'config.py',
  configuration: config,
  install: true,
  install_dir: pythondir / 'ephyra',
)

if nightly
  # The stable files in data/ stay the only source; the nightly app gets
  # its own id and the name "Home Cinema (Nightly)".
  sed = find_program('sed')
  variant = [sed, '-e', 's/' + base_id + '/' + app_id + '/g',
             '-e', 's/^Name=Home Cinema$/Name=Home Cinema (Nightly)/',
             '-e', 's|<name>Home Cinema</name>|<name>Home Cinema (Nightly)</name>|',
             '@INPUT@']
  desktop = configure_file(input: 'data' / base_id + '.desktop',
    output: app_id + '.desktop', command: variant, capture: true)
  metainfo = configure_file(input: 'data' / base_id + '.metainfo.xml',
    output: app_id + '.metainfo.xml', command: variant, capture: true)
else
  desktop = files('data' / base_id + '.desktop')
  metainfo = files('data' / base_id + '.metainfo.xml')
endif
install_data(desktop, install_dir: get_option('datadir') / 'applications')
install_data(metainfo, install_dir: get_option('datadir') / 'metainfo')
install_data('data/icons' / base_id + '.svg',
  install_dir: get_option('datadir') / 'icons/hicolor/scalable/apps',
  rename: app_id + '.svg')

desktop_file_validate = find_program('desktop-file-validate', required: false)
if desktop_file_validate.found()
  test('validate-desktop', desktop_file_validate, args: [desktop])
endif
appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test('validate-metainfo', appstreamcli,
    args: ['validate', '--no-net', metainfo])
endif
