"""Films and series the user has as files on the phone (video folders):
found by their names and `.nfo` files, shown and played in the app, with
their own watched state (docs/local-videos.md)."""

ID_PREFIX = "local-"


def is_local_id(item_id):
    """True for the id of something found in a video folder; the
    server knows none of these."""
    return str(item_id or "").startswith(ID_PREFIX)
