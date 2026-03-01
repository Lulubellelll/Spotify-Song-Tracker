"""
MusicBrainz ISRC provider.

Uses the MusicBrainz public API (no authentication required, only a
User-Agent header) to look up ISRC codes by recording title and artist.

Rate limit: 1 request per second per IP address.
"""

import logging
import time
import requests
from typing import Optional

logger = logging.getLogger(__name__)

_SEARCH_URL = "https://musicbrainz.org/ws/2/recording/"
_HEADERS = {"User-Agent": "SST/1.0 (spotify-to-storage)"}
_TIMEOUT = 10

# MusicBrainz enforces a 1 req/sec rate limit per IP.
_last_request_time: float = 0.0


def _rate_limit() -> None:
    """
    Enforce MusicBrainz's 1-request-per-second rate limit.

    Sleeps for the remaining fraction of a second if the previous
    request was made less than 1 second ago.
    """
    global _last_request_time
    elapsed = time.time() - _last_request_time
    if elapsed < 1.0:
        time.sleep(1.0 - elapsed)
    _last_request_time = time.time()


def lookup(track_name: str, artist_name: str) -> Optional[str]:
    """
    Search MusicBrainz for a recording and return its first ISRC.

    Args:
        track_name: Song title.
        artist_name: Artist name(s), comma-separated if multiple.

    Returns:
        ISRC string if found, None otherwise.
    """
    try:
        _rate_limit()

        # Use only the first artist for cleaner matching
        primary_artist = artist_name.split(",")[0].strip()
        query = f'recording:"{track_name}" AND artist:"{primary_artist}"'

        resp = requests.get(
            _SEARCH_URL,
            params={"query": query, "fmt": "json", "limit": 3},
            headers=_HEADERS,
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()

        for recording in data.get("recordings", []):
            isrcs = recording.get("isrcs", [])
            if isrcs:
                return isrcs[0]

        return None

    except Exception as exc:
        logger.debug("MusicBrainz lookup failed for '%s - %s': %s", track_name, artist_name, exc)
        return None
