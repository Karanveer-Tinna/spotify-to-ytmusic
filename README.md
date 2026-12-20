# Spotify to YouTube Music

Migrate Spotify playlists to YouTube Music directly using the Spotify Web API (with an interactive playlist picker) or from an exported CSV file.

## Features

- **Direct migration (`spotify_client.py`)**
  - Browser-based Spotify OAuth login (loads credentials from `.env`).
  - Interactive numbered **playlist picker** (or paste any playlist URL/ID, or use `SPOTIFY_PLAYLIST_URL` from `.env`).
  - Full **pagination** for both your playlist list and playlists with more than 50/100 songs.
  - **Safer track matching**: scores YouTube Music song candidates by title similarity, artist overlap, and duration closeness, and penalizes unexpected remix/lofi/karaoke/cover/live versions.
  - Skips local, unavailable, or non-track items safely instead of crashing.
  - Logs unmatched, low-confidence, skipped, and failed items to `not_found.csv` (UTF-8 with BOM so Excel displays Hindi/Japanese/special characters cleanly).
  - Prints a final **summary** with counts and a direct link to the new YouTube Music playlist.
- **CSV fallback (`ytmusic_playlist.py`)**
  - Reads an exported `songs.csv` (`Track Name` and `Artist Name(s)` columns) and creates a YouTube Music playlist using `browser.json`.

## Prerequisites

- Python 3.10+ (this repo's local venv `spotify/` uses Python 3.13)
- A **Spotify Developer** app ([Spotify Developer Dashboard](https://developer.spotify.com/dashboard))
  - Note: Under Spotify's Development/Personal Mode, the app owner and any test user (up to 5 allowlisted users) must have **Spotify Premium**.
- A **YouTube Music** authentication file (`browser.json`)

## Setup

### 1. Install dependencies

Using the existing virtual environment (PowerShell):

```powershell
.\spotify\Scripts\Activate.ps1
pip install -r requirements.txt
```

Or create a new virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Spotify credentials (`.env`)

Copy `.env.example` to `.env` and fill in your values:

```powershell
Copy-Item .env.example .env
```

In your Spotify Developer Dashboard app settings, add this exact Redirect URI:

```text
http://127.0.0.1:8000/callback
```

Environment variables supported in `.env`:

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `SPOTIPY_CLIENT_ID` | Yes (for `spotify_client.py`) | — | Your Spotify app Client ID |
| `SPOTIPY_CLIENT_SECRET` | Yes (for `spotify_client.py`) | — | Your Spotify app Client Secret |
| `SPOTIPY_REDIRECT_URI` | No | `http://127.0.0.1:8000/callback` | Must match your Spotify app settings |
| `SPOTIFY_PLAYLIST_URL` | No | — | Optional shortcut shown as option `0` in the picker |
| `YTMUSIC_AUTH_FILE` | No | `browser.json` | Path to your YouTube Music auth file |

### 3. Set up YouTube Music authentication (`browser.json`)

1. Open [music.youtube.com](https://music.youtube.com) in your browser while signed in.
2. Open DevTools (`F12`) → **Network** tab, filter for `/browse`, and click a `browse?` POST request.
3. Copy the request headers and generate `browser.json` using `ytmusicapi browser` (follow the [ytmusicapi browser setup docs](https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html)).
4. Save `browser.json` in the project root folder.

> Note: `ytmusic_auth.py` is an older 2-line stub referencing `oauth.json`. Current `ytmusicapi` versions require a Google Cloud project (`client_id`/`client_secret`) passed via `OAuthCredentials` to use `oauth.json`.

## Usage

### Option A: Direct Spotify → YouTube Music (recommended)

```powershell
python spotify_client.py
```

1. Your browser opens to authorize Spotify (`playlist-read-private playlist-read-collaborative`).
2. Choose a playlist number from the list, press `0` for `SPOTIFY_PLAYLIST_URL` (if set), press `p` to paste a URL/ID, or `q` to quit.
3. Press Enter to keep the Spotify playlist name on YouTube Music, or type a custom name.
4. Review the summary at the end. Any songs that were skipped, not found, or rejected as low-confidence are appended to `not_found.csv` with the reason and closest candidate so you can check them manually.

### Option B: Migrate from CSV (`ytmusic_playlist.py`)

Place your exported CSV at `songs.csv` (with `Track Name` and `Artist Name(s)` columns) and run:

```powershell
python ytmusic_playlist.py
```

## Security

Never commit or share your credentials, session cookies, token caches, or personal logs. These files are excluded by `.gitignore`:

- `.env` and `.env.*` (except `.env.example`)
- `browser.json`, `oauth.json`, `headers_auth.json`
- `.cache` and `.cache-*`
- `not_found.csv`
- `spotify/`, `.venv/`, `venv/`, `__pycache__/`

If you ever suspect a secret or session cookie was exposed, regenerate your Spotify Client Secret in the Developer Dashboard (then update `.env` and delete `.cache`), and sign out/refresh your YouTube Music browser session to recreate `browser.json`.

## Troubleshooting

- **Spotify prompts you to log in again after updating:** The requested scope now includes `playlist-read-collaborative` so collaborative playlists appear in the picker. Re-authorizing updates `.cache`.
- **Spotify `403 Forbidden`:** Confirm the logged-in account is allowlisted in your Spotify Developer Dashboard app (max 5 users) and has Spotify Premium.
- **YouTube Music auth/cookie errors:** `browser.json` cookies expire if you sign out or after session rotation; regenerate `browser.json` from a fresh `/browse` request.
- **Songs missing from the new playlist:** Open `not_found.csv` to see the exact `reason` (`no_results`, `low_confidence`, `local_track`, `unavailable_track`, `search_error`, or `add_failed`) along with the closest YouTube Music match and score.
