"""What was watched without the server, waiting to be sent: one entry per
item, the newest, kept in `offline-progress.json` (docs/downloads.md#watching-offline).
The conflict rule is "newer wins per item": an entry is dropped when the
server's `LastPlayedDate` for the item is later than the entry. No GTK."""
import json
import logging
import threading
from datetime import datetime, timezone

from phosh_toolkit.http import SERVER, HttpError

from ephyra.offline.index import write_json

log = logging.getLogger("ephyra.offline")
TICKS = 10_000_000

POSITION, PLAYED, UNPLAYED = "position", "played", "unplayed"
# The server's own limit for "watched" (MaxResumePct, 90 %).
PLAYED_FROM = 0.9
# Shorter than this is not worth resuming (MinResumePct, 5 %).
RESUME_FROM = 0.05


def now():
    return datetime.now(timezone.utc)


def stamp(moment):
    """ISO 8601 in UTC, as Jellyfin's DateTime fields."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_date(text):
    """A datetime from the server's text, or None. Jellyfin writes up to
    seven fractional digits."""
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    if "." in text:
        head, _, rest = text.partition(".")
        digits = len(rest) - len(rest.lstrip("0123456789"))
        text = f"{head}.{rest[:digits][:6].ljust(6, '0')}{rest[digits:]}"
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def outcome(position, duration, ended=False):
    """What a stop of the player means: (played, ticks of the resume
    position). Played from 90 %, or at the end; no position for the
    first 5 %, as the server counts."""
    if ended or (duration and position / duration >= PLAYED_FROM):
        return True, 0
    if duration and position / duration < RESUME_FROM:
        return False, 0
    return False, int(position * TICKS)


class Outbox:
    def __init__(self, path):
        self.path = path
        self.entries = {}     # item id -> {"kind", "ticks", "at"}
        # The main loop records, a worker sends (send_all).
        self._lock = threading.Lock()
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            self.path.replace(self.path.with_name(self.path.name + ".bad"))
            return
        for item_id, entry in (data.get("entries") or {}).items():
            if isinstance(entry, dict) and entry.get("kind") in (POSITION, PLAYED, UNPLAYED):
                self.entries[item_id] = entry

    def save(self):
        try:
            write_json(self.path, {"version": 1, "entries": self.entries})
        except OSError as e:
            log.warning("offline progress not saved: %s", e)

    def __len__(self):
        return len(self.entries)

    def __contains__(self, item_id):
        with self._lock:
            return item_id in self.entries

    def record(self, item_id, kind, ticks=0, at=None):
        """Remember what happened to an item; it replaces an older entry
        of the same item."""
        with self._lock:
            self.entries[item_id] = {"kind": kind, "ticks": int(ticks),
                                     "at": stamp(at or now())}
            self.save()

    def get(self, item_id):
        with self._lock:
            return self.entries.get(item_id)

    def put_back(self, item_id, entry):
        """What was waiting before the newest entry, None for nothing."""
        with self._lock:
            if entry is None:
                self.entries.pop(item_id, None)
            else:
                self.entries[item_id] = entry
            self.save()

    def pending(self):
        """(item id, entry), oldest first."""
        with self._lock:
            return sorted(self.entries.items(), key=lambda pair: pair[1]["at"])

    def discard(self, item_id, entry):
        """Remove `entry` unless a newer one replaced it meanwhile."""
        with self._lock:
            if self.entries.get(item_id) == entry:
                del self.entries[item_id]
                self.save()


def send_all(outbox, jellyfin, sent=None):
    """Send what is waiting, oldest first, in the calling worker thread.
    An entry goes only after the server answered 2xx, or when it is
    outdated; a network or server error stops the run and the rest stays
    for the next one. `sent(item_id, user_data)` gets the user data the
    server answered with. Returns how many entries were handled."""
    handled = 0
    for item_id, entry in outbox.pending():
        try:
            data = send_one(jellyfin, item_id, entry)
        except HttpError as e:
            if later(e):
                log.info("offline progress: stopped at %s: %s", item_id, e)
                break
            # The server refuses it for good (item gone, no access).
            log.warning("offline progress for %s dropped: %s", item_id, e)
            data = None
        outbox.discard(item_id, entry)
        handled += 1
        if sent is not None and data is not None:
            sent(item_id, data)
    return handled


def later(error):
    """Whether sending may work later: no route, a login or certificate
    to fix, a server that is busy; not a refusal of this entry."""
    return error.kind != SERVER or error.status >= 500 or error.status in (408, 429)


def send_one(jellyfin, item_id, entry):
    """Send one entry unless the server knows something newer; returns
    the server's user data for the item, or None if it was dropped."""
    when = parse_date(entry["at"])
    try:
        current = jellyfin.user_data(item_id)
    except HttpError as e:
        if e.status == 404:
            return None
        raise
    last = parse_date((current or {}).get("LastPlayedDate"))
    if last is not None and when is not None and last > when:
        log.info("offline progress for %s is older than the server's: dropped", item_id)
        return current
    if entry["kind"] == PLAYED:
        return jellyfin.set_played(item_id, True, date=entry["at"])
    if entry["kind"] == UNPLAYED:
        return jellyfin.set_played(item_id, False)
    return jellyfin.set_position(item_id, entry["ticks"], entry["at"])
