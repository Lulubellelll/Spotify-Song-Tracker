"""
Spotify playlist fetcher.

Retrieves track metadata from Spotify playlists or Liked Songs and
returns the data as a pandas DataFrame. Missing ISRCs are resolved
using external providers (Deezer, MusicBrainz).
"""

import re
import logging
import pandas as pd
import spotipy
from spotipy.oauth2 import SpotifyOAuth
import os
from dotenv import load_dotenv

from .isrc import resolve_isrcs

load_dotenv(".env")

logger = logging.getLogger(__name__)


def _get_spotify_client() -> spotipy.Spotify:
    """
    Create an authenticated Spotify client using OAuth.

    Reads ``SPOTIPY_CLIENT_ID``, ``SPOTIPY_CLIENT_SECRET``, and
    ``SPOTIPY_REDIRECT_URI`` from environment variables (loaded from ``.env``).
    On first run the user is prompted to authorize via browser.

    Returns:
        An authenticated ``spotipy.Spotify`` instance with playlist-read
        and library-read scopes.
    """
    return spotipy.Spotify(auth_manager=SpotifyOAuth(
        client_id=os.getenv("SPOTIPY_CLIENT_ID"),
        client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
        redirect_uri=os.getenv("SPOTIPY_REDIRECT_URI"),
        scope="playlist-read-private user-library-read",
    ))


def _extract_playlist_id(url_or_id: str) -> str:
    """
    Extract the playlist ID from a Spotify URL.

    Accepts full URLs like https://open.spotify.com/playlist/<id>?...
    or a bare playlist ID.
    """
    match = re.search(r"playlist/([a-zA-Z0-9]+)", url_or_id)
    return match.group(1) if match else url_or_id


def _fetch_liked_songs(sp: spotipy.Spotify) -> list[dict]:
    """
    Fetch all tracks from the user's Liked Songs library.

    Paginates through the full library in batches of 50 (Spotify API max)
    and parses each track into a flat dict via ``_parse_track``.

    Args:
        sp: Authenticated Spotify client.

    Returns:
        List of track dicts ready for DataFrame conversion.
    """
    rows, offset, limit = [], 0, 50

    while True:
        page = sp.current_user_saved_tracks(limit=limit, offset=offset)
        items = page.get("items", [])
        if not items:
            break

        for item in items:
            track = item.get("track")
            if track:
                rows.append(_parse_track(track))

        offset += limit
        if page.get("next") is None:
            break

    return rows


def _fetch_playlist(sp: spotipy.Spotify, playlist_id: str) -> list[dict]:
    """
    Fetch all tracks from a Spotify playlist by ID.

    Paginates through the playlist in batches of 100 using the Spotify
    private ``_get`` endpoint (supports ``additional_types``).

    Args:
        sp:          Authenticated Spotify client.
        playlist_id: Spotify playlist ID (not full URL).

    Returns:
        List of track dicts ready for DataFrame conversion.
    """
    rows, offset, limit = [], 0, 100

    while True:
        page = sp._get(
            f"playlists/{playlist_id}/items",
            limit=limit,
            offset=offset,
            additional_types="track",
        )
        items = page.get("items", [])
        if not items:
            break

        for item in items:
            track = item.get("track") or item.get("item")
            if track:
                rows.append(_parse_track(track))

        offset += limit
        if page.get("next") is None:
            break

    return rows


def _parse_track(track: dict) -> dict:
    """
    Extract relevant fields from a raw Spotify track object.

    Args:
        track: Raw track dict from the Spotify API response.

    Returns:
        Flat dict with keys: ``track_name``, ``artists`` (comma-separated),
        ``album``, ``isrc`` (always None — resolved later), ``track_id``,
        and ``spotify_url``.
    """
    return {
        "track_name": track["name"],
        "artists": ", ".join(a["name"] for a in track["artists"]),
        "album": track["album"]["name"],
        "isrc": None,
        "track_id": track["id"],
        "spotify_url": track["external_urls"]["spotify"],
    }


def check_track_status(track_id: str) -> str:
    """
    Check whether a track still exists on Spotify.

    Used to determine why a song disappeared from a playlist:
    - It was simply removed from the playlist (track still on Spotify)
    - It was restricted (licensing / region lock)
    - It was deleted from the platform entirely

    Args:
        track_id: Spotify track ID.

    Returns:
        "removed_from_playlist"  — track exists and is playable.
        "platform_restricted"    — track exists but is not playable.
        "deleted_from_platform"  — track no longer exists on Spotify.
    """
    sp = _get_spotify_client()
    try:
        track = sp.track(track_id)
        if track.get("is_playable") is False:
            return "platform_restricted"
        return "removed_from_playlist"
    except spotipy.exceptions.SpotifyException as e:
        if e.http_status in (404, 400):
            return "deleted_from_platform"
        logger.warning(f"Spotify API error checking track {track_id}: {e}")
        return "unknown"
    except Exception as e:
        logger.warning(f"Could not check track status for {track_id}: {e}")
        return "unknown"


def get_playlist_tracks(playlist_input: str, resolve_isrc: bool = True) -> pd.DataFrame:
    """
    Fetch all tracks from a Spotify playlist or Liked Songs.

    Missing ISRCs are resolved using Deezer and MusicBrainz as fallbacks
    if resolve_isrc is True.

    Args:
        playlist_input: A Spotify playlist URL, playlist ID, or "liked"
                        for the user's Liked Songs.
        resolve_isrc: Whether to attempt resolving missing ISRC codes.

    Returns:
        DataFrame with columns: track_name, artists, album, isrc,
        track_id, spotify_url.
    """
    sp = _get_spotify_client()

    if playlist_input.strip().lower() == "liked":
        rows = _fetch_liked_songs(sp)
    else:
        playlist_id = _extract_playlist_id(playlist_input)
        rows = _fetch_playlist(sp, playlist_id)

    if resolve_isrc:
        resolve_isrcs(rows)

    return pd.DataFrame(rows)


"""if __name__ == "__main__":
    #df = get_playlist_tracks("liked")
    df.to_csv("playlist_tracks.csv", index=False, encoding="utf-8-sig")
    print(f"Saved {len(df)} tracks to playlist_tracks.csv")"""
