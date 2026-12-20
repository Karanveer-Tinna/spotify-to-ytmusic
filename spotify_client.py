import csv
import os
import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

import spotipy
from spotipy.oauth2 import SpotifyOAuth
from ytmusicapi import YTMusic

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file(env_path=None):
    path = Path(env_path) if env_path else BASE_DIR / ".env"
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
SPOTIPY_CLIENT_ID = os.getenv("SPOTIPY_CLIENT_ID")
SPOTIPY_CLIENT_SECRET = os.getenv("SPOTIPY_CLIENT_SECRET")
# Note: Use 127.0.0.1 instead of [::1] for better compatibility with Python's local server
SPOTIPY_REDIRECT_URI = os.getenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8000/callback")
SPOTIFY_PLAYLIST_URL = os.getenv("SPOTIFY_PLAYLIST_URL")
YTMUSIC_AUTH_FILE = os.getenv("YTMUSIC_AUTH_FILE", "browser.json")
NOT_FOUND_CSV = BASE_DIR / "not_found.csv"

SPOTIFY_SCOPE = "playlist-read-private playlist-read-collaborative"
MATCH_THRESHOLD = 0.55
ADD_BATCH_SIZE = 50

_TITLE_NOISE_RE = re.compile(
    r"(\s*[\(\[]\s*(?:from\b|feat\.?|ft\.?|remaster(?:ed)?\b|original\s+motion\s+picture).*?[\)\]])"
    r"|(\s*-\s*(?:from\b|remaster(?:ed)?\b|single\s+version\b).*)$",
    re.IGNORECASE,
)
_VERSION_TAGS = ("remix", "lofi", "lo fi", "slowed", "reverb", "karaoke", "cover", "instrumental", "live")
_NOT_FOUND_FIELDS = [
    "logged_at",
    "playlist_name",
    "track_name",
    "artists",
    "spotify_url",
    "reason",
    "best_candidate",
    "best_candidate_artists",
    "match_score",
    "duration_diff_sec",
]


def get_spotify_client():
    if not SPOTIPY_CLIENT_ID or not SPOTIPY_CLIENT_SECRET:
        raise RuntimeError(
            "Missing SPOTIPY_CLIENT_ID or SPOTIPY_CLIENT_SECRET. "
            "Set them in your environment or copy .env.example to .env."
        )
    return spotipy.Spotify(
        auth_manager=SpotifyOAuth(
            client_id=SPOTIPY_CLIENT_ID,
            client_secret=SPOTIPY_CLIENT_SECRET,
            redirect_uri=SPOTIPY_REDIRECT_URI,
            scope=SPOTIFY_SCOPE,
            open_browser=True,
        )
    )


def get_ytmusic_client(auth_file=None):
    target = Path(auth_file or YTMUSIC_AUTH_FILE)
    if not target.is_absolute() and not target.is_file():
        candidate = BASE_DIR / target
        if candidate.is_file():
            target = candidate
    if not target.is_file():
        raise FileNotFoundError(
            f"YouTube Music auth file not found: {target}. "
            "Follow README.md to create browser.json or set YTMUSIC_AUTH_FILE in .env."
        )
    return YTMusic(str(target))


def _playlist_total(playlist_obj):
    for key in ("items", "tracks"):
        section = playlist_obj.get(key)
        if isinstance(section, dict) and isinstance(section.get("total"), int):
            return section["total"]
    return None


def get_user_playlists(sp):
    """Fetch all playlists accessible to the logged-in user (handles pagination)."""
    playlists = []
    results = sp.current_user_playlists(limit=50)
    while results:
        for pl in results.get("items") or []:
            if not pl or not pl.get("id"):
                continue
            playlists.append({
                "id": pl["id"],
                "name": pl.get("name") or "(Untitled Playlist)",
                "total": _playlist_total(pl),
                "owner": (pl.get("owner") or {}).get("display_name") or "",
                "url": (pl.get("external_urls") or {}).get("spotify") or pl["id"],
            })
        if results.get("next"):
            results = sp.next(results)
        else:
            break
    return playlists


def _prompt_playlist_name(default_name):
    prompt = f"YouTube Music playlist name [{default_name}]: "
    entered = input(prompt).strip()
    return entered or default_name


def choose_playlist(sp, default_url=None):
    """Interactive picker for choosing a Spotify playlist to migrate."""
    playlists = []
    try:
        playlists = get_user_playlists(sp)
    except Exception as exc:
        print(f"Could not list your Spotify playlists automatically ({exc}).")

    print("\n--- Select a Spotify Playlist ---")
    if playlists:
        for idx, pl in enumerate(playlists, start=1):
            count_text = f"{pl['total']} items" if pl["total"] is not None else "? items"
            owner_text = f" - {pl['owner']}" if pl["owner"] else ""
            print(f" {idx:>2}. {pl['name']} ({count_text}{owner_text})")
    else:
        print(" (No playlists found in your library.)")

    if default_url:
        print("  0. Use SPOTIFY_PLAYLIST_URL from .env")
    print("  p. Paste a Spotify playlist URL or ID")
    print("  q. Quit")

    while True:
        choice = input("\nEnter your choice: ").strip().lower()
        if choice == "q":
            return None, None

        if choice == "0" and default_url:
            playlist_ref = default_url
            try:
                meta = sp.playlist(playlist_ref, fields="name")
                default_name = (meta or {}).get("name") or "Migrated Spotify Playlist"
            except Exception:
                default_name = "Migrated Spotify Playlist"
            return playlist_ref, _prompt_playlist_name(default_name)

        if choice == "p":
            playlist_ref = input("Paste Spotify playlist URL or ID: ").strip()
            if not playlist_ref:
                print("Please enter a valid URL or ID.")
                continue
            try:
                meta = sp.playlist(playlist_ref, fields="name")
                default_name = (meta or {}).get("name") or "Migrated Spotify Playlist"
            except Exception:
                default_name = "Migrated Spotify Playlist"
            return playlist_ref, _prompt_playlist_name(default_name)

        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(playlists):
                selected = playlists[idx - 1]
                return selected["id"], _prompt_playlist_name(selected["name"])

        print("Invalid choice. Enter a playlist number, 'p', or 'q'.")


def get_spotify_songs(sp, playlist_ref):
    """Fetch all tracks from a Spotify playlist with pagination and safe filtering."""
    print("\n--- Accessing Spotify ---")
    tracks = []
    skipped = []
    total_items = 0

    results = sp.playlist_items(
        playlist_ref,
        limit=50,
        additional_types=("track", "episode"),
    )
    while results:
        items = results.get("items") or []
        for item in items:
            total_items += 1
            if not item:
                skipped.append({
                    "name": "(Empty entry)",
                    "artists": [],
                    "spotify_url": "",
                    "reason": "unavailable_track",
                })
                continue

            # spotipy 2.26 uses /playlists/{id}/items; support both 'item' and legacy 'track'
            track = item.get("item") or item.get("track")
            if not track:
                skipped.append({
                    "name": "(Unavailable track)",
                    "artists": [],
                    "spotify_url": "",
                    "reason": "unavailable_track",
                })
                continue

            name = (track.get("name") or "").strip()
            artists = [
                a["name"].strip()
                for a in (track.get("artists") or [])
                if isinstance(a, dict) and a.get("name")
            ]
            spotify_url = (track.get("external_urls") or {}).get("spotify", "")

            if item.get("is_local") or track.get("is_local"):
                skipped.append({
                    "name": name or "(Local file)",
                    "artists": artists,
                    "spotify_url": spotify_url,
                    "reason": "local_track",
                })
                continue

            track_type = track.get("type")
            if track_type and track_type != "track":
                skipped.append({
                    "name": name or f"({track_type})",
                    "artists": artists,
                    "spotify_url": spotify_url,
                    "reason": f"non_track_{track_type}",
                })
                continue

            if not name:
                skipped.append({
                    "name": "(Untitled track)",
                    "artists": artists,
                    "spotify_url": spotify_url,
                    "reason": "missing_title",
                })
                continue

            duration_ms = track.get("duration_ms")
            duration_sec = round(duration_ms / 1000) if isinstance(duration_ms, (int, float)) and duration_ms > 0 else None

            tracks.append({
                "name": name,
                "artists": artists,
                "duration_sec": duration_sec,
                "spotify_url": spotify_url,
            })

        if results.get("next"):
            results = sp.next(results)
        else:
            break

    print(
        f"Retrieved {len(tracks)} track(s) "
        f"({len(skipped)} skipped out of {total_items} playlist item(s))."
    )
    return tracks, skipped, total_items


def _normalize_text(text):
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).casefold()
    # Replace punctuation/symbols with spaces while preserving combining marks (e.g. Hindi/Japanese)
    cleaned = "".join(
        " " if unicodedata.category(ch)[0] in ("P", "S") else ch
        for ch in text
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _clean_title(title):
    if not title:
        return ""
    stripped = _TITLE_NOISE_RE.sub("", title).strip()
    return stripped or title


def _parse_duration_sec(candidate):
    dur = candidate.get("duration_seconds")
    if isinstance(dur, (int, float)) and dur > 0:
        return int(round(dur))
    raw = candidate.get("duration")
    if isinstance(raw, str) and ":" in raw:
        parts = raw.strip().split(":")
        if all(p.isdigit() for p in parts):
            total = 0
            for p in parts:
                total = total * 60 + int(p)
            return total if total > 0 else None
    return None


def _candidate_artists(candidate):
    return [
        a["name"].strip()
        for a in (candidate.get("artists") or [])
        if isinstance(a, dict) and a.get("name")
    ]


def _artist_matches(left, right):
    nl = _normalize_text(left)
    nr = _normalize_text(right)
    if not nl or not nr:
        return False
    if nl == nr:
        return True
    if len(nl) >= 3 and len(nr) >= 3 and (nl in nr or nr in nl):
        return True
    return SequenceMatcher(None, nl, nr).ratio() >= 0.82


def _score_candidate(song, candidate):
    """Score a YouTube Music search result against a Spotify track (0.0 to 1.0)."""
    sp_title_full = _normalize_text(song["name"])
    sp_title_clean = _normalize_text(_clean_title(song["name"]))
    yt_title_raw = candidate.get("title") or ""
    yt_title_full = _normalize_text(yt_title_raw)
    yt_title_clean = _normalize_text(_clean_title(yt_title_raw))

    if not yt_title_full:
        return 0.0, 0.0, 0.0, None

    title_score = max(
        SequenceMatcher(None, sp_title_full, yt_title_full).ratio(),
        SequenceMatcher(None, sp_title_clean, yt_title_clean).ratio(),
    )
    if sp_title_clean and yt_title_clean and len(min(sp_title_clean, yt_title_clean, key=len)) >= 4:
        shorter, longer = sorted((sp_title_clean, yt_title_clean), key=len)
        if re.search(rf"(?<!\w){re.escape(shorter)}(?!\w)", longer):
            title_score = max(title_score, 0.88)

    sp_artists = song.get("artists") or []
    yt_artists = _candidate_artists(candidate)
    if not sp_artists:
        artist_score = 0.5
    elif not yt_artists:
        artist_score = 0.0
    else:
        matched_sp = sum(1 for sa in sp_artists if any(_artist_matches(sa, ya) for ya in yt_artists))
        matched_yt = sum(1 for ya in yt_artists if any(_artist_matches(sa, ya) for sa in sp_artists))
        artist_score = max(matched_yt / len(yt_artists), matched_sp / len(sp_artists))

    sp_dur = song.get("duration_sec")
    yt_dur = _parse_duration_sec(candidate)
    duration_diff = abs(sp_dur - yt_dur) if sp_dur and yt_dur else None
    if duration_diff is None:
        duration_score = 0.5
    elif duration_diff <= 5:
        duration_score = 1.0
    elif duration_diff <= 15:
        duration_score = 0.8
    elif duration_diff <= 30:
        duration_score = 0.4
    elif duration_diff <= 60:
        duration_score = 0.1
    else:
        duration_score = 0.0

    score = 0.55 * title_score + 0.35 * artist_score + 0.10 * duration_score

    # Penalize unexpected remix/lofi/karaoke/cover/live variants
    for tag in _VERSION_TAGS:
        in_yt = re.search(rf"(?<!\w){re.escape(tag)}(?!\w)", yt_title_full)
        in_sp = re.search(rf"(?<!\w){re.escape(tag)}(?!\w)", sp_title_full)
        if in_yt and not in_sp:
            score -= 0.25
            break

    # Penalize large duration mismatches (e.g. clips or extended mixes)
    if duration_diff is not None and duration_diff > 60:
        score -= 0.20

    score = max(0.0, min(1.0, score))
    return score, title_score, artist_score, duration_diff


def find_best_match(yt, song, threshold=MATCH_THRESHOLD):
    """Search YouTube Music for a Spotify track and pick the highest-scoring candidate."""
    artists = song.get("artists") or []
    queries = []
    primary_query = f"{song['name']} {' '.join(artists[:2])}".strip()
    queries.append(primary_query)

    cleaned_title = _clean_title(song["name"])
    if artists:
        fallback_query = f"{cleaned_title} {artists[0]}".strip()
        if fallback_query.casefold() != primary_query.casefold():
            queries.append(fallback_query)
    elif cleaned_title.casefold() != song["name"].casefold():
        queries.append(cleaned_title)

    best_candidate = None
    best_score = -1.0
    best_title_score = 0.0
    best_artist_score = 0.0
    best_duration_diff = None
    saw_results = False
    last_error = None

    for query in queries:
        try:
            results = yt.search(query, filter="songs", limit=5) or []
        except Exception as exc:
            last_error = exc
            continue

        for candidate in results:
            if not isinstance(candidate, dict) or not candidate.get("videoId"):
                continue
            saw_results = True
            score, title_score, artist_score, duration_diff = _score_candidate(song, candidate)
            if score > best_score:
                best_candidate = candidate
                best_score = score
                best_title_score = title_score
                best_artist_score = artist_score
                best_duration_diff = duration_diff

        if best_candidate and best_score >= 0.85:
            break

    if not saw_results:
        reason = f"search_error: {last_error}" if last_error else "no_results"
        return None, None, None, reason

    # Guard against matching a completely different artist unless title is nearly identical
    if artists and best_artist_score == 0.0 and best_title_score < 0.90:
        return best_candidate, best_score, best_duration_diff, "low_confidence"

    if best_score < threshold:
        return best_candidate, best_score, best_duration_diff, "low_confidence"

    return best_candidate, best_score, best_duration_diff, "matched"


def _make_log_row(playlist_name, song, reason, candidate=None, score=None, duration_diff=None):
    return {
        "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "playlist_name": playlist_name,
        "track_name": song.get("name", ""),
        "artists": ", ".join(song.get("artists") or []),
        "spotify_url": song.get("spotify_url", ""),
        "reason": reason,
        "best_candidate": (candidate or {}).get("title", ""),
        "best_candidate_artists": ", ".join(_candidate_artists(candidate)) if candidate else "",
        "match_score": f"{score:.2f}" if score is not None else "",
        "duration_diff_sec": "" if duration_diff is None else str(duration_diff),
    }


def log_not_found(rows, log_path=NOT_FOUND_CSV):
    if not rows:
        return
    path = Path(log_path)
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_NOT_FOUND_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerows(rows)


def migrate_to_yt_music(yt, playlist_name, songs, skipped=None, total_items=None, log_path=NOT_FOUND_CSV):
    skipped = skipped or []
    total_items = total_items if total_items is not None else len(songs) + len(skipped)

    print(f"\n--- Matching {len(songs)} track(s) for '{playlist_name}' ---")
    matched = []
    seen_video_ids = set()
    duplicates_skipped = 0
    not_found_rows = [
        _make_log_row(playlist_name, item, item.get("reason", "skipped"))
        for item in skipped
    ]

    for idx, song in enumerate(songs, start=1):
        label = f"{song['name']} - {', '.join(song['artists'])}" if song["artists"] else song["name"]
        print(f"[{idx}/{len(songs)}] Searching: {label}")

        candidate, score, duration_diff, status = find_best_match(yt, song)
        if status == "matched":
            video_id = candidate["videoId"]
            if video_id in seen_video_ids:
                duplicates_skipped += 1
                print(f"    ~ Duplicate match skipped ({candidate.get('title', video_id)})")
                continue
            seen_video_ids.add(video_id)
            cand_artists = ", ".join(_candidate_artists(candidate))
            print(f"    + Matched: {candidate.get('title', '')} - {cand_artists} (score {score:.2f})")
            matched.append({
                "video_id": video_id,
                "song": song,
                "candidate": candidate,
                "score": score,
                "duration_diff": duration_diff,
            })
        else:
            detail = ""
            if candidate and score is not None:
                cand_artists = ", ".join(_candidate_artists(candidate))
                detail = f" (best: '{candidate.get('title', '')}' - {cand_artists}, score {score:.2f})"
            print(f"    X Not added [{status}]{detail}")
            not_found_rows.append(
                _make_log_row(playlist_name, song, status, candidate, score, duration_diff)
            )

    playlist_id = None
    added_count = 0
    add_failed_count = 0

    if matched:
        print(f"\n--- Creating YouTube Music Playlist: {playlist_name} ---")
        created = yt.create_playlist(playlist_name, "Migrated from Spotify using Python")
        if not isinstance(created, str):
            raise RuntimeError(f"Failed to create YouTube Music playlist: {created}")
        playlist_id = created

        for start in range(0, len(matched), ADD_BATCH_SIZE):
            batch = matched[start:start + ADD_BATCH_SIZE]
            video_ids = [entry["video_id"] for entry in batch]
            try:
                response = yt.add_playlist_items(playlist_id, video_ids)
                if isinstance(response, dict) and response.get("status") not in (None, "STATUS_SUCCEEDED"):
                    raise RuntimeError(f"Unexpected status from YouTube Music: {response}")
                added_count += len(batch)
            except Exception as exc:
                add_failed_count += len(batch)
                print(f"    X Failed to add batch of {len(batch)} song(s): {exc}")
                for entry in batch:
                    not_found_rows.append(
                        _make_log_row(
                            playlist_name,
                            entry["song"],
                            f"add_failed: {exc}",
                            entry["candidate"],
                            entry["score"],
                            entry["duration_diff"],
                        )
                    )
    else:
        print("\nNo confident matches found; skipped creating an empty YouTube Music playlist.")

    if not_found_rows:
        log_not_found(not_found_rows, log_path=log_path)

    unmatched_count = len(songs) - len(matched) - duplicates_skipped
    print("\n=== Migration Summary ===")
    print(f"Playlist:            {playlist_name}")
    print(f"Total Spotify items: {total_items}")
    print(f"Added to YT Music:   {added_count}")
    print(f"Duplicates skipped:  {duplicates_skipped}")
    print(f"Skipped (Spotify):   {len(skipped)}")
    print(f"Not found/rejected:  {unmatched_count}")
    if add_failed_count:
        print(f"Failed to add:       {add_failed_count}")
    if playlist_id:
        print(f"YT Music URL:        https://music.youtube.com/playlist?list={playlist_id}")
    if not_found_rows:
        print(f"Unmatched log:       {log_path} ({len(not_found_rows)} row(s) appended)")

    return {
        "playlist_id": playlist_id,
        "playlist_name": playlist_name,
        "total_items": total_items,
        "added": added_count,
        "duplicates_skipped": duplicates_skipped,
        "skipped": len(skipped),
        "unmatched": unmatched_count,
        "add_failed": add_failed_count,
        "logged_rows": len(not_found_rows),
    }


def main():
    sp = get_spotify_client()
    playlist_ref, playlist_name = choose_playlist(sp, default_url=SPOTIFY_PLAYLIST_URL)
    if not playlist_ref:
        print("Cancelled.")
        return

    songs, skipped, total_items = get_spotify_songs(sp, playlist_ref)
    if not songs and not skipped:
        print("This Spotify playlist is empty.")
        return

    yt = get_ytmusic_client()
    migrate_to_yt_music(
        yt,
        playlist_name,
        songs,
        skipped=skipped,
        total_items=total_items,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelled by user.")
