---
type: Concept
title: Connection, home network and client certificates
description: How Ephyra picks the local address on a home Wi-Fi and the remote address elsewhere, checks it is the same server, presents a client certificate for mutual TLS, keeps the token in the keyring, and which errors it shows.
tags: [connection, network, mtls, tls, wifi, networkmanager, keyring, security]
resource: ../ephyra/connection.py
generated: { by: claude-code/2.1.317, at: 2027-01-01T16:30:00Z }
sources:
  - id: jf-auth
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Server.Implementations/Security/AuthorizationContext.cs
    title: Jellyfin server, AuthorizationContext (MediaBrowser header, Token)
  - id: jf-system
    resource: https://github.com/jellyfin/jellyfin/blob/master/Jellyfin.Api/Controllers/SystemController.cs
    title: Jellyfin server, SystemController (/System/Info/Public)
  - id: soup-cert
    resource: https://gnome.pages.gitlab.gnome.org/libsoup/libsoup-3.0/method.Message.set_tls_client_certificate.html
    title: libsoup 3, soup_message_set_tls_client_certificate
  - id: nm-dbus
    resource: https://networkmanager.dev/docs/api/latest/spec.html
    title: NetworkManager D-Bus API (ActiveConnections, AccessPoint.Ssid)
---

The route, the client certificate handling, the connection form, the
keyring and the media proxy are phosh-toolkit's `phosh_toolkit` package,
shared with Nauta; their general behaviour is described in
[shared connection and playback](../../phosh-toolkit/docs/shared-connection.md).
This file keeps what is Ephyra's: the Jellyfin probe and sign-in, the
account file and the secrets' names.

# The owner's setup

One Jellyfin server, reachable

- **at home** directly on the LAN, e.g. `http://192.168.1.10:8096`;
- **elsewhere** through a public URL behind a reverse proxy that
  requires a **client certificate** (mutual TLS).

# Route (`phosh_toolkit.route`, `phosh_toolkit.router`, `connection.py`)

The account stores a remote address, an optional local address and a
list of home Wi-Fi names (SSIDs). `route.candidates()` orders them:

| Situation | Tried in order |
|---|---|
| Connected to a listed home Wi-Fi | local, then remote |
| Other Wi-Fi or mobile data | remote only |
| No home list, or NetworkManager not reachable | local, then remote |
| Only one address set | that one |

Each candidate is asked for `/System/Info/Public` (no token
needed)[^jf-system]: 3 s timeout for the local address, 15 s for the
remote one. The first one that answers **with the server id stored at
sign-in** is used; another Jellyfin at the same LAN address never gets
the token. The window shows the result in the sidebar subtitle
("Home Media · Home network" / "Remote" / "Offline"), and an
`AdwBanner` with "Try Again" when nothing answers.

The route is chosen again when `Gio.NetworkMonitor` reports a change
(debounced 1.5 s), and once after any request that fails with a
network error (`Connection.call` retries through the new route).

**Switching while the app runs** (owner's report, 2026-11-04: Wi-Fi gone,
the app stayed on the local address): since nexumia-de/phosh-toolkit#34
NetworkManager's own signals also trigger a new route, a change during a
running search searches again, and the window calls
`proxy.follow(connection)`, so a playing video moves to the new address
(GStreamer reconnects with a `Range`)
([toolkit](../../phosh-toolkit/docs/shared-connection.md#route-route-router)).

**SSID**: read from NetworkManager on the system bus
(`ActiveConnections` → `Type == 802-11-wireless` → `SpecificObject` →
`AccessPoint.Ssid`, falling back to the connection's `Id`)[^nm-dbus].
The Flatpak needs `--system-talk-name=org.freedesktop.NetworkManager`
for it. Without access (other distributions, desktop without NM) the
app tries the local address first everywhere, which the server id
check keeps safe.

Addresses are typed freely and normalized (`route.normalize`): without
a scheme they get `https://`, for the local address too (the owner's
rule, 2026-11-04); a typed `http://` or `https://` is kept, the trailing
slash goes. The field then shows the address as used. A local Jellyfin
on plain HTTP is entered as `http://192.168.1.10:8096`.

# Mutual TLS (`phosh_toolkit.tls`, `phosh_toolkit.http`, `phosh_toolkit.certificate`)

- The user picks a **PKCS #12** file (`.p12`/`.pfx`, with password) or a
  **PEM** file with certificate and unencrypted key. Ephyra keeps a
  private copy in `$XDG_DATA_HOME/ephyra/client-certificate` (mode 600)
  and the PKCS #12 password in the keyring.
- Loaded with `Gio.TlsCertificate.new_from_pkcs12` / `new_from_pem`;
  a wrong password is `G_TLS_ERROR_BAD_CERTIFICATE_PASSWORD`, shown on
  the password row.
- Every request sets it with `soup_message_set_tls_client_certificate`
  before sending[^soup-cert], so libsoup presents it when the server
  asks. It is also sent to the local address if that one asks.
  Since phosh-toolkit `v0.22.0` the client gives it to each new
  connection before the handshake, so a request never waits for the main
  loop there (nexumia-de/phosh-toolkit#208). Since `v0.23.0` a
  certificate that is chosen, replaced or removed counts from the next
  request on, not only after a restart (nexumia-de/phosh-toolkit#210).
- **Missing certificate**, recognised in three forms: GIO's
  `CERTIFICATE_REQUIRED`; with TLS 1.3 a received alert "Certificate is
  required" (the handshake completes before the server checks, verified
  with the tests' Python server); and nginx's HTTP 400 page "No required
  SSL certificate was sent". All become "The server asks for a client
  certificate" and mark the certificate row.
- The server certificate is checked against the system's CAs. A
  server signed by the owner's own CA works once that CA is in the
  phone's trust store, which the Flatpak reads through p11-kit; Ephyra
  has no CA file of its own ([decision](decisions/private-ca-system-trust.md)).

# Proxy login

Some reverse proxies have their own login in front of Jellyfin
(Pangolin's resource authentication, Authelia, Authentik, …). The owner's
proxy sets it for all resources: mutual TLS worked, then the proxy
answered `401 Unauthorized` (2026-11-04). The toolkit detects this and
shows the proxy's login page in a web view
([proxy login](../../phosh-toolkit/docs/shared-connection.md#proxy-login-proxy_login)):

- during setup, from the connection form;
- later, when the proxy's session runs out: the router's `proxy-login`
  signal opens the page from the window (`Window._on_proxy_login`), and
  the app is not signed out of Jellyfin.

The proxy's cookies are kept in the keyring (kind `proxy-cookies`) and
loaded by `Connection`; they go only to the server's address, also for
playback through the media proxy.

Since phosh-toolkit `v0.4.0` the web view gives the client certificate
only to the server's host and to `certificate_hosts_extra`; any other
host that asks for it gets none and its request is cancelled. A login
whose identity provider is on another host behind the same mutual TLS
(Pangolin's or Authelia's page on `auth.example.org`, Jellyfin on
`media.example.org`) needs that host listed in the connection form's **Other Certificate Hosts**
row (an expander in the server group, shown while a certificate is chosen;
comma- or space-separated, addresses reduced to their host, lower case;
`proxy_login.parse_hosts`). The toolkit's `ConnectionForm` (v0.5.0,
nexumia-de/phosh-toolkit#52/#53) fills it from `account.certificate_hosts`,
`apply()` writes it back, and it passes the hosts to `make_page`, so the
first connect in setup works too. `Window._on_proxy_login` passes the
account's list as `certificate_hosts_extra` (#33; test
`test_proxy_login_opens_the_login_page`).

# The first page

`SetupPage` (`setup.py`) asks only for what is needed (#119): the server's
address and the client certificate, then **Connect** right below, in view
at 360×720 without scrolling. No field has the focus at the start, since
the on-screen keyboard would cover the page. **Home Network** is one row
below Connect, "Optional, can be set later in Preferences"
(`setup_home.py`): it unfolds the form's own group. It is unfolded from
the start when a home network is saved (after a sign-out), and unfolds by
itself when the local address is wrong or does not answer, because
Connect checks that one too. This page and Sign In have the main menu
with Report a Problem, What's New and About, without Preferences, which
need an account (`main_menu.py`).

# Changing it in the preferences

Preferences → Connection (`preferences_connection.py`) shows the account,
then the setup form. It is the one page that does not save at once: the
server is asked first, and another server than the signed-in one is
refused. While something differs from what is saved, a bar with **Save
and Reconnect** is in view at the bottom of the page, and closing the
dialog asks "Save Changes?" (Cancel, Discard, Save; #117). A Wi-Fi name
typed but not added counts as a change and is added on saving. Save in
the question closes the dialog only when the server answered; otherwise
the page shows why. Discard while the server is asked saves nothing; when
the server answers while the question is open, everything is being saved
and both close.

# Saving and the keyring

With a locked keyring every call that needs a secret opens the unlock
prompt and blocks until it is answered, so saving asks it in a worker
(#180; the form does since phosh-toolkit `v0.30.0`).

- **Preferences**: once the server has agreed, `form.apply(account, done)`
  writes into a copy of the account. `Connection.reconnect_as()` takes it
  over when the keyring is done, saves, reads the certificate
  (`load_certificate(done)`) and looks for the route. Until then the
  account, its file and the certificate in use stay as they were. The
  dialog can be closed meanwhile without a question: Discard could no
  longer take back what is being written. Later changes are saved after it.
- **Sign In**: `connection.sign_in(…, keep=…)` keeps the form first, then
  the token (`signed_in_as()`), then saves the account: after an error
  nobody is signed in.
- An error (a full disk) is shown as "Connection not saved: …" on the page,
  or as a toast when the preferences were closed meanwhile; the values stay
  in the form.
- The login of the upload folder is read and saved in a worker as well
  ([uploads](uploads.md#the-login), #181), and so are the cookies of the
  proxy's login page (phosh-toolkit `v0.31.0`).
- When the prompt was dismissed while the preferences read the proxy's
  cookies, saving leaves the stored ones as they are (#184; phosh-toolkit
  `v0.32.0`). Before, it deleted them and the proxy asked for its login
  again.

# The start and Sign Out

The window shows at once (#182). When the account file names a user,
`Connection.read_login()` reads token, certificate password and proxy
cookies in a worker (`stored_login.py`) and emits `login-read`; until then
nobody is signed in and nothing of the library or the downloads exists.
`StartPage` (`start_page.py`) stands in: empty for 0.4 s, so that nothing
flashes with an unlocked keyring, then a spinner with "Waiting for the
keyring". After that:

| The keyring | The window |
|---|---|
| has the token | looks for the route, shows the library |
| has none, or [another account's](#the-token-and-its-account) | the setup page |
| could not be asked (`KeyringUnavailable`: prompt dismissed, no keyring) | "Can't Open the Keyring" with **Try Again** and **Sign In Again** |

- After a failure nothing else is asked, and never again by itself: every
  question may open the prompt again. The account file stays as it is.
- Sign In Again is for a system without a keyring, where Try Again never
  helps: the token is then kept in memory until the app quits.
- Nobody signed in, or no token: the start reads nothing else, the setup
  form reads certificate and cookies itself.
- **Sign Out** and a `401` drop the token at once; a worker removes it from
  the keyring. Storing and removing it run one after the other
  (`stored_token.StoredToken`), so a removal that still waits for the
  prompt does not take the token of the next sign-in. The app's process
  ends only when the keyring has answered.
- What is on the phone stays out of reach while the keyring is locked, as
  before: showing the downloads meanwhile would flash at every start.

# The token and its account

A keyring whose unlock prompt is dismissed refuses to store and to remove.
A new token is then kept in memory until the app quits, and the keyring
still has the one from before. So that this one is never sent to another
server or as another user (#188, `stored_token.py`), the account file says
which token is its own:

- `token_digest` is the SHA-256 of server id, user id and token. It is
  written with every sign-in. A token that does not match is not used: the
  setup page shows, and the keyring, which has just answered, is asked to
  remove it. If it refuses, the next start does the same.
- Files of versions up to 0.8.0 have no digest. Their token is taken as it
  is and the digest added at that start. A mismatch such a version already
  left behind can't be recognised. The entry in the keyring is unchanged, so
  an older version still reads it.
- `token_left` is set by Sign Out (and a `401`) and goes once the keyring
  says the token is gone. Until then the next sign-in replaces the token, or
  the setup page has it removed as soon as its form got an answer from the
  keyring (`keyring.KEYRING.answers`): never with a prompt just for that.
- When the account of a sign-in can't be saved (a full disk), its token is
  removed again.

The digest gives nothing away: the token is long and random. Instead of
the digest, server and user could stand next to the token in the keyring;
then an older version could no longer read the entry.

# Sign-in and secrets

`POST /Users/AuthenticateByName` with the `Authorization: MediaBrowser
Client="Ephyra", Device=…, DeviceId=…, Version=…` header[^jf-auth]; the
token comes back as `AccessToken` and is sent as `Token="…"` in the same
header from then on, never in URLs. Token, certificate password and the
login of the upload folder ([uploads](uploads.md)) are
stored with libsecret (schema `de.nexumia.Ephyra`, attribute `kind`); in
the Flatpak libsecret uses the Secret portal. A `401` from the server
signs out and shows the setup page.

The account file `$XDG_CONFIG_HOME/ephyra/account.json` (version 1)
holds addresses, home networks, server and user ids and names, the
device id, which token is its own, the quality settings and the last
search terms ([design](design.md) rule 4), which Sign Out and a `401`
remove. A broken file is kept as `.bad`, one that could not be read as `.unread`
once a new one is saved.

# Security notes

- At home the local address is usually plain HTTP: the token and the
  password at sign-in cross the home Wi-Fi unencrypted. Use an `https`
  local address if that matters.
- A Wi-Fi with the same name elsewhere makes Ephyra try the local
  address there; a stranger's server at that address fails the server
  id check, but anyone who fakes the public server info (no token
  needed) could still receive the token. Prefer an `https` local
  address, or leave the home list empty to always use the remote URL.

# Verified (2026-11-03, cloud container, Ubuntu 24.04, libsoup 3.4.4, GLib 2.80)

- `tests/test_connection.py`: the client against `ephyra/demo.py` over
  real mutual TLS (CA, server and client certificates made with
  `openssl`): refused without the certificate (`certificate-required`),
  works with the PKCS #12 file; PEM and PKCS #12 loading, wrong password,
  missing key; the route on a home network, elsewhere, with the local
  server down, and with a different server at the local address.
- `tests/test_setup_ui.py` (2026-12-23): Connect in view at 360×720, the
  home network folded, unfolded by a tap, a saved one or an error, no
  focused field, the main menu on both pages.
- `tests/test_ui.py`: the setup page marks the certificate row without
  a certificate, then signs in with it.
- `tests/test_keyring_worker_ui.py` (2027-01-01): saving and signing in
  with a keyring that refuses the main thread and waits like a prompt, and
  with a full disk. Not a real keyring's prompt.
- `tests/test_keyring_start_ui.py` (2027-01-01): the start and Sign Out with
  the same stand-in, a dismissed prompt, and a sign-in right after a
  sign-out that still waits.
- `tests/test_stored_token.py` (2027-01-01): a keyring that refuses to store
  or remove, with the toolkit's keyring code over a stand-in for libsecret,
  and an account file without a digest. Not a real keyring.
- Not yet on the phone: NetworkManager access from the Flatpak and the
  owner's real reverse proxy ([owner checks](owner-checks.md)).

[^jf-auth]: Jellyfin server, AuthorizationContext
[^jf-system]: Jellyfin server, SystemController
[^soup-cert]: libsoup 3, soup_message_set_tls_client_certificate
[^nm-dbus]: NetworkManager D-Bus API
