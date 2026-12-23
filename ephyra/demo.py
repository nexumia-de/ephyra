"""A small stand-in for a Jellyfin server that serves the recorded demo
library (tests/data/demo). The store screenshots use it
(EPHYRA_DEMO=<dir>), and the tests run the client, the proxy and mutual
TLS against it. Only the endpoints Ephyra calls are implemented.
No GTK."""
import json
import logging
import re
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

log = logging.getLogger("ephyra.demo")
# Seconds a client may take for its TLS handshake.
HANDSHAKE_TIMEOUT = 10

TOKEN = "demo-token"
PASSWORD = "demo"


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def finish_request(self, request, client_address):
        if isinstance(request, ssl.SSLSocket):
            request.settimeout(HANDSHAKE_TIMEOUT)
            try:
                request.do_handshake()
            except (OSError, ssl.SSLError) as e:
                # A client without its certificate ends here; the client
                # sees the refused handshake.
                log.debug("TLS handshake with %s failed: %s", client_address, e)
                return
            request.settimeout(None)
        super().finish_request(request, client_address)


def inherit_images(items):
    """The series' images on its seasons and episodes, as the server's
    DtoService adds them: SeriesPrimaryImageTag, and the parent's
    backdrop (ParentBackdropItemId/-ImageTags) on items without their
    own."""
    for item in items.values():
        series = items.get(item.get("SeriesId"))
        if series is None:
            continue
        tag = (series.get("ImageTags") or {}).get("Primary")
        if tag:
            item.setdefault("SeriesPrimaryImageTag", tag)
        if series.get("BackdropImageTags") and not item.get("BackdropImageTags"):
            item.setdefault("ParentBackdropItemId", series["Id"])
            item.setdefault("ParentBackdropImageTags", list(series["BackdropImageTags"]))


class DemoServer:
    def __init__(self, directory, tls=None):
        """tls: (server cert file, key file, CA file for client
        certificates) for HTTPS that requires a client certificate."""
        self.directory = Path(directory)
        self.library = json.loads((self.directory / "library.json").read_text())
        self.items = {i["Id"]: i for i in self.library["items"]}
        inherit_images(self.items)
        self.reports = []      # (path, payload) of /Sessions/Playing*
        self.playback_requests = []   # PlaybackInfo payloads
        self.stopped_encodings = []   # (deviceId, playSessionId) deleted
        # A converted stream instead of direct play; `hold` keeps its
        # playlist request waiting until set, like a server whose ffmpeg
        # starts slowly.
        self.transcode = False
        self.may_convert = True   # the user's policy (/Users/Me)
        self.hold = threading.Event()
        self.hold.set()
        # A bad network: `down` ends every connection without an answer;
        # `stall_after` bytes of a media file are sent, the rest (and any
        # later part asked for) once `flow` is set.
        self.down = False
        self.stall_after = None
        self.flow = threading.Event()
        self.sessions = 0
        self.requests = []     # (method, path, headers) seen
        self.media = bytes(range(256)) * 4096   # 1 MiB for range tests
        # Tracks of the media file as Jellyfin lists them (MediaStreams);
        # text subtitles are offered as SRT files from `subtitles`.
        self.media_streams = []
        self.subtitles = b""
        # Downloads (docs/downloads.md): the account may download original
        # files, the bytes of a converted copy, and what the client asked
        # for: (path, query, Range header) of every file request.
        self.can_download = True
        self.converted = bytes(reversed(range(256))) * 1024   # 256 KiB
        self.downloads = []
        # (method, item id, payload or query) of the calls that change an
        # item's user data, in order.
        self.user_data_calls = []
        # An administrator may list the library folders and start a scan;
        # `scans` counts the scans asked for (docs/uploads.md).
        self.administrator = True
        self.scans = 0
        # MediaSegments per item id, as Jellyfin 10.10 answers them.
        self.segments = dict(self.library.get("segments", {}))
        # Trickplay per item id, as the item's field ({source id: {width:
        # info}}), and the JPEG of each tile: {(source id, width, index)}.
        self.trickplay = {}
        self.trickplay_tiles = {}
        server = self

        class Handler(_Handler):
            owner = server

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.scheme = "http"
        if tls:
            cert, key, ca = tls
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            context.load_verify_locations(ca)
            context.verify_mode = ssl.CERT_REQUIRED
            # The handshake runs in the connection's own thread
            # (_Server.finish_request): in accept() one client that never
            # finished it held up every other connection and shutdown()
            # (#21).
            self.httpd.socket = context.wrap_socket(
                self.httpd.socket, server_side=True,
                do_handshake_on_connect=False)
            self.scheme = "https"

    @property
    def url(self):
        host, port = self.httpd.server_address
        return f"{self.scheme}://{host}:{port}"

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True,
                         name="ephyra-demo").start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    # --- queries -------------------------------------------------------

    def children(self, parent_id, recursive=False, types=None):
        out = []
        for item in self.library["items"]:
            if item.get("ParentId") == parent_id:
                out.append(item)
                if recursive and item.get("IsFolder"):
                    out.extend(self.children(item["Id"], True))
        if types:
            wanted = set(types.split(","))
            out = [i for i in out if i["Type"] in wanted]
        return out

    def descendants(self, q):
        """The items a query asks for: below parentId, or with recursive
        and no parentId those of all libraries."""
        recursive, types = q.get("recursive") == "true", q.get("includeitemtypes")
        if q.get("parentid") or not recursive:
            return self.children(q.get("parentid"), recursive, types)
        return [i for i in self.library["items"]
                if not types or i["Type"] in types.split(",")]


ROUTES = []


def route(method, pattern):
    def wrap(fn):
        ROUTES.append((method, re.compile(pattern + "$"), fn))
        return fn
    return wrap


class _Handler(BaseHTTPRequestHandler):
    owner = None
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        parts = urlsplit(self.path)
        query = {k.lower(): v[-1] for k, v in parse_qs(parts.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.owner.down:
            self.close_connection = True
            return None
        self.owner.requests.append((method, parts.path, dict(self.headers)))
        lookup = "GET" if method == "HEAD" else method
        for m, pattern, fn in ROUTES:
            match = pattern.match(parts.path)
            if m == lookup and match:
                public = fn.__name__ in ("public_info", "authenticate")
                if not public and f'Token="{TOKEN}"' not in self.headers.get(
                        "Authorization", ""):
                    return self._json(None, 401)
                payload = json.loads(body) if body else None
                return fn(self, query, payload, *match.groups())
        self._json(None, 404)

    def _json(self, data, status=200):
        body = b"" if data is None else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _bytes(self, data, content_type):
        start, end, status = 0, len(data) - 1, 200
        match = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if match and (match.group(1) or match.group(2)):
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else end
            else:
                start = len(data) - int(match.group(2))
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.end_headers()
        if self.command != "HEAD":
            self._send_media(data, start, end + 1)

    def _send_media(self, data, start, end):
        owner = self.owner
        if data is owner.media and owner.stall_after is not None:
            self.wfile.write(data[start:min(end, owner.stall_after)])
            start = max(start, min(end, owner.stall_after))
            while not owner.flow.wait(0.1):
                if owner.down:
                    self.close_connection = True
                    return
        self.wfile.write(data[start:end])


@route("GET", r"/System/Info/Public")
def public_info(h, q, p):
    h._json(h.owner.library["server"])


@route("POST", r"/Users/AuthenticateByName")
def authenticate(h, q, p):
    user = h.owner.library["user"]
    if not p or p.get("Username", "").lower() != user["Name"].lower() \
            or p.get("Pw") != PASSWORD:
        return h._json(None, 401)
    h._json({"AccessToken": TOKEN, "User": user,
             "ServerId": h.owner.library["server"]["Id"]})


@route("GET", r"/Users/Me")
def me(h, q, p):
    h._json(dict(h.owner.library["user"], Policy={
        "EnableVideoPlaybackTranscoding": h.owner.may_convert}))


@route("POST", r"/Sessions/Logout")
def logout(h, q, p):
    h._json(None, 204)


@route("GET", r"/UserViews")
def views(h, q, p):
    items = [i for i in h.owner.library["items"] if i["Type"] == "CollectionFolder"]
    h._json({"Items": items, "TotalRecordCount": len(items)})


@route("GET", r"/UserItems/Resume")
def resume(h, q, p):
    items = [h.owner.items[i] for i in h.owner.library["resume"]]
    h._json({"Items": items, "TotalRecordCount": len(items)})


@route("GET", r"/Shows/NextUp")
def next_up(h, q, p):
    items = [h.owner.items[i] for i in h.owner.library["next_up"]]
    if q.get("seriesid"):
        # The first episode not watched after the last watched one.
        episodes = sorted(h.owner.children(q["seriesid"], True, "Episode"),
                          key=lambda i: (i.get("ParentIndexNumber") or 0,
                                         i.get("IndexNumber") or 0))
        played = [n for n, e in enumerate(episodes)
                  if e.get("UserData", {}).get("Played")]
        after = episodes[(played[-1] + 1 if played else 0):]
        items = [e for e in after if not e.get("UserData", {}).get("Played")][:1]
    h._json({"Items": items, "TotalRecordCount": len(items)})


@route("GET", r"/Library/VirtualFolders")
def virtual_folders(h, q, p):
    if not h.owner.administrator:
        return h._json(None, 403)
    h._json([{"Name": i["Name"], "ItemId": i["Id"],
              "Locations": ["/srv/media/" + i["Name"].lower()]}
             for i in h.owner.library["items"] if i["Type"] == "CollectionFolder"])


@route("POST", r"/Library/Refresh")
def refresh_library(h, q, p):
    if not h.owner.administrator:
        return h._json(None, 403)
    h.owner.scans += 1
    h._json(None, 204)


@route("GET", r"/Items/Latest")
def latest(h, q, p):
    view = h.owner.items.get(q.get("parentid"), {})
    types = {"movies": "Movie", "tvshows": "Series",
             "music": "MusicAlbum"}.get(view.get("CollectionType"))
    items = h.owner.children(view.get("Id"), True, types)
    h._json(items[:int(q.get("limit", 12))])


def last_added(owner, item):
    """DateLastMediaAdded, which the server keeps for shows: the
    DateCreated of the newest episode."""
    episodes = owner.children(item["Id"], True, "Episode")
    return max((e.get("DateCreated") or "" for e in episodes), default="")


# sortBy values the demo understands, as keys of the recorded items
# (owner, item). Items without the field (the recordings have no
# DateCreated) keep the name order; the server's own rules are in its
# ItemSortBy comparers.
SORT_KEYS = {"datecreated": lambda o, i: i.get("DateCreated") or "",
             "datelastcontentadded": last_added,
             "premieredate": lambda o, i: i.get("PremiereDate")
             or str(i.get("ProductionYear") or ""),
             "communityrating": lambda o, i: i.get("CommunityRating") or 0}


def sort_items(owner, found, q):
    """Episodes and tracks by number, else by name; then by the first
    sortBy value in sortOrder."""
    found = sorted(found, key=lambda i: (i.get("IndexNumber") or 0, i["Name"]))
    first = (q.get("sortby") or "").lower().split(",")[0]
    descending = (q.get("sortorder") or "").lower().startswith("descending")
    if first in SORT_KEYS:
        found.sort(key=lambda i: SORT_KEYS[first](owner, i), reverse=descending)
    elif descending:
        found.reverse()
    return found


@route("GET", r"/Items")
def items(h, q, p):
    owner = h.owner
    if q.get("searchterm"):
        term = q["searchterm"].lower()
        types = (q.get("includeitemtypes") or "").split(",")
        found = sorted((i for i in owner.library["items"]
                        if term in i["Name"].lower() and i["Type"] in types),
                       key=lambda i: i["Name"].lower())
    else:
        found = owner.descendants(q)
        found = sort_items(owner, found, q)
    filters = set((q.get("filters") or "").lower().split(","))
    if "isunplayed" in filters:
        found = [i for i in found if not i.get("UserData", {}).get("Played")]
    if "isfavorite" in filters:
        found = [i for i in found if i.get("UserData", {}).get("IsFavorite")]
    if q.get("genres"):
        genres = {g.casefold() for g in q["genres"].split("|")}
        found = [i for i in found
                 if genres & {g.casefold() for g in i.get("Genres") or []}]
    start, limit = int(q.get("startindex", 0)), int(q.get("limit", 100))
    h._json({"Items": found[start:start + limit],
             "TotalRecordCount": len(found), "StartIndex": start})


@route("GET", r"/Genres")
def genres(h, q, p):
    found = h.owner.descendants(dict(q, recursive="true"))
    names = sorted({g for i in found for g in i.get("Genres") or []})
    h._json({"Items": [{"Name": n, "Type": "Genre"} for n in names],
             "TotalRecordCount": 0})


@route("GET", r"/Items/([0-9a-f]+)")
def item(h, q, p, item_id):
    owner = h.owner
    if item_id not in owner.items:
        return h._json(None, 404)
    found = dict(owner.items[item_id])
    if found.get("MediaType") == "Video":
        # What a download needs: the file, its tracks, the user's right.
        found["CanDownload"] = owner.can_download
        found["MediaSources"] = [{
            "Id": item_id, "Container": "mkv", "Size": len(owner.media),
            "RunTimeTicks": found.get("RunTimeTicks"),
            "MediaStreams": [dict(s) for s in owner.media_streams]}]
        found["Trickplay"] = owner.trickplay.get(item_id, {})
    h._json(found)


@route("GET", r"/Items/([0-9a-f]+)/Download")
def download(h, q, p, item_id):
    owner = h.owner
    owner.downloads.append((h.path.split("?")[0], q, h.headers.get("Range")))
    if item_id not in owner.items:
        return h._json(None, 404)
    if not owner.can_download:
        return h._json(None, 403)
    h._bytes(owner.media, "video/x-matroska")


@route("GET", r"/Videos/([0-9a-f]+)/stream\.(\w+)")
def converted_stream(h, q, p, item_id, container):
    owner = h.owner
    owner.downloads.append((h.path.split("?")[0], q, h.headers.get("Range")))
    h._bytes(owner.converted, "video/mp4")


@route("GET", r"/UserItems/([0-9a-f]+)/UserData")
def user_data(h, q, p, item_id):
    if item_id not in h.owner.items:
        return h._json(None, 404)
    h._json(h.owner.items[item_id].setdefault("UserData", {}))


@route("POST", r"/UserItems/([0-9a-f]+)/UserData")
def set_user_data(h, q, p, item_id):
    owner = h.owner
    if item_id not in owner.items:
        return h._json(None, 404)
    owner.user_data_calls.append(("POST UserData", item_id, p))
    data = owner.items[item_id].setdefault("UserData", {})
    for key in ("Played", "PlaybackPositionTicks", "PlayCount", "LastPlayedDate"):
        # A null is ignored (UserDataManager.SaveUserData).
        if p and p.get(key) is not None:
            data[key] = p[key]
    count_up(owner, owner.items[item_id])
    h._json(data)


@route("GET", r"/Shows/([0-9a-f]+)/Seasons")
def seasons(h, q, p, series_id):
    found = h.owner.children(series_id, types="Season")
    h._json({"Items": found, "TotalRecordCount": len(found)})


@route("GET", r"/Shows/([0-9a-f]+)/Episodes")
def episodes(h, q, p, series_id):
    if q.get("seasonid"):
        found = h.owner.children(q["seasonid"], types="Episode")
    else:
        # The whole series in order, as TvShowsController lists it.
        found = h.owner.children(series_id, True, "Episode")
        found.sort(key=lambda i: (i.get("ParentIndexNumber") or 0,
                                  i.get("IndexNumber") or 0))
    if q.get("startitemid"):
        ids = [i["Id"] for i in found]
        start = q["startitemid"]
        found = found[ids.index(start):] if start in ids else []
    if q.get("limit"):
        found = found[:int(q["limit"])]
    h._json({"Items": found, "TotalRecordCount": len(found)})


@route("GET", r"/MediaSegments/([0-9a-f]+)")
def media_segments(h, q, p, item_id):
    found = h.owner.segments.get(item_id, [])
    h._json({"Items": found, "TotalRecordCount": len(found)})


@route("GET", r"/Items/([0-9a-f]+)/Images/(\w+)")
def image(h, q, p, item_id, kind):
    path = h.owner.directory / "images" / f"{item_id}-{kind}.jpg"
    if not path.is_file():
        return h._json(None, 404)
    h._bytes(path.read_bytes(), "image/jpeg")


@route("GET", r"/Videos/([0-9a-f]+)/Trickplay/(\d+)/(\d+)\.jpg")
def trickplay_tile(h, q, p, source_id, width, index):
    tile = h.owner.trickplay_tiles.get((source_id, int(width), int(index)))
    if tile is None:
        return h._json(None, 404)
    h._bytes(tile, "image/jpeg")


@route("POST", r"/Items/([0-9a-f]+)/PlaybackInfo")
def playback_info(h, q, p, item_id):
    item = h.owner.items[item_id]
    streams = [dict(s) for s in h.owner.media_streams]
    audio = [s["Index"] for s in streams if s["Type"] == "Audio"]
    for s in streams:
        if s["Type"] == "Subtitle":
            # As Jellyfin's StreamBuilder answers Ephyra's SRT profile.
            s["DeliveryMethod"] = "External"
            s["DeliveryUrl"] = (f"/Videos/{item_id}/{item_id}/Subtitles/"
                                f"{s['Index']}/0/Stream.srt?ApiKey={TOKEN}")
    for s in streams:
        if s["Type"] == "Subtitle" and s.get("IsTextSubtitleStream") is False:
            # Picture subtitles match no profile (StreamBuilder).
            s["DeliveryMethod"] = "Encode"
            s.pop("DeliveryUrl")
    p = p or {}
    owner = h.owner
    owner.playback_requests.append(p)
    if p.get("MediaSourceId") != item_id:
        # Like MediaInfoHelper: track indexes only with their source.
        p = dict(p, AudioStreamIndex=None, SubtitleStreamIndex=None)
    owner.sessions += 1
    session = f"demo-session-{owner.sessions}"
    subtitle = p.get("SubtitleStreamIndex")
    if subtitle is None:
        # The server's pick from the user's settings: a default track.
        subtitle = next((s["Index"] for s in streams if s["Type"] == "Subtitle"
                         and s.get("IsDefault")), -1)
    burn = any(s["Index"] == subtitle and s.get("DeliveryMethod") == "Encode"
               for s in streams)
    transcode = owner.transcode or burn or not p.get("EnableDirectPlay", True)
    source = {
        "Id": item_id, "Container": "mkv", "SupportsDirectPlay": not transcode,
        "SupportsDirectStream": not transcode, "SupportsTranscoding": True,
        "RunTimeTicks": item.get("RunTimeTicks"), "ETag": "demo",
        "MediaStreams": streams,
        "DefaultAudioStreamIndex": p.get("AudioStreamIndex") or
        (audio[0] if audio else None),
        "DefaultSubtitleStreamIndex": subtitle}
    if transcode:
        source["TranscodingUrl"] = (
            f"/videos/{item_id}/master.m3u8?MediaSourceId={item_id}"
            f"&PlaySessionId={session}&SubtitleStreamIndex={subtitle}"
            f"&ApiKey={TOKEN}")
    h._json({"PlaySessionId": session, "MediaSources": [source]})


@route("GET", r"/videos/([0-9a-f]+)/master\.m3u8")
def master(h, q, p, item_id):
    # Not a real playlist: the tests stop before or when GStreamer fails.
    h.owner.hold.wait(30)
    h._bytes(b"#EXTM3U\n", "application/vnd.apple.mpegurl")


@route("DELETE", r"/Videos/ActiveEncodings")
def active_encodings(h, q, p):
    h.owner.stopped_encodings.append((q.get("deviceid"), q.get("playsessionid")))
    h._json(None, 204)


@route("GET", r"/Videos/([0-9a-f]+)/[0-9a-f]+/Subtitles/(\d+)/0/Stream\.srt")
def subtitle(h, q, p, item_id, index):
    h._bytes(h.owner.subtitles, "text/plain")


@route("GET", r"/(?:Videos|Audio)/([0-9a-f]+)/stream")
def stream(h, q, p, item_id):
    h._bytes(h.owner.media, "video/x-matroska")


@route("POST", r"(/Sessions/Playing(?:/Progress|/Stopped)?)")
def report(h, q, p, path):
    h.owner.reports.append((path, p))
    h._json(None, 204)


def mark(owner, item_id, change):
    """Folder.MarkPlayed and MarkUnplayed: `change` for the user data of
    every video in a folder, or of the item itself."""
    item = owner.items[item_id]
    videos = [i for i in owner.children(item_id, True) if not i.get("IsFolder")] \
        if item.get("IsFolder") else [item]
    for video in videos:
        change(video.setdefault("UserData", {}))
        count_up(owner, video)


def count_up(owner, item):
    """What the server works out from an item's data: how far it is
    watched, and of the folders above whether all in them is."""
    data = item["UserData"]
    data.pop("PlayedPercentage", None)
    if data.get("PlaybackPositionTicks") and item.get("RunTimeTicks"):
        data["PlayedPercentage"] = round(
            100 * data["PlaybackPositionTicks"] / item["RunTimeTicks"], 1)
    folder = owner.items.get(item.get("ParentId"))
    while folder is not None and folder["Type"] in ("Season", "Series"):
        left = sum(not e.get("UserData", {}).get("Played")
                   for e in owner.children(folder["Id"], True, "Episode"))
        folder["UserData"].update(Played=not left, UnplayedItemCount=left)
        folder = owner.items.get(folder.get("ParentId"))


@route("POST", r"/UserPlayedItems/([0-9a-f]+)")
def played(h, q, p, item_id):
    def change(data):
        # BaseItem.MarkPlayed: a date it had stays.
        when = q.get("dateplayed") or data.get("LastPlayedDate") \
            or "2026-12-23T12:00:00.0000000Z"
        data.update(Played=True, PlaybackPositionTicks=0, LastPlayedDate=when,
                    PlayCount=max(data.get("PlayCount", 0), 1))
    mark(h.owner, item_id, change)
    h.owner.user_data_calls.append(("POST Played", item_id, q.get("dateplayed")))
    h._json(h.owner.items[item_id]["UserData"])


@route("DELETE", r"/UserPlayedItems/([0-9a-f]+)")
def unplayed(h, q, p, item_id):
    def change(data):
        # BaseItem.MarkUnplayed.
        data.update(Played=False, PlaybackPositionTicks=0, PlayCount=0)
        data.pop("LastPlayedDate", None)
    mark(h.owner, item_id, change)
    h.owner.user_data_calls.append(("DELETE Played", item_id, None))
    h._json(h.owner.items[item_id]["UserData"])


@route("POST", r"/UserFavoriteItems/([0-9a-f]+)")
def favorite(h, q, p, item_id):
    h.owner.items[item_id]["UserData"]["IsFavorite"] = True
    h._json(h.owner.items[item_id]["UserData"])


@route("DELETE", r"/UserFavoriteItems/([0-9a-f]+)")
def unfavorite(h, q, p, item_id):
    h.owner.items[item_id]["UserData"]["IsFavorite"] = False
    h._json(h.owner.items[item_id]["UserData"])
