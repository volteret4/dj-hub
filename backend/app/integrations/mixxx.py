"""Mixxx playlists, read from its database. Never written: Mixxx may be open."""
import sqlite3


def playlists(db_path):
    """{playlist name: [absolute track paths, in order]}, without Mixxx's hidden ones (Auto DJ, history)."""
    if db_path is None or not db_path.is_file():
        return {}
    db = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        rows = db.execute("""
            SELECT p.name, l.location FROM Playlists p
            LEFT JOIN PlaylistTracks t ON t.playlist_id = p.id
            LEFT JOIN library i ON i.id = t.track_id
            LEFT JOIN track_locations l ON l.id = i.location
            WHERE p.hidden = 0 ORDER BY p.name COLLATE NOCASE, t.position""").fetchall()
    finally:
        db.close()
    out = {}
    for name, path in rows:
        songs = out.setdefault(name, [])
        if path:
            songs.append(path)
    return out
