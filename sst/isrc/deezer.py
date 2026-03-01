"""
Deezer ISRC provider.

Uses Deezer's free public API (no authentication required) to look up
ISRC codes by track name and artist.
"""

import logging
import requests
from typing import Optional

logger = logging.getLogger(__name__)

_SEARCH_URL = "https://api.deezer.com/search/track"
_TRACK_URL = "https://api.deezer.com/track/{track_id}"
_TIMEOUT = 10


def lookup(track_name: str, artist_name: str) -> Optional[str]:
    """
    Search Deezer for a track and return its ISRC.

    Uses a structured query with track: and artist: filters for
    accurate matching.

    Args:
        track_name: Song title.
        artist_name: Artist name(s), comma-separated if multiple.

    Returns:
        ISRC string if found, None otherwise.
    """
    try:
        query = f'track:"{track_name}" artist:"{artist_name}"'
        resp = requests.get(
            _SEARCH_URL,
            params={"q": query, "limit": 1},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()

        results = data.get("data")
        if not results:
            return None

        track_id = results[0]["id"]
        detail = requests.get(
            _TRACK_URL.format(track_id=track_id),
            timeout=_TIMEOUT,
        )
        detail.raise_for_status()
        return detail.json().get("isrc")

    except Exception as exc:
        logger.debug("Deezer lookup failed for '%s - %s': %s", track_name, artist_name, exc)
        return None
