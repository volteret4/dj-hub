"""Soulseek through a running slskd (its HTTP API), instead of a login of our own: Soulseek allows one session
per account, so a second client with the same login would disconnect slskd. slskd also decides what is shared.

`fetch` has the same contract as `soulseek.fetch`. Only searches and transfers started here are cancelled or
cleared; the rest of slskd's history is left alone.
"""
import re
import shutil
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from ..config import get_config
from ..core.soulseek import Result
from .http_json import HttpError, call
from .soulseek import QUEUE_GRACE, SoulseekError

FOLDER = "djhub"        # inside slskd's download folder: one subfolder per file while it arrives
SEARCH_LIMIT = 60       # seconds; slskd ends a search 15 s after its last response
POLL = 2
COLLECT_GRACE = 30      # seconds slskd may take to move a finished file out of its incomplete folder


def _api(method, path, body=None):
    """A slskd call. It runs one search or enqueue request at a time and answers 429 meanwhile."""
    for attempt in range(20):
        try:
            return call(method, f"{get_config().slskd_url}/api/v0/{path}", body)
        except HttpError as error:
            if error.status == 0:
                raise SoulseekError(f"slskd does not answer: {error}") from None
            if error.status != 429 or attempt == 19:
                raise
            time.sleep(1)


def _search_text(query):
    """Plain words ('-word' would exclude results), plus the format so other files do not fill the answer."""
    return " ".join(re.sub(r"[\W_]+", " ", query).split() + [get_config().audio_format])


def _results(responses):
    return [Result(r["username"], f["filename"], f["size"], f.get("bitRate"), bool(r.get("hasFreeUploadSlot")),
                   r.get("queueLength") or 0, r.get("uploadSpeed") or 0)
            for r in responses for f in r.get("files") or []]


class _Transfer:
    """One chosen file, from the enqueue request to its place in the download folder."""

    def __init__(self, result, dest):
        self.result, self.dest = result, Path(dest)
        self.batch = str(uuid.uuid4())
        self.id = self.local_path = None
        self.bytes = self.speed = 0
        self.arrived = None          # when slskd first said it had finished
        self.state = "queued"        # queued | downloading | complete | failed | aborted

    @property
    def finished(self):
        return self.state in ("complete", "failed", "aborted")

    @property
    def _folder(self):
        return get_config().slskd_downloads / FOLDER / self.batch

    def start(self):
        try:
            answer = _api("POST", "transfers/downloads/batches", {
                "id": self.batch, "username": self.result.username,
                "files": [{"filename": self.result.path, "size": self.result.size}],
                "options": {"destination": f"{FOLDER}/{self.batch}"}})
        except HttpError:   # the peer went offline or refused: the song's other versions go on
            self.state = "failed"
            return
        transfers = ((answer or {}).get("batch") or {}).get("transfers") or []
        if transfers:
            self.id = transfers[0]["id"]
        else:
            self.state = "failed"

    @property
    def _url(self):
        return f"transfers/downloads/{quote(self.result.username, safe='')}/{self.id}"

    def update(self):
        if self.finished:
            return
        try:
            row = _api("GET", self._url)
        except HttpError:
            self.state = "failed"
            return
        state = row.get("state") or ""
        self.bytes, self.speed = row.get("bytesTransferred") or 0, round(row.get("averageSpeed") or 0)
        if "Succeeded" in state:
            self._collect()
        elif "Completed" in state:
            self.state = "failed"
        elif "InProgress" in state:
            self.state = "downloading"

    def _collect(self):
        """Move the finished file into our download folder. slskd may report success just before the file is there."""
        self.arrived = self.arrived or time.monotonic()
        found = [p for p in self._folder.rglob("*") if p.is_file()] if self._folder.is_dir() else []
        if len(found) != 1 or found[0].stat().st_size != self.result.size:
            self.state = "failed" if time.monotonic() - self.arrived > COLLECT_GRACE else "downloading"
            return
        self.dest.mkdir(parents=True, exist_ok=True)
        source, target, n = found[0], self.dest / found[0].name, 1
        while target.exists():
            n += 1
            target = self.dest / f"{source.stem} ({n}){source.suffix}"
        shutil.move(source, target)
        self.local_path, self.bytes, self.state = str(target), self.result.size, "complete"

    def abort(self):
        if not self.finished:
            self.state = "aborted"

    def clear(self):
        """Take the transfer out of slskd (cancelling it if needed) and remove its empty folder."""
        if self.id:
            try:
                _api("DELETE", f"{self._url}?remove=true")
            except (HttpError, SoulseekError):
                pass
        try:
            self._folder.rmdir()
        except OSError:
            pass

    def snapshot(self):
        r = self.result
        return {"username": r.username, "path": r.path, "size": r.size, "bytes": self.bytes, "speed": self.speed,
                "done": self.state == "complete", "local_path": self.local_path, "state": self.state}


def _search(queries, cancelled):
    """{query: [Result]}: slskd runs the searches side by side."""
    ids = {}
    try:
        for query in queries:
            ids[query] = str(uuid.uuid4())
            try:
                _api("POST", "searches", {"id": ids[query], "searchText": _search_text(query), "responseLimit": 250})
            except HttpError as error:
                raise SoulseekError(f"slskd could not search: {error}") from None
        deadline, waiting = time.monotonic() + SEARCH_LIMIT, set(queries)
        while waiting and time.monotonic() < deadline and not cancelled():
            time.sleep(POLL)
            waiting = {q for q in waiting if not _api("GET", f"searches/{ids[q]}")["isComplete"]}
        for query in waiting:
            _api("PUT", f"searches/{ids[query]}")   # stop it: the responses so far are stored
        if cancelled():
            return {q: [] for q in queries}
        return {q: _results(_api("GET", f"searches/{ids[q]}/responses") or []) for q in queries}
    except HttpError as error:
        raise SoulseekError(f"slskd search failed: {error}") from None
    finally:
        for search in ids.values():
            try:
                _api("DELETE", f"searches/{search}")
            except (HttpError, SoulseekError):
                pass


def fetch(queries, pick, dest, share=(), timeout=1800, echo=print, progress=lambda songs: None,
          cancelled=lambda: False, skipped=lambda: ()):
    """See `soulseek.fetch`. `share` is ignored: slskd has its own shares. FLAC files are several times the
    size of an MP3, so the time limit is longer."""
    if get_config().slskd_downloads is None:
        raise SoulseekError("SLSKD_DOWNLOADS is not set: it is slskd's download folder as this computer sees it")
    echo(f"Searching Soulseek (slskd) for {len(queries)} song(s)")
    found = _search(queries, cancelled)
    transfers = {}
    try:
        for query, results in found.items():
            chosen = [] if cancelled() or query in skipped() else pick(query, results)
            echo(f"{query}: {len(results)} files found, {len(chosen)} chosen")
            transfers[query] = [_Transfer(r, dest) for r in chosen]
            for transfer in transfers[query]:
                transfer.start()
        everything = [t for song in transfers.values() for t in song]
        snapshot = lambda: {q: {"found": len(found[q]), "files": [t.snapshot() for t in song]}
                            for q, song in transfers.items()}
        started = time.monotonic()
        while not cancelled() and not all(t.finished for t in everything):
            elapsed = time.monotonic() - started
            if elapsed > timeout:
                break
            for query, song in transfers.items():
                for transfer in song:
                    transfer.update()
                    if query in skipped() or (transfer.state == "queued" and elapsed > QUEUE_GRACE):
                        transfer.abort()
            progress(snapshot())
            time.sleep(POLL)
    finally:
        for song in transfers.values():
            for transfer in song:
                transfer.abort()
                transfer.clear()
    # Like soulseek.fetch: only finished files are reported.
    return {q: {**song, "files": [f for f in song["files"] if f["done"]]} for q, song in snapshot().items()}
