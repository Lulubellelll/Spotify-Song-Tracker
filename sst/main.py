"""
CLI entry point and orchestration loop.

Parses command-line arguments, fetches playlist tracks from Spotify,
downloads each track via YouTube, tracks playlist state between runs
to detect silently deleted songs, and logs a summary.
"""

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from .diary import process_missing_songs
from .download import download_audio
from .playlist import get_playlist_tracks

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

DEFAULT_PLAYLIST_URL = "liked"
DEFAULT_OUT_DIR = "downloads"
DEFAULT_FORMAT = "mp3"
DEFAULT_QUALITY = "192"


def parse_args() -> argparse.Namespace:
    """
    Parse command-line arguments.

    Returns:
        Namespace with ``url``, ``output``, ``format``, ``quality``,
        and ``skip_isrc`` attributes.
    """
    parser = argparse.ArgumentParser(
        description="Download audio from a Spotify playlist via YouTube."
    )
    parser.add_argument(
        "-u", "--url",
        default=DEFAULT_PLAYLIST_URL,
        help="Spotify playlist URL (default: %(default)s)",
    )
    parser.add_argument(
        "-o", "--output",
        default=DEFAULT_OUT_DIR,
        help="Output directory for downloads (default: %(default)s)",
    )
    parser.add_argument(
        "-f", "--format",
        default=DEFAULT_FORMAT,
        choices=["mp3", "flac", "wav", "aac", "opus", "m4a"],
        help="Audio format/codec (default: %(default)s)",
    )
    parser.add_argument(
        "-q", "--quality",
        default=DEFAULT_QUALITY,
        help="Audio quality/bitrate in kbps (default: %(default)s)",
    )
    parser.add_argument(
        "--skip-isrc",
        action="store_true",
        help="Skip lazy ISRC resolution (only use Title+Artist if direct match fails)",
    )
    return parser.parse_args()


def load_state(filepath: Path) -> dict:
    """
    Load the previous playlist state from a JSON file.

    The state maps Spotify track IDs to metadata dicts and is used to
    detect songs that disappeared between runs.

    Args:
        filepath: Path to the JSON state file.

    Returns:
        The parsed state dict, or an empty dict if the file is missing
        or unreadable.
    """
    if filepath.exists():
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Could not load state: {e}")
    return {}


def save_state(filepath: Path, state: dict) -> None:
    """
    Persist the current playlist state to a JSON file.

    This state is read back on the next run by ``load_state`` so that
    newly missing tracks can be detected and logged.

    Args:
        filepath: Path to the JSON state file.
        state:    Track-ID-keyed dict of metadata to persist.
    """
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Could not save state: {e}")


def main():
    """
    Main execution flow of the script.
    
    This function parses arguments, fetches the playlist tracks, and compares
    them against the previously saved state to track missing or new songs.
    It iterates through each track to download the audio using its ISRC, falling
    back to its title and artist if necessary. Finally, it logs a summary of
    the operation and updates the state file.
    """
    args = parse_args()
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    stats = {
        "success_new": 0,
        "success_reused": 0,
        "failed": 0,
        "skipped": 0,
    }
    failures = []

    df = get_playlist_tracks(args.url, resolve_isrc=False)

    state_file = Path("playlist_state.json")
    previous_state = load_state(state_file)
    current_state = {}

    now = datetime.now().isoformat(timespec="seconds")

    for i, row in enumerate(df.itertuples(), start=1):
        track = row.track_name.strip() if isinstance(row.track_name, str) else ""
        artist = row.artists.strip() if isinstance(row.artists, str) else ""
        isrc = row.isrc.strip() if isinstance(row.isrc, str) else ""
        album = row.album.strip() if isinstance(row.album, str) else ""
        spotify_url = row.spotify_url.strip() if isinstance(row.spotify_url, str) else ""
        track_id = str(row.track_id).strip() if pd.notna(row.track_id) else f"{track}|{artist}"

        if track:
            current_state[track_id] = {
                "track_name": track,
                "artists": artist,
                "album": album,
                "isrc": isrc,
                "spotify_url": spotify_url,
                "first_seen": previous_state.get(track_id, {}).get("first_seen", now),
            }

        SongName = f"{track} {artist}".strip()
        log_prefix = f"[{i:04d}]"

        logger.info(f"{log_prefix} PROCESSING: {SongName}")

        if not track:
            stats["skipped"] += 1
            logger.info(f"{log_prefix} SKIP (Missing track name): {SongName}")
            continue

        try:
            is_new = download_audio(
                track=track,
                artist=artist,
                isrc=isrc,
                out_dir=out_dir,
                filename_prefix=f"{i:04d}",
                audio_format=args.format,
                audio_quality=args.quality,
                allow_fallback_isrc=not args.skip_isrc,
            )

            if is_new:
                stats["success_new"] += 1
                logger.info(f"{log_prefix} SUCCESS: Downloaded.")
            else:
                stats["success_reused"] += 1
                logger.info(f"{log_prefix} SUCCESS: Already existed.")

        except Exception as e:
            stats["failed"] += 1
            error_msg = f"{type(e).__name__}: {e}"
            failures.append(f"Row {i}: {SongName} -> {error_msg}")
            logger.error(f"{log_prefix} FAIL: {error_msg}")

    # Summary
    total = sum(stats.values())
    logger.info("")
    logger.info("=" * 30)
    logger.info("       DOWNLOAD SUMMARY       ")
    logger.info("=" * 30)
    logger.info(f"Total processed:        {total}")
    logger.info(f"Succeeded (new files):  {stats['success_new']}")
    logger.info(f"Succeeded (reused):     {stats['success_reused']}")
    logger.info(f"Failed:                 {stats['failed']}")
    logger.info(f"Skipped:                {stats['skipped']}")

    if failures:
        logger.info("")
        logger.info("Failures:")
        for fail in failures:
            logger.info(f"- {fail}")

    # Check for missing songs
    process_missing_songs(previous_state, current_state, out_dir, now)

    save_state(state_file, current_state)


if __name__ == "__main__":
    main()
