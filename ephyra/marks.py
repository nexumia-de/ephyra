"""Marking as played or unplayed on the server, and taking it back
(docs/design.md, rule 6). For a show or a season Jellyfin applies the mark
to every episode inside (Folder.MarkPlayed, MarkUnplayed) and forgets each
one's resume position; unplayed also forgets when and how often it was
watched (BaseItem.MarkUnplayed). No GTK."""
import logging

from phosh_toolkit.http import HttpError

from ephyra.offline import outbox

log = logging.getLogger("ephyra.marks")
FOLDERS = ("Series", "Season")
# What a mark changes and UpdateUserItemDataDto can write back.
FIELDS = ("Played", "PlaybackPositionTicks", "PlayCount", "LastPlayedDate")


class Mark:
    """One tap on the played button of `item`. `before`: {item id:
    UserData} of everything the mark changes, as it was."""

    def __init__(self, item, played, before=None):
        self.item = item
        self.played = played
        self.before = before
        self._left = None

    @property
    def folder(self):
        return self.item.get("Type") in FOLDERS

    def send(self, jellyfin):
        """Set the mark; returns the server's answer. In a worker."""
        if self.before is None:
            # Once only: Connection.call runs this again when the answer
            # got lost, and by then the server may have set the mark.
            self.before = self._read(jellyfin)
        return jellyfin.set_played(self.item["Id"], self.played)

    def _read(self, jellyfin):
        item_id = self.item["Id"]
        if not self.folder:
            return {item_id: jellyfin.user_data(item_id) or {}}
        # Without a file there is nothing to watch or to count.
        return {e["Id"]: e.get("UserData") or {}
                for e in jellyfin.episode_marks(item_id)
                if e.get("LocationType") != "Virtual"}

    # --- the toast ---------------------------------------------------------

    @property
    def lost(self):
        """Whether the mark took something away that a second tap does not
        bring back: any episode of a show, a resume position."""
        if self.folder:
            return any(self._changes(data) for data in self.before.values())
        return any(data.get("PlaybackPositionTicks") for data in self.before.values())

    def _changes(self, data):
        if not self.played:
            return any(data.get(key) for key in FIELDS)
        # A played one without a date gets today's.
        return not (data.get("Played") and data.get("LastPlayedDate")) \
            or bool(data.get("PlaybackPositionTicks"))

    @property
    def title(self):
        """"7 episodes now played": those that were not before."""
        state = "played" if self.played else "unplayed"
        count = sum(bool(d.get("Played")) != self.played for d in self.before.values())
        if not self.folder or not count:
            return f"Marked as {state}"
        # Short: next to Undo a 360 px toast has room for some 25 letters,
        # and played or unplayed must not be what is cut off.
        return f"{count} episode{'' if count == 1 else 's'} now {state}"

    # --- undo --------------------------------------------------------------

    def restore(self, jellyfin):
        """Give everything its former state; returns {item id: the
        server's answer}. In a worker. After a network error it can be
        called again and goes on with what is left."""
        if self._left is None:
            self._left = {i: d for i, d in self.before.items()
                          if not self.folder or self._changes(d)}
        answers = {}
        for item_id, data in list(self._left.items()):
            try:
                answers[item_id] = put_back(jellyfin, item_id, data)
            except HttpError as e:
                if outbox.later(e):
                    raise
                # Gone from the server meanwhile: the others still count.
                log.warning("%s not restored: %s", item_id, e)
            del self._left[item_id]
        return answers


def put_back(jellyfin, item_id, data):
    """Write one item's former `data`. The server ignores an empty
    LastPlayedDate; only marking as unplayed clears the one that marking
    as played has set, and Next Up goes by it."""
    answer = None
    if not data.get("LastPlayedDate"):
        answer = jellyfin.set_played(item_id, False)
        if not any(data.get(key) for key in FIELDS):
            return answer
    return jellyfin.set_user_data(
        item_id, {key: data[key] for key in FIELDS if data.get(key) is not None})
