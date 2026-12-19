from ytmusicapi import YTMusic
import pandas as pd

yt = YTMusic("browser.json")


def migrate_to_yt_music(playlist_name, song_list):
    print(f"--- Creating YouTube Playlist: {playlist_name} ---")
    
    # 1. Create the Playlist
    playlist_id = yt.create_playlist(playlist_name, "Date with A")
    
    video_ids = []
    for _, song in song_list.iterrows():
        query = f"{song['Track Name']} {song['Artist Name(s)']}"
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
    songs = pd.read_csv("songs.csv")
    migrate_to_yt_music("Romantic Playlist", songs)