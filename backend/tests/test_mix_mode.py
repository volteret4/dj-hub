"""Mix mode: a FLAC folder tree owned by mover_mix, slskd for downloads and Mixxx playlists as sessions.
slskd and mover_mix are small local HTTP servers here, so the real clients run."""
import json
import shutil
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest
from mutagen.flac import FLAC

from app import config
from app.core import downloads as dl
from app.core import library as lib
from app.core.soulseek import Result, is_wanted

from .conftest import fake_audio, real_audio


def flac(path, seconds=2, frequency=440, **tags):
    real_audio(path, seconds=seconds, frequency=frequency)
    audio = FLAC(path)
    for key, value in tags.items():
        audio[key] = value
    audio.save()
    return path


@pytest.fixture
def serve():
    """serve(handler) runs `handler(method, path, body) -> (status, answer)` as an HTTP server; returns its URL."""
    servers = []

    def start(answer):
        class Handler(BaseHTTPRequestHandler):
            def _any(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                status, data = answer(self.command, self.path, body)
                raw = b"" if data is None else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_PUT = do_DELETE = _any

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"
    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def mix(env, monkeypatch):
    """An empty library in Mix mode."""
    shutil.rmtree(env.root)
    for folder in ("Techno/techno_acid", "Disco", ".mover_mix"):
        (env.root / folder).mkdir(parents=True)
    monkeypatch.setenv("MOVER_MIX_URL", "http://127.0.0.1:9")
    config.reload_config()
    yield env
    monkeypatch.undo()
    config.reload_config()


def sync():
    from app.db import session_scope
    from app.services import library
    with session_scope() as s:
        library.sync_library(s)


# --- Library -------------------------------------------------------------------------


def test_every_folder_is_a_genre_and_flac_tags_are_read(mix):
    flac(mix.root / "Techno" / "techno_acid" / "x.flac", artist=["A", "B"], title="Song")
    flac(mix.root / "Disco" / "y.flac", artist="C", title="Other")
    fake_audio(mix.root / ".mover_mix" / "hidden.flac")
    tracks = lib.scan(mix.root)
    assert [(t["kind"], t["folder"], t["artist"], t["title"]) for t in tracks] == [
        ("genre", "Disco", "C", "Other"), ("genre", "Techno/techno_acid", "A / B", "Song")]
    assert lib.genre_names(mix.root) == ["Disco", "Techno", "Techno/techno_acid"]


def test_dj_hub_never_changes_a_mix_library(mix):
    from app.db import session_scope
    from app.services import library
    for kind in ("apply", "remove", "rename", "tags", "intake", "undo"):
        with session_scope() as s, pytest.raises(library.BatchError, match="mover_mix manages this library"):
            library.preview(s, kind, {})


def test_sessions_are_the_visible_mixxx_playlists_in_order(mix, monkeypatch, client):
    one = flac(mix.root / "Disco" / "one.flac", artist="A", title="One")
    two = flac(mix.root / "Techno" / "two.flac", artist="B", title="Two", frequency=600)
    path = mix.tmp / "mixxx.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE Playlists (id INTEGER, name TEXT, hidden INTEGER);
        CREATE TABLE PlaylistTracks (playlist_id INTEGER, track_id INTEGER, position INTEGER);
        CREATE TABLE library (id INTEGER, location INTEGER);
        CREATE TABLE track_locations (id INTEGER, location TEXT);
        INSERT INTO Playlists VALUES (1, 'dark', 0), (2, 'history', 2), (3, 'empty', 0);
        INSERT INTO PlaylistTracks VALUES (1, 10, 2), (1, 20, 1), (2, 10, 1);
        INSERT INTO library VALUES (10, 100), (20, 200);""")
    db.executemany("INSERT INTO track_locations VALUES (?, ?)", [(100, str(one)), (200, str(two))])
    db.commit()
    db.close()
    monkeypatch.setenv("DJ_MIXXX_DB", str(path))
    config.reload_config()
    sync()
    assert [(s["name"], s["songs"]) for s in client.get("/api/sessions").json()] == [("dark", 2), ("empty", 0)]
    assert [(t["title"], t["genre"]) for t in client.get("/api/sessions/dark").json()["tracks"]] == [
        ("Two", "Techno"), ("One", "Disco")]
    tree = client.get("/api/library/tree").json()
    assert tree["read_only"] and {"kind": "session", "folder": "dark", "count": 2} in tree["folders"]
    assert len(client.get("/api/library/files?kind=session&folder=dark").json()) == 2
    assert client.get("/api/library/songs").json()[0]["sessions"] == ["dark"]


# --- Choosing versions -------------------------------------------------------------------


def test_only_flac_is_wanted_whatever_its_bitrate(mix):
    result = lambda name: Result("u", f"Music\\{name}", 1, None, True, 0, 1)
    assert is_wanted(result("Artist - Song.flac"), "Artist Song", 320)
    assert not is_wanted(result("Artist - Song.mp3"), "Artist Song", 320)
    assert dl.wrong_format_reason({"path": "x.flac", "codec": "flac"}) == ""
    assert "only FLAC files" in dl.wrong_format_reason({"path": "x.mp3", "codec": "mp3"})


@pytest.mark.parametrize("low, high, fake", [(66.8, 92.4, True), (47.8, 58.2, False), (30, 60, False), (None, 92, False)])
def test_fake_lossless_needs_a_steep_step_and_almost_nothing_on_top(low, high, fake):
    assert dl.fake_lossless({"codec": "flac", "hf_gap_16k_db": low, "hf_gap_19k_db": high}) is fake


def test_flagged_songs_skip_the_ones_already_replaced(mix, monkeypatch, client):
    song = fake_audio(mix.root / "Disco" / "a.flac")
    row = lambda rel, size: {"rel": rel, "artist": "A", "title": "T", "motivos": ["volumen bajo"], "datos": {"size": size}}
    report = mix.tmp / "report.json"
    report.write_text(json.dumps({"fecha": "today", "filas": [
        row("Disco/a.flac", song.stat().st_size), row("Disco/a.flac", 1), row("Disco/gone.flac", 5)]}))
    assert client.get("/api/upgrades").json() is None
    monkeypatch.setenv("DJ_QUALITY_REPORT", str(report))
    config.reload_config()
    assert client.get("/api/upgrades").json() == {"generated": "today", "songs": [
        {"rel_path": "Disco/a.flac", "artist": "A", "title": "T", "query": "A T", "reasons": ["volumen bajo"]}]}


# --- slskd -----------------------------------------------------------------------------


def slskd_server(folder, state):
    """Finishes the download of 'good', loses 'offline' and leaves 'slow' in the queue."""
    peers = ("good", "offline", "slow")

    def answer(method, path, body):
        state["calls"].append((method, path))
        part = unquote(path).split("?")[0].removeprefix("/api/v0/").split("/")
        if part[0] == "searches":
            if method == "POST":
                state["search"] = body
                state["posts"] = state.get("posts", 0) + 1
                return (429, "busy") if state["posts"] == 1 else (200, {})
            if part[-1] == "responses":
                return 200, [{"username": p, "hasFreeUploadSlot": True, "queueLength": 0, "uploadSpeed": 9,
                              "files": [{"filename": f"M\\{p}\\A - Song.flac", "size": 4}]} for p in peers]
            return 200, {"isComplete": True}
        if method == "POST":
            if body["username"] == "offline":
                return 404, "offline"
            if body["username"] == "good":
                target = folder / body["options"]["destination"]
                target.mkdir(parents=True)
                (target / "A - Song.flac").write_bytes(b"flac")
            return 201, {"batch": {"transfers": [{"id": f"id-{body['username']}"}]}}
        if method == "GET":
            return 200, {"state": "Completed, Succeeded" if part[2] == "good" else "Queued, Remotely"}
        return 204, None
    return answer


def test_slskd_downloads_the_chosen_files_and_cleans_up_after_itself(mix, monkeypatch, serve):
    from app.integrations import slskd
    folder, state = mix.tmp / "slskd", {"calls": []}
    folder.mkdir()
    monkeypatch.setenv("SLSKD_URL", serve(slskd_server(folder, state)))
    monkeypatch.setenv("SLSKD_DOWNLOADS", str(folder))
    config.reload_config()
    monkeypatch.setattr(slskd, "POLL", 0.02)
    monkeypatch.setattr(slskd, "QUEUE_GRACE", 0.1)
    fake_audio(mix.downloads / "A - Song.flac")   # the name is taken
    out = slskd.fetch(["A - Song"], lambda q, results: results, mix.downloads, echo=lambda m: None)
    files = out["A - Song"]["files"]
    assert out["A - Song"]["found"] == 3 and [f["username"] for f in files] == ["good"]
    assert files[0]["local_path"] == str(mix.downloads / "A - Song (2).flac")
    assert (mix.downloads / "A - Song (2).flac").read_bytes() == b"flac"
    assert state["search"]["searchText"] == "A Song flac"
    removed = [p for m, p in state["calls"] if m == "DELETE"]
    assert {p.split("/")[-1] for p in removed if "transfers" in p} == {"id-good?remove=true", "id-slow?remove=true"}
    assert any("searches" in p for p in removed)
    assert list((folder / "djhub").iterdir()) == []


def test_slskd_down_is_a_clear_error(mix, monkeypatch):
    from app.integrations import slskd
    monkeypatch.setenv("SLSKD_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SLSKD_DOWNLOADS", str(mix.tmp))
    config.reload_config()
    with pytest.raises(slskd.SoulseekError, match="does not answer"):
        slskd.fetch(["A"], lambda q, r: r, mix.downloads, echo=lambda m: None)


# --- Placing ----------------------------------------------------------------------------


def mover_server(root, state):
    """Like mover_mix: replacing deletes the old file and writes the new one under its own name."""
    def answer(method, path, body):
        if method == "GET":
            return 200, state["job"]
        state["sent"].append((path, body))
        source = body["path"]
        state["tags"] = dict(FLAC(source))
        if state.get("fail"):
            state["job"] = {"state": "error", "messages": [], "error": "disk full"}
            return 200, {"job": "1"}
        if path.endswith("sustituir"):
            (root / body["mix"]).unlink()
            rel = body["mix"]
        else:
            rel = f"{body['folder']}/new name.flac"
        shutil.copy2(source, root / rel)
        state["job"] = {"state": "done", "messages": ["ok", rel], "error": None}
        return 200, {"job": "1"}
    return answer


@pytest.fixture
def reviewed(mix, monkeypatch, serve, client):
    """A library song with two downloaded versions, reviewed; and the mover_mix state."""
    state = {"sent": []}
    monkeypatch.setenv("MOVER_MIX_URL", serve(mover_server(mix.root, state)))
    config.reload_config()
    old = flac(mix.root / "Disco" / "A - Song (1999 LP) [Label].flac", artist=["A", "B"], title="Song", date="1999",
               album="LP", organization="Label", replaygain_track_gain="-1 dB")
    flac(mix.downloads / "01.flac", seconds=3, artist="A / B", title="Song", album="Hits", replaygain_track_gain="-9 dB")
    flac(mix.downloads / "02.flac", seconds=4, frequency=700, artist="A / B", title="Song")
    from app.jobs import runner
    sync()
    runner.run_sync("review_downloads", echo=None)
    song, = client.get("/api/downloads").json()["songs"]
    return type("Reviewed", (), {"env": mix, "state": state, "old": old, "song": song, "client": client,
                                 "rel": "Disco/A - Song (1999 LP) [Label].flac"})


def place(reviewed, target, keep="01.flac"):
    from app.jobs import runner
    path = str((reviewed.env.downloads / keep).resolve())
    key = reviewed.song["id"]
    assert reviewed.client.put(f"/api/downloads/decisions/{key}", json={"choice": "keep", "keep_path": path}).status_code == 200
    job = runner.run_sync("place_downloads", {"targets": {key: target}}, echo=None)
    return reviewed.client.get(f"/api/jobs/{job}").json()


def test_replacing_keeps_the_old_details_and_a_backup(reviewed):
    assert reviewed.song["in_library"] == [reviewed.rel] and reviewed.song["suggested_folder"] == "Disco"
    before = reviewed.old.read_bytes()
    summary = place(reviewed, {"replace": [reviewed.rel]})["summary"]
    assert summary["placed"] == 1 and not summary["problems"]
    tags = reviewed.state["tags"]
    assert tags["artist"] == ["A", "B"] and tags["album"] == ["LP"] and tags["organization"] == ["Label"]
    assert tags["replaygain_track_gain"] == ["-9 dB"]   # loudness belongs to the new audio
    trash, = reviewed.env.trash.iterdir()
    assert (trash / "replaced" / reviewed.rel).read_bytes() == before
    assert (trash / "used" / "01.flac").exists() and (trash / "rejected" / "02.flac").exists()
    assert list(reviewed.env.downloads.iterdir()) == []
    assert reviewed.client.get("/api/downloads").json()["songs"] == []
    assert reviewed.client.get("/api/batches").json()[0]["label"] == f"Replaced {reviewed.rel}"


def test_every_chosen_copy_is_replaced(reviewed):
    from app.jobs import runner
    second = reviewed.env.root / "Techno" / reviewed.old.name
    shutil.copy2(reviewed.old, second)
    sync()
    runner.run_sync("review_downloads", echo=None)
    song, = reviewed.client.get("/api/downloads").json()["songs"]
    rels = [reviewed.rel, f"Techno/{second.name}"]
    assert song["in_library"] == rels
    summary = place(reviewed, {"replace": [rels[0], "Techno/gone.flac"]})["summary"]
    assert summary["placed"] == 0 and reviewed.state["sent"] == []   # nothing changes unless every copy is there
    assert place(reviewed, {"replace": rels})["summary"]["placed"] == 1
    assert [body["mix"] for _, body in reviewed.state["sent"]] == rels
    backups, = [d for d in reviewed.env.trash.iterdir() if (d / "replaced").exists()]
    assert all((backups / "replaced" / rel).is_file() for rel in rels)
    assert FLAC(second).info.length == FLAC(reviewed.old).info.length == 3


def test_the_chosen_place_is_remembered(reviewed):
    key = reviewed.song["id"]
    path = str((reviewed.env.downloads / "01.flac").resolve())
    choose = lambda target: reviewed.client.put(f"/api/downloads/targets/{key}", json={"target": target}).status_code
    saved = lambda: reviewed.client.get("/api/downloads").json()["songs"][0]["decision"]["target"]
    assert choose({"folder": "Disco"}) == 400   # nothing kept yet
    reviewed.client.put(f"/api/downloads/decisions/{key}", json={"choice": "keep", "keep_path": path})
    assert saved() is None
    assert choose({"folder": "Disco", "dj": True}) == 200 and saved() == {"folder": "Disco", "dj": True}
    assert choose({}) == 400
    assert choose({"replace": ["Disco/renamed since.flac"]}) == 200 and saved() is None
    assert choose(None) == 200 and saved() is None


def test_a_new_song_goes_to_the_chosen_folder(reviewed):
    assert place(reviewed, {"folder": "Techno/techno_acid"})["summary"]["placed"] == 1
    assert reviewed.state["sent"][0][1]["folder"] == "Techno/techno_acid"
    assert reviewed.old.exists() and (reviewed.env.root / "Techno/techno_acid/new name.flac").exists()


@pytest.mark.parametrize("extra, sent", [({"dj": True}, True), ({"dj": False}, False), ({}, None), ({"dj": "yes"}, None)])
def test_the_dj_answer_reaches_mover_mix(reviewed, extra, sent):
    from app.services.placement import clean_targets
    target = clean_targets({"k": {"folder": "Disco", **extra}})["k"]
    assert place(reviewed, target)["summary"]["placed"] == 1
    assert reviewed.state["sent"][0][1]["dj"] is sent


def test_a_failed_song_stays_as_it_was_and_can_be_tried_again(reviewed):
    reviewed.state["fail"] = True
    summary = place(reviewed, {"replace": [reviewed.rel]})["summary"]
    assert summary["placed"] == 0 and "disk full" in summary["problems"][0]
    assert sorted(p.name for p in reviewed.env.downloads.iterdir()) == ["01.flac", "02.flac"] and reviewed.old.exists()
    reviewed.state["fail"] = False
    assert place(reviewed, {"replace": [reviewed.rel]})["summary"]["placed"] == 1


@pytest.mark.parametrize("target", [{"replace": ["Disco/other.flac"]}, {"folder": "../out"}, {"folder": "Nope"}])
def test_unknown_targets_are_refused(reviewed, target):
    assert place(reviewed, target)["summary"]["placed"] == 0 and reviewed.state["sent"] == []


def test_every_kept_song_needs_one_target(client):
    for targets in ({"k": {}}, {"k": {"replace": ["a"], "folder": "b"}}, {"k": {"replace": []}}, {"k": None}):
        assert client.post("/api/jobs", json={"type": "place_downloads", "params": {"targets": targets}}).status_code == 400
