"""Which trickplay picture belongs to a time, and how its tile is asked
for (#153). No display needed."""
import pytest
from phosh_toolkit.http import HttpError

from ephyra import trickplay
from ephyra.api import Jellyfin
from ephyra.demo import TOKEN

SOURCE = "0123456789abcdef0123456789abcdef"


def info(width=320, height=180, count=720, **more):
    return dict({"Width": width, "Height": height, "TileWidth": 10,
                 "TileHeight": 10, "ThumbnailCount": count, "Interval": 10000,
                 "Bandwidth": 1}, **more)


def test_the_picture_of_a_time():
    tiles = trickplay.parse({SOURCE: {"320": info()}}, SOURCE)
    assert tiles.at(0, 7200) == (0, 0, 0)
    assert tiles.at(9.9, 7200) == (0, 0, 0)
    assert tiles.at(10, 7200) == (0, 1, 0)
    assert tiles.at(125, 7200) == (0, 2, 1)
    assert tiles.at(999, 7200) == (0, 9, 9)
    assert tiles.at(1000, 7200) == (1, 0, 0)


def test_the_last_picture_stands_for_the_end():
    tiles = trickplay.parse({SOURCE: {"320": info(count=720)}}, SOURCE)
    assert tiles.at(7199, 7205) == tiles.at(7205, 7205) == (7, 9, 1)


def test_a_count_of_tiles_instead_of_pictures_is_not_used():
    """TrickplayManager sets ThumbnailCount to the number of tile files
    when it finds them on disk."""
    tiles = trickplay.parse({SOURCE: {"320": info(count=8)}}, SOURCE)
    assert tiles.at(3600, 7200) == (3, 0, 6)


def test_the_smallest_sharp_width_is_chosen():
    def width(*widths):
        return trickplay.parse(
            {SOURCE: {str(w): info(width=w) for w in widths}}, SOURCE).width
    assert width(640, 320, 160) == 320
    assert width(160, 240) == 240


def test_a_tile_too_large_for_a_phone_is_not_used():
    huge, large = info(width=1280, height=720), info(width=640, height=360)
    assert trickplay.parse({SOURCE: {"1280": huge}}, SOURCE) is None
    assert trickplay.parse({SOURCE: {"1280": huge, "640": large}},
                           SOURCE).width == 640
    small = info(width=240, height=135)
    assert trickplay.parse({SOURCE: {"1280": huge, "240": small}},
                           SOURCE).width == 240


@pytest.mark.parametrize("manifest", [
    None, {}, {SOURCE: {}}, {SOURCE: None}, {"other": {"320": info()}},
    {SOURCE: {"320": info(Interval=0)}}, {SOURCE: {"320": info(height=0)}},
    {SOURCE: {"320": {"Width": 320}}}])
def test_no_pictures(manifest):
    assert trickplay.parse(manifest, SOURCE) is None


def test_the_tile_is_asked_for_without_the_token_in_the_url(demo):
    demo.trickplay_tiles[SOURCE, 320, 2] = b"jpeg"
    jellyfin = Jellyfin()
    jellyfin.base_url, jellyfin.token = demo.url, TOKEN
    assert jellyfin.trickplay_tile(SOURCE, 320, 2) == b"jpeg"
    method, path, headers = demo.requests[-1]
    assert (method, path) == ("GET", f"/Videos/{SOURCE}/Trickplay/320/2.jpg")
    assert TOKEN in headers["Authorization"]
    assert TOKEN not in jellyfin.url(path)
    with pytest.raises(HttpError):
        jellyfin.trickplay_tile(SOURCE, 320, 3)
