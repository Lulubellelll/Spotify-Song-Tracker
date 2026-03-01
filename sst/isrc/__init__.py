"""
ISRC resolution package.

Resolves missing ISRC codes for Spotify tracks using a provider chain:
  1. Deezer  (fast, free, ~87% hit rate)
  2. MusicBrainz  (slower, 1 req/sec, fills some gaps)

Usage:
    from sst.isrc import resolve_isrcs

    rows = [{"track_name": "...", "artists": "...", "isrc": None, ...}, ...]
    resolve_isrcs(rows)
"""

import logging
from typing import Optional
from . import deezer, musicbrainz

logger = logging.getLogger(__name__)

# Ordered list of providers to try
_PROVIDERS = [
    ("Deezer", deezer.lookup),
    ("MusicBrainz", musicbrainz.lookup),
]


def resolve_isrcs(rows: list[dict]) -> None:
    """
    Fill missing ISRCs in-place by querying external providers.

    Each provider is tried in order. If the first provider finds the ISRC,
    the next one is skipped for that track.

    Args:
        rows: List of track dicts with at least 'track_name', 'artists',
              and 'isrc' keys. Modified in-place.
    """
    missing = [i for i, r in enumerate(rows) if not r.get("isrc")]
    if not missing:
        return

    logger.info("Resolving ISRCs for %d tracks...", len(missing))

    for provider_name, lookup_fn in _PROVIDERS:
        if not missing:
            break

        still_missing = []
        found = 0

        for i in missing:
            isrc = lookup_fn(rows[i]["track_name"], rows[i]["artists"])
            if isrc:
                rows[i]["isrc"] = isrc
                found += 1
            else:
                still_missing.append(i)

        logger.info("%s: resolved %d/%d", provider_name, found, len(missing))
        missing = still_missing

    if missing:
        logger.info(
            "%d track(s) still without ISRC (will use title+artist search)",
            len(missing),
        )


def resolve_track(track_name: str, artist_name: str) -> Optional[str]:
    """
    Resolve ISRC for a single track using available providers.

    Args:
        track_name: Song title.
        artist_name: Artist name.

    Returns:
        ISRC string if found, None otherwise.
    """
    for provider_name, lookup_fn in _PROVIDERS:
        isrc = lookup_fn(track_name, artist_name)
        if isrc:
            logger.info("  Matched ISRC via %s: %s", provider_name, isrc)
            return isrc
    return None
