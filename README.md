# SST — Spotify Song Tracker

A CLI tool that downloads audio from your Spotify playlists (or Liked Songs) via YouTube Music. Also tracks songs that get silently removed from your library between runs.

For the backstory, see [`WHY.md`](WHY.md).

## Prerequisites

- Python 3.10+
- [FFmpeg](https://ffmpeg.org/) installed and on your PATH
- A [Spotify Developer App](https://developer.spotify.com/dashboard) for API credentials

## Setup

```bash
git clone <repo-url> && cd SST
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in your Spotify credentials:

```env
SPOTIPY_CLIENT_ID=your_client_id
SPOTIPY_CLIENT_SECRET=your_client_secret
SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

## Usage

```bash
python -m sst                                             # Liked Songs
python -m sst -u "https://open.spotify.com/playlist/..."  # specific playlist
python -m sst -f flac -q 320                              # FLAC at 320kbps
python -m sst --skip-isrc                                 # skip ISRC fallback
```

| Flag | Default | Description |
|------|---------|-------------|
| `-u, --url` | `liked` | Spotify playlist URL or `liked` |
| `-o, --output` | `downloads` | Output directory |
| `-f, --format` | `mp3` | Audio format (mp3/flac/wav/aac/opus/m4a) |
| `-q, --quality` | `192` | Bitrate in kbps |
| `--skip-isrc` | off | Skip ISRC fallback resolution |

## How it works

1. Fetches track metadata from Spotify
2. Searches YouTube Music for each track (title+artist, with ISRC fallback via Deezer/MusicBrainz)
3. Downloads audio with yt-dlp and converts with FFmpeg
4. Compares against the previous run's state to detect deleted songs
5. Moves backed-up files of deleted songs to `disappeared/` and logs them in `missing_songs_diary.json`

## Project structure

```
sst/
  __main__.py      # entry point
  main.py          # CLI args, orchestration, state persistence
  playlist.py      # Spotify API integration
  find_track.py    # YouTube Music search with fuzzy matching
  download.py      # yt-dlp + FFmpeg download pipeline
  diary.py         # deleted song detection, backup, diary log
  isrc/
    __init__.py    # provider chain orchestrator
    deezer.py      # Deezer ISRC lookup
    musicbrainz.py # MusicBrainz ISRC lookup (1 req/sec)
```

## Roadmap

- [x] Download audio from Spotify playlists via YouTube Music
- [x] ISRC fallback resolution (Deezer / MusicBrainz)
- [x] Detect deleted songs between runs and keep a diary
- [ ] Missing songs diary viewer 
- [ ] Automatic Google Drive upload (rclone)
- [ ] Scheduled runs via GitHub Actions
- [ ] Multi-playlist support in a single run
- [ ] Deletion alerts (Telegram)

## Contributing

Contributions are welcome. You can pick up anything from the roadmap above or bring your own ideas. Open a PR and we'll go from there.

## License

[MIT](LICENSE)
