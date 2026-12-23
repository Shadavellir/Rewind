"""Rewind - rolling backups, dual-format export, dual-format import."""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import db

BACKUP_RETENTION_DAYS = 7
SCHEMA_VERSION = 1

# Columns exchanged by export / merge, per table. Order matters for inserts.
TABLE_COLUMNS: dict[str, list[str]] = {
    "watchlist": ["id", "media_type", "title", "genres", "release_year", "poster_url",
                  "local_poster_path", "status", "progress", "total_episodes", "rating",
                  "airing", "latest_aired", "sort_order", "added_at", "updated_at"],
    "games": ["exe_name", "display_name", "platform", "genres", "release_year",
              "first_seen_at", "is_ignored", "sort_order"],
    "game_sessions": ["session_id", "exe_name", "device_name", "started_at", "ended_at",
                      "duration_seconds", "is_manual"],
    "discord_sessions": ["session_id", "session_type", "device_name", "started_at",
                         "ended_at", "duration_seconds", "is_manual"],
    "spotify_plays": ["played_at", "track_id", "track_name", "artist_name", "album_name",
                      "duration_ms"],
}
MERGE_ORDER = ["games", "game_sessions", "discord_sessions", "spotify_plays", "watchlist"]


# --------------------------------------------------------------------------
# Snapshots & rolling backups
# --------------------------------------------------------------------------
def snapshot_to(dest: Path) -> None:
    """Atomic, corruption-free copy of the live DB (works while WAL is active)."""
    dest = Path(dest)
    if dest.exists():
        dest.unlink()
    out = sqlite3.connect(str(dest))
    try:
        db.conn().backup(out)
    finally:
        out.close()


def _gzip_snapshot(final_path: Path) -> None:
    tmp_db = final_path.with_suffix(".tmp.db")
    tmp_gz = final_path.with_suffix(".tmp.gz")
    try:
        snapshot_to(tmp_db)
        with open(tmp_db, "rb") as f_in, gzip.open(tmp_gz, "wb", compresslevel=6) as f_out:
            shutil.copyfileobj(f_in, f_out)
        os.replace(tmp_gz, final_path)
    finally:
        for p in (tmp_db, tmp_gz):
            if p.exists():
                p.unlink()


def daily_backup_if_needed() -> str | None:
    """Create today's auto-backup once per day and prune anything older than 7 days."""
    if not db.get_bool("auto_daily_backup"):
        return None
    folder = db.backups_dir()
    today = date.today()
    target = folder / f"auto-backup-{today.isoformat()}.db.gz"
    created = None
    if not target.exists():
        _gzip_snapshot(target)
        created = str(target)
    for f in folder.glob("auto-backup-*.db.gz"):
        m = re.match(r"auto-backup-(\d{4}-\d{2}-\d{2})\.db\.gz$", f.name)
        if not m:
            continue
        try:
            d = date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if today - d >= timedelta(days=BACKUP_RETENTION_DAYS):
            f.unlink(missing_ok=True)
    return created


def safety_backup(label: str = "pre-import") -> str:
    stamp = db.utcnow().strftime("%Y%m%d-%H%M%S")
    target = db.backups_dir() / f"{label}-{stamp}.db.gz"
    _gzip_snapshot(target)
    return str(target)


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
def export_db(path: str) -> dict:
    snapshot_to(Path(path))
    return {"path": path}


def export_json(path: str) -> dict:
    payload = {
        "app": "Rewind",
        "schema_version": SCHEMA_VERSION,
        "exported_at": db.now_iso(),
        "device_name": db.get_setting("device_name", ""),
        "data": {},
    }
    counts = {}
    for table, cols in TABLE_COLUMNS.items():
        payload["data"][table] = db.rows(f"SELECT {', '.join(cols)} FROM {table}")
        counts[table] = len(payload["data"][table])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return {"path": path, "counts": counts}


# --------------------------------------------------------------------------
# Inspect / validate an import candidate
# --------------------------------------------------------------------------
def _open_ro(path: str) -> sqlite3.Connection:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    return c


def inspect_file(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"ok": False, "error": "File not found."}
    ext = p.suffix.lower()
    if ext == ".json":
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"Not a valid JSON file ({e})."}
        if not isinstance(data, dict) or data.get("app") != "Rewind":
            return {"ok": False, "error": "This JSON file was not exported by Rewind."}
        return {"ok": True, "kind": "json", "device_name": data.get("device_name", ""),
                "exported_at": data.get("exported_at", "")}
    if ext == ".db":
        try:
            c = _open_ro(path)
            try:
                check = c.execute("PRAGMA integrity_check").fetchone()[0]
                if check != "ok":
                    return {"ok": False, "error": f"Integrity check failed: {check}"}
                names = {r[0] for r in c.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                c.close()
        except sqlite3.DatabaseError as e:
            return {"ok": False, "error": f"Not a valid database ({e})."}
        missing = db.EXPECTED_TABLES - names
        if missing:
            return {"ok": False, "error": "Missing tables: " + ", ".join(sorted(missing))}
        return {"ok": True, "kind": "db"}
    return {"ok": False, "error": "Choose a .db or .json file."}


# --------------------------------------------------------------------------
# Merge (shared by JSON import and .db merge)
# --------------------------------------------------------------------------
def _cell(row: dict, col: str):
    """Value for a column; files from older versions lack `airing` -> treat as 0."""
    v = row.get(col)
    return 0 if (col == "airing" and v is None) else v


def _merge_tables(data: dict[str, list[dict]]) -> dict:
    c = db.conn()
    added = {t: 0 for t in TABLE_COLUMNS}
    updated_watch = 0
    c.commit()
    try:
        c.execute("BEGIN")
        for table in MERGE_ORDER:
            cols = TABLE_COLUMNS[table]
            for row in data.get(table) or []:
                vals = [_cell(row, col) for col in cols]
                if table == "watchlist":
                    existing = c.execute(
                        "SELECT updated_at, local_poster_path FROM watchlist WHERE id = ?",
                        (row["id"],)).fetchone()
                    if existing is None:
                        # imported poster paths belong to another PC
                        vals[cols.index("local_poster_path")] = None
                        c.execute(
                            f"INSERT INTO watchlist({', '.join(cols)}) "
                            f"VALUES ({', '.join('?' * len(cols))})", vals)
                        added[table] += 1
                    elif (row.get("updated_at") or "") > existing["updated_at"]:
                        sets = [col for col in cols if col not in ("id", "local_poster_path")
                                 and not (col in ("added_at", "sort_order") and row.get(col) is None)]
                        c.execute(
                            f"UPDATE watchlist SET {', '.join(s + ' = ?' for s in sets)} "
                            "WHERE id = ?",
                            [_cell(row, s) for s in sets] + [row["id"]])
                        updated_watch += 1
                    continue
                cur = c.execute(
                    f"INSERT OR IGNORE INTO {table}({', '.join(cols)}) "
                    f"VALUES ({', '.join('?' * len(cols))})", vals)
                added[table] += cur.rowcount
        c.commit()
    except Exception:
        c.rollback()
        raise
    added["watchlist_updated"] = updated_watch
    return added


_KEYS = {"watchlist": "id", "games": "exe_name", "game_sessions": "session_id",
         "discord_sessions": "session_id", "spotify_plays": "played_at"}


def _validate_payload(data, replace: bool) -> None:
    """Refuse a damaged file up front, so a Replace can never leave you with half your data."""
    if not isinstance(data, dict):
        raise ValueError("This file's data section is damaged, so nothing was changed.")
    for table, key in _KEYS.items():
        rows = data.get(table) or []
        if not isinstance(rows, list) or any(not isinstance(r, dict) or r.get(key) in (None, "") for r in rows):
            raise ValueError(f"The {table.replace('_', ' ')} in this file are damaged, so nothing was changed.")
    known = {g["exe_name"] for g in data.get("games") or []}
    if not replace:
        known |= {r["exe_name"] for r in db.rows("SELECT exe_name FROM games")}
    if any(r.get("exe_name") not in known for r in data.get("game_sessions") or []):
        raise ValueError("Some game sessions in this file belong to games it doesn't list, so nothing was changed.")


def import_json(path: str, replace: bool = False) -> dict:
    info = inspect_file(path)
    if not info["ok"]:
        raise ValueError(info["error"])
    with open(path, "r", encoding="utf-8") as f:  # read fully BEFORE anything is deleted
        payload = json.load(f)
    data = payload.get("data") or {}
    _validate_payload(data, replace)
    safety = None
    if replace:
        # Replace = wipe activity data (settings and API keys stay), then load the file.
        safety = wipe_data(False, "pre-import")["safety_backup"]
    result = _merge_tables(data)
    _queue_missing_posters()
    if safety:
        result["safety_backup"] = safety
    return result


def merge_db(path: str) -> dict:
    info = inspect_file(path)
    if not info["ok"]:
        raise ValueError(info["error"])
    src = _open_ro(path)
    try:
        data: dict[str, list[dict]] = {}
        for table, cols in TABLE_COLUMNS.items():
            have = {r["name"] for r in src.execute(f"PRAGMA table_info({table})")}
            use = [col for col in cols if col in have]
            data[table] = [dict(r) for r in src.execute(f"SELECT {', '.join(use)} FROM {table}")]
    finally:
        src.close()
    result = _merge_tables(data)
    _queue_missing_posters()
    return result


def replace_db(path: str) -> dict:
    """Replace the live database with the imported file (atomic via the backup API)."""
    info = inspect_file(path)
    if not info["ok"]:
        raise ValueError(info["error"])
    safety = safety_backup("pre-import")
    src = _open_ro(path)
    try:
        dest = db.conn()
        dest.commit()
        src.backup(dest)
    finally:
        src.close()
    db.init_db()
    db.conn().execute("PRAGMA journal_mode = WAL")
    db.rebuild_fts()
    _queue_missing_posters()
    return {"safety_backup": safety}


def _queue_missing_posters() -> None:
    """Imported items have no local poster on this PC - queue downloads."""
    import json as _json
    c = db.conn()
    pending = {_json.loads(r["payload"]).get("id")
               for r in c.execute("SELECT payload FROM offline_queue WHERE task_type = 'download_poster'")}
    for r in c.execute("SELECT id, poster_url FROM watchlist "
                       "WHERE local_poster_path IS NULL AND poster_url IS NOT NULL").fetchall():
        if r["id"] in pending:
            continue
        c.execute("INSERT INTO offline_queue(task_type, payload, created_at) VALUES (?,?,?)",
                  ("download_poster", _json.dumps({"id": r["id"], "url": r["poster_url"]}),
                   db.now_iso()))
    c.commit()


# --------------------------------------------------------------------------
# Delete everything
# --------------------------------------------------------------------------
WIPE_ORDER = ["game_sessions", "discord_sessions", "spotify_plays", "watchlist", "pending_games", "games", "offline_queue"]


def wipe_data(reset_settings: bool = False, backup_label: str = "pre-delete") -> dict:
    """Delete all tracked data (and optionally settings). A safety backup is saved first."""
    safety = safety_backup(backup_label)
    c = db.conn()
    c.commit()
    counts: dict[str, int] = {}
    try:
        c.execute("BEGIN")
        for table in WIPE_ORDER:
            counts[table] = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            c.execute(f"DELETE FROM {table}")
        if reset_settings:
            c.execute("DELETE FROM settings")
        c.commit()
    except Exception:
        c.rollback()
        raise
    c.execute("INSERT INTO watchlist_fts(watchlist_fts) VALUES ('rebuild')")
    c.commit()
    posters = 0
    for folder in (db.posters_dir(), db.covers_dir()):
        for f in folder.glob("*"):
            try:
                f.unlink()
                posters += 1
            except OSError:
                pass
    if reset_settings:
        db.init_db()  # re-seed defaults
    try:  # shrink the file so deleted rows don't linger in free pages
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("VACUUM")
    except sqlite3.Error:
        pass
    return {"safety_backup": safety, "counts": counts, "posters_removed": posters,
            "settings_reset": reset_settings}
