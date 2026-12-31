"""Mix mode: hand the chosen downloads to mover_mix, which puts them in the library its own way (name, original
date, cover, 16 bit / 44.1 kHz, playlists). mover_mix deletes the file it replaces, so a copy goes to the Trash
first, and so do the versions not chosen. DJ Hub itself never writes in the library."""
import shutil
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

from ..config import get_config
from ..core import downloads as dl
from ..core import library as lib
from ..core import tags
from ..db import session_scope
from ..integrations import mover_mix
from ..jobs import handler
from ..models import Batch, Decision, now
from . import downloads, library
from .genres import genre_folders


def clean_targets(targets):
    """{song key: {"replace": library path} or {"folder": genre folder[, "dj": bool]}}, or ValueError."""
    out = {}
    for key, target in (targets if isinstance(targets, dict) else {}).items():
        chosen = {k: target[k] for k in ("replace", "folder")
                  if isinstance(target, dict) and isinstance(target.get(k), str) and target[k]}
        if len(chosen) != 1:
            raise ValueError("Choose a song to replace or a folder for every kept download")
        if "folder" in chosen and isinstance(target.get("dj"), bool):
            chosen["dj"] = target["dj"]
        out[key] = chosen
    return out


def _versions_on_disk(song):
    """The song's versions still in the download folder, exactly as they were reviewed."""
    out = []
    for version in song["versions"]:
        path = Path(version["path"])
        if not path.is_file():
            continue
        stat = path.stat()
        if [stat.st_size, str(stat.st_mtime_ns)] != [version["size"], str(version["mtime_ns"])]:
            raise ValueError(f"{path.name} changed since the review: review the downloads again")
        out.append(version)
    return out


def _to_trash(trash, path):
    trash.mkdir(parents=True, exist_ok=True)
    target, n = trash / path.name, 1
    while target.exists():
        n += 1
        target = trash / f"{path.stem} ({n}){path.suffix}"
    shutil.move(path, target)


@contextmanager
def _working_copy(path):
    """A copy to write tags on, in a hidden folder next to the download (which mover_mix can read). The download
    stays as it was reviewed, so a failed song can be tried again."""
    folder = path.parent / f".djhub-{lib.stamp()}"
    folder.mkdir()
    try:
        yield Path(shutil.copy2(path, folder / path.name))
    finally:
        shutil.rmtree(folder)


def _place(song, version, target, trash):
    """Send one kept download to the library. Returns (what happened, mover_mix's messages: the last one
    is the new path relative to the library)."""
    root, new = get_config().root, Path(version["path"])
    if "replace" in target:
        rel = target["replace"]
        if rel not in song["in_library"]:
            raise ValueError(f"{rel} is not a library copy of this song")
        old = root / rel
        if not old.is_file():
            raise ValueError(f"no longer in the library: {rel}")
        backup = trash / "replaced" / rel
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old, backup)
        with _working_copy(new) as copy:
            if old.suffix.lower() == ".flac":
                tags.adopt_tags(copy, old)
            return "Replaced", mover_mix.replace(rel, copy)
    if target["folder"] not in genre_folders():
        raise ValueError(f"no such folder: {target['folder']}")
    artist, title = dl.inbox_name(song, version)
    with _working_copy(new) as copy:
        tags.fill_flac_tags(copy, {"artist": artist, "title": title}, dl.missing_info(song, version))
        return "Added", mover_mix.add(copy, target["folder"], target.get("dj"))


@handler("place_downloads")
def run_place(ctx):
    """params: {"targets": {song key: {"replace": path} | {"folder": name[, "dj": bool]}}}. Runs the pending decisions: the kept
    version of each targeted song goes to the library; its other versions, and every version of a rejected
    song, go to the Trash. A song that fails stays in Downloads as it was."""
    cfg = get_config()
    if not cfg.mix:
        raise ValueError("Set MOVER_MIX_URL to place downloads with mover_mix")
    targets = ctx.params.get("targets") or {}
    with session_scope() as s:
        review = downloads.latest_review(s)
        songs = review.payload["songs"] if review else []
        pending = {d.song_key: (d.choice, d.keep_path) for d in s.scalars(select(Decision).where(
            Decision.applied_batch_id.is_(None), Decision.choice.in_(("keep", "reject")))).all()}
    todo = [song for song in songs if song["id"] in pending
            and (pending[song["id"]][0] == "reject" or song["id"] in targets)]
    trash = cfg.trash / f"djhub-{lib.stamp()}"
    placed, problems = 0, []
    try:
        for n, song in enumerate(todo):
            ctx.check()
            ctx.progress(n, len(todo), song["song"])
            choice, keep = pending[song["id"]]
            try:
                versions = _versions_on_disk(song)
                label = "Rejected"
                if choice == "keep":
                    version = next((v for v in versions if v["path"] == keep), None)
                    if version is None:
                        raise ValueError("the chosen file is gone: review the downloads again")
                    label, (*notes, new_rel) = _place(song, version, targets[song["id"]], trash)
                    label = f"{label} {new_rel}"
                    for note in notes:
                        ctx.log(note)
                    placed += 1
            except (ValueError, OSError, mover_mix.MoverMixError, tags.TagError) as error:
                problems.append(f"{song['song']}: {error}")
                ctx.log(problems[-1])
                continue
            with session_scope() as s:   # recorded first: from here on the song is in the library
                batch = Batch(kind="place", status="applied", applied_at=now(), plan=lib.Plan("place").to_dict(),
                              label=label if choice == "keep" else f"Rejected every version of {song['song']}",
                              request={"trash": str(trash)})
                s.add(batch)
                s.flush()
                s.get(Decision, song["id"]).applied_batch_id = batch.id
            for version in versions:
                _to_trash(trash / "rejected" if version["path"] != keep else trash / "used", Path(version["path"]))
            ctx.log(label)
    finally:
        with session_scope() as s:
            library.sync_library(s)
    message = f"{placed} song(s) placed in the library, {len(todo) - placed - len(problems)} rejected"
    if problems:
        message += f". Not done: {'; '.join(problems)}"
    return {"message": message, "placed": placed, "problems": problems, "trash": str(trash)}
