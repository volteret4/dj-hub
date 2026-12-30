"""Paths and settings, read from environment variables.

DJ_TRACKS_ROOT  library root (default ~/Documents/DJ Tracks)
DJ_TRASH        where removed files go (default ~/.Trash on macOS, ~/.local/share/Trash/files on Linux)
DJ_SOURCES      download folders, ':'-separated (default Nicotine downloads and ~/Downloads)
DJ_REKORDBOX_DIR  Rekordbox export logs, read only (default ~/Documents/rekordbox)
DJ_HUB_DB       SQLite file (default data/dj-hub.db inside the project, git-ignored)
MOVER_MIX_URL   mover_mix API. Setting it turns on "Mix mode": the library is a FLAC folder tree (every folder is
                a genre) that only mover_mix changes; DJ Hub compares downloads and hands it the chosen file
MOVER_MIX_TOKEN mover_mix token (sent in the X-Token header)
SLSKD_URL       slskd API: Soulseek searches and downloads go through it instead of a login of our own
SLSKD_DOWNLOADS slskd's download folder, as this computer sees it
DJ_MIXXX_DB     Mixxx database (read only): its playlists are the sessions in Mix mode
DJ_QUALITY_REPORT  JSON report of library songs that need a better version (mover_mix's quality review)
DJ_HUB_HOSTS    extra host names the app answers to, ','-separated (behind an authenticating reverse proxy)
DJ_HUB_FRONTEND where to send the browser after the Spotify login (default http://127.0.0.1:8000)
"""
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_TRASH = "~/.Trash" if sys.platform == "darwin" else "~/.local/share/Trash/files"
DEFAULT_SOURCES = "~/.local/share/nicotine/downloads:~/Downloads"
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "dj-hub.db"   # <project>/data/dj-hub.db


def _path(value):
    return Path(value).expanduser()


def _optional_path(name):
    value = os.environ.get(name, "").strip()
    return _path(value) if value else None


def _url(name):
    return os.environ.get(name, "").strip().rstrip("/")


@dataclass
class Config:
    root: Path = field(default_factory=lambda: _path(os.environ.get("DJ_TRACKS_ROOT", "~/Documents/DJ Tracks")))
    trash: Path = field(default_factory=lambda: _path(os.environ.get("DJ_TRASH", DEFAULT_TRASH)))
    sources: list = field(default_factory=lambda: [
        _path(p) for p in os.environ.get("DJ_SOURCES", DEFAULT_SOURCES).split(":") if p])
    rekordbox_dir: Path = field(default_factory=lambda: _path(os.environ.get("DJ_REKORDBOX_DIR", "~/Documents/rekordbox")))
    db_path: Path = field(default_factory=lambda: _path(os.environ.get("DJ_HUB_DB", str(DEFAULT_DB))))
    frontend_url: str = field(default_factory=lambda: os.environ.get("DJ_HUB_FRONTEND", "http://127.0.0.1:8000"))
    mover_mix_url: str = field(default_factory=lambda: _url("MOVER_MIX_URL"))
    mover_mix_token: str = field(default_factory=lambda: os.environ.get("MOVER_MIX_TOKEN", "").strip(), repr=False)
    slskd_url: str = field(default_factory=lambda: _url("SLSKD_URL"))
    slskd_downloads: Path | None = field(default_factory=lambda: _optional_path("SLSKD_DOWNLOADS"))
    mixxx_db: Path | None = field(default_factory=lambda: _optional_path("DJ_MIXXX_DB"))
    quality_report: Path | None = field(default_factory=lambda: _optional_path("DJ_QUALITY_REPORT"))
    hosts: list = field(default_factory=lambda: [
        h.strip().lower() for h in os.environ.get("DJ_HUB_HOSTS", "").split(",") if h.strip()])
    workers: int = field(default_factory=lambda: max(1, min(4, (os.cpu_count() or 2) // 2)))

    @property
    def mix(self):
        """Mix mode: mover_mix owns the library (see MOVER_MIX_URL above)."""
        return bool(self.mover_mix_url)

    @property
    def audio_format(self):
        """The one format accepted as a download."""
        return "flac" if self.mix else "mp3"


_config = None


def get_config():
    global _config
    if _config is None:
        _config = Config()
    return _config


def reload_config():
    """Re-read the environment (used by tests)."""
    global _config
    _config = Config()
    return _config
