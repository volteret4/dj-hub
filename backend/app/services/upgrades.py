"""Library songs that need a better version, read from mover_mix's quality review (cut or broken files, fake
FLACs, songs much quieter than their folder). DJ Hub only reads the report."""
import json

from ..config import get_config


def flagged():
    """{"generated", "songs": [{"rel_path", "artist", "title", "query", "reasons"}]}, or None without a report.
    A song replaced or moved since the report was written is left out."""
    cfg = get_config()
    if cfg.quality_report is None or not cfg.quality_report.is_file():
        return None
    try:
        report = json.loads(cfg.quality_report.read_text(encoding="utf-8"))
    except ValueError:   # being written right now
        return None
    songs = []
    for row in report.get("filas") or []:
        path = cfg.root / row["rel"]
        if not path.is_file() or path.stat().st_size != (row.get("datos") or {}).get("size"):
            continue
        songs.append({"rel_path": row["rel"], "artist": row.get("artist") or "", "title": row.get("title") or path.stem,
                      "query": f"{row.get('artist') or ''} {row.get('title') or path.stem}".strip(),
                      "reasons": row.get("motivos") or []})
    return {"generated": report.get("fecha", ""), "songs": songs}
