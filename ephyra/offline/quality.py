"""The quality of a download: the file as it is on the server, or a copy
the server converts (docs/downloads.md#quality). No GTK."""
ORIGINAL = "original"
DEFAULT = ORIGINAL
# Where the original is not allowed (the account may not download files).
FALLBACK = "720p"

AUDIO_BITRATE = 128_000

# key: (label, maximum height, video bit/s)
PRESETS = {
    "1080p": ("1080p", 1080, 8_000_000),
    "720p": ("720p", 720, 4_000_000),
    "480p": ("480p", 480, 1_500_000),
}


def keys():
    return [ORIGINAL, *PRESETS]


def label(key):
    """"Original", "720p · 4 Mbit/s"."""
    if key not in PRESETS:
        return "Original"
    name, _height, bitrate = PRESETS[key]
    return f"{name} · {bitrate / 1_000_000:g} Mbit/s"


def per_hour(key):
    """Bytes a converted hour takes, or None for the original."""
    if key not in PRESETS:
        return None
    return (PRESETS[key][2] + AUDIO_BITRATE) * 3600 // 8


def size_per_hour(key):
    """"1.8 GB per hour" for the preferences."""
    value = per_hour(key)
    return "as large as the file" if value is None \
        else f"about {value / 1e9:.1f} GB per hour"


def estimate(key, ticks):
    """Bytes of a converted file of `ticks` run time, for the room check
    (a guess: the server's encoder may not reach the bit rate)."""
    value = per_hour(key)
    if value is None or not ticks:
        return None
    return int(value * (ticks / 10_000_000) / 3600)


def effective(wanted, can_download):
    """The quality that is used: `wanted`, but a converted one where the
    account may not download original files."""
    if wanted == ORIGINAL and not can_download:
        return FALLBACK
    return wanted if wanted in PRESETS or wanted == ORIGINAL else DEFAULT
