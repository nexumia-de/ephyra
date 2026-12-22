"""An album played as an album (docs/player-controls.md#albums): the
queue, the tracks' album fields and where Resume goes on."""
from ephyra.track_queue import TrackQueue, album_tracks, queue_from, resume_point

TICKS = 10_000_000
ALBUM = {"Id": "a", "Type": "MusicAlbum", "Name": "Tidal Sketches",
         "AlbumArtist": "The Low Tides", "ImageTags": {"Primary": "c0ver"}}


def track(n, **data):
    return {"Id": f"t{n}", "Name": f"Track {n}", "IndexNumber": n,
            "MediaType": "Audio", "AlbumId": "a", "RunTimeTicks": 200 * TICKS,
            "UserData": data}


def test_queue_moves_on_and_back_within_the_album():
    tracks = [track(1), track(2), track(3)]
    queue = queue_from(tracks, tracks[1])
    assert queue.current["Id"] == "t2" and queue.has_previous and queue.has_next
    last = queue.moved(1)
    assert last.current["Id"] == "t3" and not last.has_next
    assert last.moved(1) is None
    assert queue.moved(-1).current["Id"] == "t1"
    assert queue.moved(-2) is None
    # A track that is not in the list plays alone.
    alone = queue_from(tracks, track(9))
    assert alone.tracks == [track(9)] and not alone.has_next


def test_album_tracks_take_cover_and_names_from_the_album():
    given = dict(track(1), AlbumArtist="Guest", Album="")
    tracks = album_tracks(ALBUM, [given, {"Id": "f", "Type": "Folder"}])
    assert len(tracks) == 1
    first = tracks[0]
    assert first["AlbumPrimaryImageTag"] == "c0ver"
    assert first["Album"] == "Tidal Sketches"
    assert first["AlbumArtist"] == "Guest"
    assert "Album" not in given or given["Album"] == ""   # copied, not changed


def test_resume_point():
    assert resume_point([track(1), track(2)]) is None
    # A track the server kept a position of goes on there.
    tracks = [track(1, Played=True), track(2, PlaybackPositionTicks=61 * TICKS),
              track(3)]
    assert resume_point(tracks) == (1, 61)
    # Else after the track listened to last.
    tracks = [track(1, Played=True, LastPlayedDate="2026-12-01T10:00:00Z"),
              track(2, Played=True, LastPlayedDate="2026-12-01T09:00:00Z"),
              track(3)]
    assert resume_point(tracks) == (1, 0)
    # Listened to the end: Play starts again at the first track.
    tracks = [track(1, Played=True), track(2, Played=True)]
    assert resume_point(tracks) is None


def test_track_queue_of_one():
    queue = TrackQueue([track(1)])
    assert not queue.has_next and not queue.has_previous
