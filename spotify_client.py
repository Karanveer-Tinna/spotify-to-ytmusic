import os
from pathlib import Path

import spotipy
from spotipy.oauth2 import SpotifyOAuth
from ytmusicapi import YTMusic


def _load_env_file(env_path=None):
    path = Path(env_path) if env_path else Path(__file__).resolve().parent / ".env"
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_env_file()

# --- CONFIGURATION ---
# Spotify Credentials (loaded from environment / .env)
SPOTIPY_CLIENT_ID = os.getenv("SPOTIPY_CLIENT_ID")
SPOTIPY_CLIENT_SECRET = os.getenv("SPOTIPY_CLIENT_SECRET")
# Note: Use 127.0.0.1 instead of [::1] for better compatibility with Python's local server
SPOTIPY_REDIRECT_URI = os.getenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8000/callback")

# Spotify Playlist Link
SPOTIFY_PLAYLIST_URL = os.getenv("SPOTIFY_PLAYLIST_URL")

# YouTube Music Setup
# This assumes you ran 'ytmusicapi oauth' and have browser.json in the same folder
yt = YTMusic("browser.json")

def get_spotify_songs(url):
    print("--- Accessing Spotify ---")
    if not SPOTIPY_CLIENT_ID or not SPOTIPY_CLIENT_SECRET:
        raise RuntimeError(
            "Missing SPOTIPY_CLIENT_ID or SPOTIPY_CLIENT_SECRET. "
            "Set them in your environment or copy .env.example to .env."
        )
    if not url:
        raise RuntimeError(
            "Missing SPOTIFY_PLAYLIST_URL. Set it in your environment or .env."
        )
    scope = "playlist-read-private"
    sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
        client_id=SPOTIPY_CLIENT_ID,
        client_secret=SPOTIPY_CLIENT_SECRET,
        redirect_uri=SPOTIPY_REDIRECT_URI,
        scope=scope,
        open_browser=True # This will automatically open your browser to log in
    ))

    results = sp.playlist_items(url)
    tracks = []
    
    for item in results['items']:
        track = item['track']
        tracks.append({
            'name': track['name'],
            'artist': track['artists'][0]['name']
        })
    
    print(f"Successfully retrieved {len(tracks)} songs from Spotify.")
    return tracks

def migrate_to_yt_music(playlist_name, song_list):
    print(f"--- Creating YouTube Playlist: {playlist_name} ---")
    
    # 1. Create the Playlist
    playlist_id = yt.create_playlist(playlist_name, "Migrated from Spotify using Python")
    
    video_ids = []
    for song in song_list:
        query = f"{song['name']} {song['artist']}"
        print(f"Searching for: {query}...")
        
        # 2. Search (filtering for 'songs' only to avoid music videos/live versions)
        search_results = yt.search(query, filter="songs")
        
        if search_results:
            video_ids.append(search_results[0]['videoId'])
        else:
            print(f"X Could not find {query} on YouTube Music.")

    # 3. Bulk add to playlist (more efficient than adding one by one)
    if video_ids:
        yt.add_playlist_items(playlist_id, video_ids)
        print(f"--- SUCCESS! {len(video_ids)} songs added to '{playlist_name}' ---")

if __name__ == "__main__":
    # Execution
    songs = get_spotify_songs(SPOTIFY_PLAYLIST_URL)
    migrate_to_yt_music("Miniplay #1", songs)