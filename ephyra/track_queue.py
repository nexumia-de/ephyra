"""An album played as an album: its tracks in order, the one playing,
and where the album goes on (docs/player-controls.md#albums)."""
from ephyra import text

# Fields a track takes from its album when the server left them out, for
# the cover and the artist under it in the player.
FROM_ALBUM = {"AlbumId": "Id", "Album": "Name", "AlbumArtist": "AlbumArtist"}


class TrackQueue:
    """The album's tracks and the index of the one playing. Moving on
    makes a new queue; the player is replaced for every track."""

    def __init__(self, tracks, index=0):
        self.tracks = list(tracks)
        self.index = index

    @property
    def current(self):
        return self.tracks[self.index]

    @property
    def has_previous(self):
        return self.index > 0

    @property
    def has_next(self):
        return self.index + 1 < len(self.tracks)

    def moved(self, step):
        """The queue `step` tracks on (or back), or None past either end."""
        index = self.index + step
        if 0 <= index < len(self.tracks):
            return TrackQueue(self.tracks, index)
        return None


def album_tracks(album, children):
    """The album's playable tracks, in the order the server gave them,
    with the album's cover and names filled in where missing."""
    tracks = []
    cover = (album.get("ImageTags") or {}).get("Primary")
    for child in children:
        if child.get("MediaType") != "Audio":
            continue
        track = dict(child)
        for field, source in FROM_ALBUM.items():
            if not track.get(field) and album.get(source):
                track[field] = album[source]
        if cover and not track.get("AlbumPrimaryImageTag") \
                and track.get("AlbumId") == album.get("Id"):
            track["AlbumPrimaryImageTag"] = cover
        tracks.append(track)
    return tracks


def queue_from(tracks, track):
    """The queue that plays `track` and the rest of the album after it."""
    ids = [t.get("Id") for t in tracks]
    if track.get("Id") not in ids:
        return TrackQueue([track])
    return TrackQueue(tracks, ids.index(track["Id"]))


def resume_point(tracks):
    """(index, seconds) where the album goes on, or None to play it from
    the first track: the track listened to last, at its position if the
    server kept one, else the track after it."""
    touched = [(i, t) for i, t in enumerate(tracks)
               if _data(t).get("Played") or text.resume_seconds(t) > 0]
    if not touched:
        return None
    index, track = max(touched, key=lambda pair: (
        _data(pair[1]).get("LastPlayedDate") or "", pair[0]))
    seconds = text.resume_seconds(track)
    if seconds > 0:
        return index, seconds
    if index + 1 < len(tracks):
        return index + 1, 0
    return None


def _data(item):
    return item.get("UserData") or {}
