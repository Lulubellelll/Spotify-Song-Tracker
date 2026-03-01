"""
YouTube Music track finder.

Searches YouTube Music for a track using a waterfall query strategy
(ISRC → ISRC+title → ISRC+title+artist → title+artist). Results are
verified with fuzzy title/artist matching to avoid false positives.
"""

import difflib
import re
import unicodedata
from typing import Optional

from ytmusicapi import YTMusic


_NOISE_PATTERNS = [
    r"\(.*?remaster.*?\)",
    r"\(.*?mono.*?\)",
    r"\(.*?stereo.*?\)",
    r"\(.*?live.*?\)",
    r"\(.*?radio edit.*?\)",
    r"\(.*?edit.*?\)",
    r"\(.*?version.*?\)",
    r"\(.*?audio.*?\)",
    r"\[.*?remaster.*?\]",
    r"\[.*?mono.*?\]",
    r"\[.*?stereo.*?\]",
    r"\[.*?live.*?\]",
    r"\[.*?radio edit.*?\]",
    r"\[.*?edit.*?\]",
    r"\[.*?version.*?\]",
    r"\[.*?audio.*?\]",
]

_FEAT_PATTERN = r"\b(feat\.?|ft\.?|featuring)\b.*$"


_ytm_instance: Optional[YTMusic] = None


def _get_ytmusic() -> YTMusic:
    """
    Return a cached YTMusic client (singleton).

    The client is created on first call and reused for all subsequent
    searches within the same process.
    """
    global _ytm_instance
    if _ytm_instance is None:
        _ytm_instance = YTMusic()
    return _ytm_instance


_OFFICIAL_VIDEO_PATTERNS = [
    r"\(.*?official audio.*?\)",
    r"\(.*?official video.*?\)",
    r"\(.*?official music video.*?\)",
    r"\(.*?lyric video.*?\)",
    r"\(.*?visualizer.*?\)",
    r"\[.*?official audio.*?\]",
    r"\[.*?official video.*?\]",
    r"\[.*?official music video.*?\]",
    r"\[.*?lyric video.*?\]",
    r"\[.*?visualizer.*?\]",
]


def _clean_text(s: Optional[str]) -> str:
    """
    Normalize text for matching.

    Cleans the input string by lowercasing, standardizing separators, and removing
    common noise patterns (e.g., 'remaster', 'live', 'feat.') to improve search
    matching consistency.
    """
    if not s:
        return ""
    # standardizing to ascii (handles unicode chars like 'Á' -> 'a', 'ş' -> 's')
    # .upper().lower() helps convert special casing like turkish 'ı' -> 'i' before normalization
    s = s.strip().upper().lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("utf-8")

    # unify separators
    s = s.replace("&", " and ")
    s = re.sub(r"[–—−]", "-", s)  # dash variants
    s = re.sub(r"\s+", " ", s)

    # remove feat. trailing part
    s = re.sub(_FEAT_PATTERN, "", s).strip()
    
    # remove " - outtake", "(outtake)", "[outtake]"
    s = re.sub(r"(\s-\s|[\(\[])outtake.*", "", s, flags=re.IGNORECASE).strip()

    # remove Official Audio/Video noise specifically (Solution 3)
    for p in _OFFICIAL_VIDEO_PATTERNS:
        s = re.sub(p, "", s).strip()

    # remove bracketed/parenthetical noise
    #for p in _NOISE_PATTERNS:
    #    s = re.sub(p, "", s).strip()

    # remove punctuation except spaces and hyphens
    s = re.sub(r"[^a-z0-9\s\-]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_match(s1: str, s2: str) -> bool:
    """
    Check if two pre-cleaned strings are considered a match.

    Tries three strategies in order:
      1. Exact equality.
      2. Substring containment (either direction).
      3. Fuzzy ratio above 0.8 (SequenceMatcher).

    Args:
        s1: First cleaned string.
        s2: Second cleaned string.

    Returns:
        True if any of the three strategies succeeds.
    """
    if not s1 or not s2:
        return False
    if s1 == s2:
        return True
    if s1 in s2 or s2 in s1:
        return True
    if difflib.SequenceMatcher(None, s1, s2).ratio() > 0.8:
        return True
    return False

def _check_artist_match(target_artist_str: str, result_artists: list) -> bool:
    """
    Check whether a YouTube Music result belongs to the right artist.

    Splits the comma-separated target artist string (e.g. "Artist A, Artist B")
    and the result's artist list, then checks every pair for a fuzzy match via
    ``_is_match``. A single matching pair is enough to return True.

    Args:
        target_artist_str: Comma-separated artist names from Spotify metadata.
        result_artists:    List of artist dicts from a YTMusic search result,
                           each expected to have a ``"name"`` key.

    Returns:
        True if at least one target artist matches a result artist.
    """
    if not target_artist_str or not result_artists or not isinstance(result_artists, list):
        return False

    # Split target artists by comma and clean each
    target_names = [_clean_text(name) for name in target_artist_str.split(',')]

    # Clean result artists names
    result_names = [_clean_text(a.get('name', '')) for a in result_artists if isinstance(a, dict)]
    
    # Check if any target artist matches any result artist
    for t_name in target_names:
        for r_name in result_names:
            if _is_match(t_name, r_name):
                return True
                
    return False


def _check_title_match(target_title: str, result_title: str) -> bool:
    """
    Check whether a YouTube Music result title matches the expected track name.

    Both strings are cleaned (``_clean_text``) before comparison so that
    differences in casing, unicode, feat. tags, or remaster labels don't
    cause false negatives.

    Args:
        target_title: Track name from Spotify metadata.
        result_title: Title from a YTMusic search result.

    Returns:
        True if the cleaned titles are considered a match.
    """
    t_clean = _clean_text(target_title)
    r_clean = _clean_text(result_title)
    return _is_match(t_clean, r_clean)


def get_youtube_url_and_name(isrc: str, name: str, artist) -> Optional[tuple[str, str]]:
    """
    Search YouTube Music for a track and return its URL.

    Query strategy depends on what metadata is available:
    - With ISRC: tries ISRC → ISRC+title → ISRC+title+artist → title+artist
    - Without ISRC (typical): only tries title+artist

    Since Spotify's Feb 2026 API changes removed external_ids for dev-mode
    apps, ISRC is usually empty on the first call. The caller (download_audio)
    handles ISRC resolution as a fallback if this search fails — see main.py.

    Each query is run against both "songs" and "videos" filters (20 results
    each). Results are verified by fuzzy-matching title and artist names.

    Args:
        isrc: ISRC code (often empty — Spotify no longer provides it).
        name: The name of the song.
        artist: Comma-separated list of artists.

    Returns:
        (youtube_url, "Title - Artist") tuple if found, None otherwise.
    """
    ytm = _get_ytmusic()

    queries = []

    clean_title = _clean_text(name)
    if isrc:
        queries.append(isrc)
        queries.append(f"{isrc} {clean_title}")
        if artist:
            queries.append(f"{isrc} {clean_title} {_clean_text(artist)}")

    if clean_title and artist:
        queries.append(f"{clean_title} {_clean_text(artist)}")

    seen_queries = set()

    for query in queries:
        if query in seen_queries:
            continue
        seen_queries.add(query)

        for search_filter in ["songs", "videos"]:
            results = ytm.search(query, filter=search_filter, limit=20)

            for result in results:
                if _check_title_match(name, result["title"]):
                    if artist:
                        if not _check_artist_match(artist, result.get("artists")):
                            continue
                    try:
                        video_id = result["videoId"]
                        artist_name = (result.get("artists") or [{}])[0].get("name", "Unknown")
                        return f"https://www.youtube.com/watch?v={video_id}", f"{result['title']} - {artist_name}"
                    except (KeyError, IndexError):
                        continue
                            
    return None

if __name__ == "__main__":
    #print(get_youtube_url_and_name("FR6V89800260", "Belle", "Patrick Fiori, Garou, Daniel Lavoie"))
    #print(get_youtube_url_and_name("BRPGD7400001", "Águas De Março"))
    #print(get_youtube_url_and_name("FR6V89800260", "Belle", "Patrick Fiori, Garou, Daniel Lavoie"))
    print(get_youtube_url_and_name("BRPGD7400001", "Águas De Março", "Antônio Carlos Jobim, Elis Regina"))
    #print(get_youtube_url_and_name("GBUQH1800018", "Africamerica", "Dodô Da Bahia & As Virgens De Porto Seguro"))
