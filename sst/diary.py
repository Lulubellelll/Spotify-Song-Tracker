"""
Missing songs diary.

Detects tracks that disappeared between playlist runs, determines the
reason (removed, restricted, deleted), backs up downloaded files to
a `disappeared/` directory, and maintains a JSON diary.
"""

import json
import logging
import os
from pathlib import Path

from .download import sanitize_filename
from .playlist import check_track_status

logger = logging.getLogger(__name__)

_REASON_LABELS = {
    "removed_from_playlist": "Removed from playlist",
    "platform_restricted": "Restricted on platform",
    "deleted_from_platform": "Deleted from platform",
    "unknown": "Unknown reason",
}


def process_missing_songs(
    previous_state: dict,
    current_state: dict,
    out_dir: Path,
    now: str,
) -> None:
    """
    Detect and handle songs that disappeared from the playlist.

    Compares previous_state with current_state. For each track that is
    no longer present:
      1. Queries Spotify to determine the reason (removed / restricted / deleted).
      2. Moves the downloaded file (if any) to a ``disappeared/`` directory.
      3. Appends an entry to ``missing_songs_diary.json``.
      4. Writes a GitHub Step Summary (if ``GITHUB_STEP_SUMMARY`` env var is set).
      5. Logs a summary to the console.

    Does nothing if no tracks are missing.

    Args:
        previous_state: Track state dict from the previous run, keyed by
                        Spotify track ID.
        current_state:  Track state dict from the current run.
        out_dir:        Directory where downloaded audio files are stored.
        now:            ISO-formatted timestamp for the current run.
    """
    missing = []  # list of (track_id, info) tuples
    for tid, info in previous_state.items():
        if tid not in current_state:
            missing.append((tid, info))

    if not missing:
        return

    # Resolve deletion reason for each missing track
    reasons = {}
    for tid, t in missing:
        if "|" in tid:
            reasons[tid] = "unknown"
        else:
            logger.info(f"Checking Spotify status for: {t.get('track_name', tid)}")
            reasons[tid] = check_track_status(tid)

    # GitHub Step Summary (markdown)
    msg = "### Missing Songs Detected\n\nThe following songs were in the previous run but are missing from the current playlist:\n"
    for tid, t in missing:
        label = _REASON_LABELS.get(reasons[tid], "Unknown")
        msg += f"- **{t.get('track_name', 'Unknown')}** by {t.get('artists', 'Unknown')} — _{label}_\n"

    step_summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary_file:
        try:
            with open(step_summary_file, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception as e:
            logger.warning(f"Could not write to GITHUB_STEP_SUMMARY: {e}")

    # JSON diary — append rich entries
    diary_file = Path("missing_songs_diary.json")
    diary = []
    if diary_file.exists():
        try:
            with open(diary_file, "r", encoding="utf-8") as f:
                diary = json.load(f)
        except Exception:
            diary = []

    disappeared_dir = Path("disappeared")
    disappeared_dir.mkdir(parents=True, exist_ok=True)

    for tid, t in missing:
        track_name = t.get("track_name", "Unknown")
        artists = t.get("artists", "Unknown")
        safe_base = f"{sanitize_filename(track_name)} - {sanitize_filename(artists)}"
        backup_files = list(out_dir.glob(f"*-{safe_base}.*"))
        if not backup_files:
            backup_files = list(out_dir.glob(f"{safe_base}.*"))

        backup_filename = ""
        backed_up = False
        if backup_files:
            original_file = backup_files[0]
            new_filename = f"{safe_base}{original_file.suffix}"
            new_path = disappeared_dir / new_filename
            try:
                original_file.rename(new_path)
                backup_filename = new_filename
                backed_up = True
            except Exception as e:
                logger.warning(f"Could not move missing file to disappeared directory: {e}")
                backup_filename = original_file.name
                backed_up = True

        diary.append({
            "track_name": track_name,
            "artists": artists,
            "album": t.get("album", ""),
            "isrc": t.get("isrc", ""),
            "track_id": tid,
            "spotify_url": t.get("spotify_url", ""),
            "first_seen": t.get("first_seen", ""),
            "disappeared": now,
            "reason": reasons[tid],
            "backed_up": backed_up,
            "backup_file": backup_filename,
        })

    try:
        with open(diary_file, "w", encoding="utf-8") as f:
            json.dump(diary, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Could not write to missing songs diary: {e}")

    # Console output
    logger.info("")
    logger.info("=" * 40)
    logger.info("MISSING SONGS DETECTED")
    logger.info("=" * 40)
    logger.info("The following songs were in the previous run but are missing:")
    for tid, t in missing:
        safe_base = f"{sanitize_filename(t.get('track_name', ''))} - {sanitize_filename(t.get('artists', ''))}"
        backed_up = bool(list(disappeared_dir.glob(f"{safe_base}.*")) or list(out_dir.glob(f"*-{safe_base}.*")) or list(out_dir.glob(f"{safe_base}.*")))
        backed = "Backed up" if backed_up else "Not backed up"
        label = _REASON_LABELS.get(reasons[tid], "Unknown")
        logger.info(f"- {t.get('track_name', 'Unknown')} by {t.get('artists', 'Unknown')} [{backed}] [{label}]")
    logger.info("=" * 40)
