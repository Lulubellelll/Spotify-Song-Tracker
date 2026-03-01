"""
Audio download module.

Searches YouTube Music for a track and downloads it using yt-dlp + FFmpeg.
Handles two-phase search: title+artist first, ISRC fallback second.
"""

import logging
import re
from pathlib import Path
from typing import Optional

import yt_dlp

from .find_track import get_youtube_url_and_name
from .isrc import resolve_track

logger = logging.getLogger(__name__)

YDL_OPTS_TEMPLATE = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "retries": 5,
    "fragment_retries": 5,
    "sleep_interval": 1,
    "max_sleep_interval": 5,
    # postprocessors are set dynamically based on CLI args
    "http_headers": {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    },
}


def sanitize_filename(name: str) -> str:
    """
    Replace filesystem-unsafe characters with underscores.

    Removes ``\\ / * ? : " < > |`` so the resulting string is safe
    for use as a filename on Windows, macOS, and Linux.

    Args:
        name: Raw string (typically a track or artist name).

    Returns:
        Sanitized string safe for use in file paths.
    """
    return re.sub(r'[\\/*?:"<>|]', "_", name)


def download_audio(
    track: str,
    artist: str,
    isrc: str,
    out_dir: Path,
    filename_prefix: str,
    audio_format: str = "mp3",
    audio_quality: str = "192",
    allow_fallback_isrc: bool = True,
) -> bool:
    """
    Search for a track on YouTube and download the audio.

    Two-phase search strategy:
    1. Search YouTube Music by title+artist (ISRC is usually empty since
       Spotify's Feb 2026 API changes removed external_ids for dev-mode apps).
    2. If step 1 fails and allow_fallback_isrc is True, resolve the ISRC via
       Deezer/MusicBrainz, then retry the YouTube search with the ISRC.

    Download uses yt-dlp with FFmpeg post-processing. Tries the "android"
    player client first, falls back to "web" if that fails.

    Args:
        track: Track name.
        artist: Artist name.
        isrc: ISRC code (usually empty).
        out_dir: Directory to save the download.
        filename_prefix: Prefix for the output filename (e.g. "0001").
        audio_format: Audio format/codec.
        audio_quality: Audio quality/bitrate in kbps.
        allow_fallback_isrc: If True, resolve ISRC externally when search fails.

    Returns:
        True if a new file was downloaded, False if the file already existed.

    Raises:
        ValueError: If no YouTube match is found after all search attempts.
        Exception: If download fails after trying all player clients.
    """

    safe_track = sanitize_filename(track)
    safe_artist = sanitize_filename(artist) if artist else ""

    if safe_artist:
        base_name = f"{safe_track} - {safe_artist}"
    else:
        base_name = safe_track

    final_filename = f"{filename_prefix}-{base_name}.{audio_format}"
    final_path = out_dir / final_filename

    if final_path.exists():
        logger.info(f"  File already exists: {final_filename}")
        return False

    suffix_to_match = f"-{base_name}.{audio_format}"
    for p in out_dir.iterdir():
        if p.is_file() and p.name.endswith(suffix_to_match):
            prefix = p.name[:-len(suffix_to_match)]
            if prefix.isdigit():
                logger.info(f"  File already exists with different prefix ({p.name}). Renaming to {final_filename}...")
                p.rename(final_path)
                return False

    result = get_youtube_url_and_name(isrc=isrc, name=track, artist=artist)

    if not result and not isrc and allow_fallback_isrc:
        logger.info("  Search failed. Attempting to resolve ISRC...")
        new_isrc = resolve_track(track, artist)
        if new_isrc:
             result = get_youtube_url_and_name(isrc=new_isrc, name=track, artist=artist)

    if not result:
        raise ValueError(f"No match found for: {isrc} {track} {artist}")

    url, _ = result
    logger.info(f"Downloading URL: {url}")
    last_err: Optional[Exception] = None

    output_template = str(out_dir / f"{filename_prefix}-{base_name}.%(ext)s")

    for player_client in ("android", "web"):
        ydl_opts = YDL_OPTS_TEMPLATE.copy()
        ydl_opts["outtmpl"] = output_template
        ydl_opts["extractor_args"] = {"youtube": {"player_client": [player_client]}}
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": audio_format,
                "preferredquality": audio_quality,
            }
        ]

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            return True  # New file downloaded
        except Exception as e:
            last_err = e
            logger.warning(f"Download failed with client '{player_client}': {e}")
            continue

    if last_err:
        raise last_err
