"""Rewind - SQLite layer (WAL mode, FTS5, settings, shared helpers)."""
from __future__ import annotations

import os
import re
import socket
import sqlite3
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
def data_dir() -> Path:
    """%AppData%\\Rewind on Windows (override with REWIND_DATA_DIR for tests)."""
    override = os.environ.get("REWIND_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "Rewind"
    else:
        base = Path.home() / ".local" / "share" / "Rewind"
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return data_dir() / "tracker.db"


def posters_dir() -> Path:
    p = data_dir() / "posters"
    p.mkdir(parents=True, exist_ok=True)
    return p


def covers_dir() -> Path:
    p = data_dir() / "games-covers"
    p.mkdir(parents=True, exist_ok=True)
    return p


def backups_dir() -> Path:
    p = data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------------------
# Time / id helpers
# --------------------------------------------------------------------------
def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_iso() -> str:
    return iso(utcnow())


def parse_iso(value: str) -> datetime:
    value = value.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


def sanitize_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


# --------------------------------------------------------------------------
# Schema (exactly as in the blueprint)
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watchlist (
    id TEXT PRIMARY KEY,
    media_type TEXT NOT NULL,
    title TEXT NOT NULL,
    genres TEXT,
    release_year INTEGER,
    poster_url TEXT,
    local_poster_path TEXT,
    status TEXT NOT NULL,
    progress INTEGER DEFAULT 0,
    total_episodes INTEGER,
    rating REAL,
    airing INTEGER DEFAULT 0,
    latest_aired INTEGER,
    next_air_at TEXT,
    sort_order INTEGER,
    added_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS watchlist_fts USING fts5(
    id UNINDEXED,
    title,
    genres,
    content='watchlist',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS watchlist_ai AFTER INSERT ON watchlist BEGIN
    INSERT INTO watchlist_fts(rowid, id, title, genres)
    VALUES (new.rowid, new.id, new.title, COALESCE(new.genres, ''));
END;

CREATE TRIGGER IF NOT EXISTS watchlist_ad AFTER DELETE ON watchlist BEGIN
    INSERT INTO watchlist_fts(watchlist_fts, rowid, id, title, genres)
    VALUES ('delete', old.rowid, old.id, old.title, COALESCE(old.genres, ''));
END;

CREATE TRIGGER IF NOT EXISTS watchlist_au AFTER UPDATE ON watchlist BEGIN
    INSERT INTO watchlist_fts(watchlist_fts, rowid, id, title, genres)
    VALUES ('delete', old.rowid, old.id, old.title, COALESCE(old.genres, ''));
    INSERT INTO watchlist_fts(rowid, id, title, genres)
    VALUES (new.rowid, new.id, new.title, COALESCE(new.genres, ''));
END;

CREATE TABLE IF NOT EXISTS games (
    exe_name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    platform TEXT DEFAULT 'PC',
    genres TEXT,
    release_year INTEGER,
    first_seen_at TEXT NOT NULL,
    is_ignored INTEGER DEFAULT 0,
    -- 'user' = a real game the user hid; 'not_a_game' = a false positive the user rejected
    hide_reason TEXT DEFAULT 'user',
    sort_order INTEGER
);

-- Processes that look like games but live outside any known game library.
-- The user decides once in the Games tab: track it, or never detect it again.
CREATE TABLE IF NOT EXISTS pending_games (
    exe_name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    hint TEXT,
    first_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS game_sessions (
    session_id TEXT PRIMARY KEY,
    -- plain reference, no FK: a game entry can be removed from the list while its
    -- sessions survive and re-attach when the game is discovered again
    exe_name TEXT NOT NULL,
    device_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    is_manual INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS discord_sessions (
    session_id TEXT PRIMARY KEY,
    session_type TEXT NOT NULL,
    device_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    is_manual INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS spotify_plays (
    played_at TEXT PRIMARY KEY,
    track_id TEXT NOT NULL,
    track_name TEXT NOT NULL,
    artist_name TEXT NOT NULL,
    album_name TEXT,
    duration_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS offline_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type TEXT NOT NULL,
    payload TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_game_sessions_started ON game_sessions(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_discord_sessions_started ON discord_sessions(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_watchlist_status ON watchlist(status);
-- Keyset paging on (started_at, session_id): equal second-precision timestamps never
-- repeat or miss rows at page boundaries, and the month filter still rides started_at.
CREATE INDEX IF NOT EXISTS idx_game_sessions_keyset ON game_sessions(started_at DESC, session_id DESC);
CREATE INDEX IF NOT EXISTS idx_discord_sessions_keyset ON discord_sessions(started_at DESC, session_id DESC);
"""

EXPECTED_TABLES = {
    "settings", "watchlist", "games", "game_sessions", "pending_games",
    "discord_sessions", "spotify_plays", "offline_queue",
}


def default_settings() -> dict[str, str]:
    return {
        "device_name": socket.gethostname() or "My PC",
        "theme": "system",
        "autostart_enabled": "1",
        "start_minimized_tray": "1",
        "autostart_registered": "0",
        "track_games": "1",
        "track_discord_client": "1",
        "track_discord_calls": "1",
        "track_spotify": "0",
        "track_now_playing": "1",
        "enable_tmdb": "0",
        "enable_steamgriddb": "1",
        "afk_enabled": "1",
        "afk_timeout_minutes": "10",
        "auto_daily_backup": "1",
        "first_run_dismissed": "0",
    }


# Keys the UI may write. Internal keys (tokens, pause) are managed by the worker.
UI_SETTING_KEYS = set(default_settings()) | {
    "tmdb_api_key", "spotify_client_id",
    "steamgriddb_api_key", "enable_steamgriddb",
}


# --------------------------------------------------------------------------
# Connections
# --------------------------------------------------------------------------
_local = threading.local()


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or db_path()), timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 20000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def conn() -> sqlite3.Connection:
    """One connection per thread."""
    c = getattr(_local, "conn", None)
    if c is None:
        c = connect()
        _local.conn = c
    return c


def init_db() -> None:
    c = conn()
    c.executescript(SCHEMA)
    # Upgrade databases created before airing support existed.
    have = {r["name"] for r in c.execute("PRAGMA table_info(watchlist)")}
    if "airing" not in have:
        c.execute("ALTER TABLE watchlist ADD COLUMN airing INTEGER DEFAULT 0")
    if "latest_aired" not in have:
        c.execute("ALTER TABLE watchlist ADD COLUMN latest_aired INTEGER")
    if "next_air_at" not in have:
        c.execute("ALTER TABLE watchlist ADD COLUMN next_air_at TEXT")
    if "sort_order" not in have:
        c.execute("ALTER TABLE watchlist ADD COLUMN sort_order INTEGER")
    if "added_at" not in have:
        c.execute("ALTER TABLE watchlist ADD COLUMN added_at TEXT")
    # older rows never recorded when they were added: the last change is the best we have
    c.execute("UPDATE watchlist SET added_at = updated_at WHERE added_at IS NULL")
    if "sort_order" not in {r["name"] for r in c.execute("PRAGMA table_info(games)")}:
        c.execute("ALTER TABLE games ADD COLUMN sort_order INTEGER")
    if "hide_reason" not in {r["name"] for r in c.execute("PRAGMA table_info(games)")}:
        c.execute("ALTER TABLE games ADD COLUMN hide_reason TEXT DEFAULT 'user'")
    # Older databases linked game sessions to the games table with a foreign key, which meant
    # a game entry could not be removed from the list while its sessions survived. Rebuild it.
    gs = c.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'game_sessions'").fetchone()
    if gs and "REFERENCES games" in (gs[0] or ""):
        c.executescript("""
            CREATE TABLE game_sessions_new (
                session_id TEXT PRIMARY KEY,
                exe_name TEXT NOT NULL,
                device_name TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL,
                is_manual INTEGER DEFAULT 0
            );
            INSERT INTO game_sessions_new
                SELECT session_id, exe_name, device_name, started_at, ended_at, duration_seconds, is_manual
                FROM game_sessions;
            DROP TABLE game_sessions;
            ALTER TABLE game_sessions_new RENAME TO game_sessions;
            CREATE INDEX idx_game_sessions_started ON game_sessions(started_at DESC);
        """)
    c.executemany(
        "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
        list(default_settings().items()),
    )
    c.commit()


def rebuild_fts() -> None:
    c = conn()
    c.execute("INSERT INTO watchlist_fts(watchlist_fts) VALUES ('rebuild')")
    c.commit()


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
def get_setting(key: str, default: str | None = None) -> str | None:
    row = conn().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def get_bool(key: str) -> bool:
    return get_setting(key, "0") == "1"


def get_int(key: str, default: int = 0) -> int:
    try:
        return int(get_setting(key, str(default)) or default)
    except ValueError:
        return default


def set_setting(key: str, value: str) -> None:
    c = conn()
    c.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    c.commit()


def delete_setting(key: str) -> None:
    c = conn()
    c.execute("DELETE FROM settings WHERE key = ?", (key,))
    c.commit()


def all_settings() -> dict[str, str]:
    return {r["key"]: r["value"] for r in conn().execute("SELECT key, value FROM settings")}


def public_settings() -> dict[str, str]:
    """Settings exposed to the UI (hides OAuth tokens)."""
    hidden = {"spotify_access_token", "spotify_refresh_token", "spotify_expires_at",
              "discord_access_token", "meta_refreshed_at", "air_date_backfill"}
    return {k: v for k, v in all_settings().items() if k not in hidden}


# --------------------------------------------------------------------------
# FTS query builder
# --------------------------------------------------------------------------
def fts_query(text: str) -> str | None:
    tokens = re.findall(r"[\w]+", text or "", flags=re.UNICODE)
    if not tokens:
        return None
    return " ".join(f'"{t}"*' for t in tokens)


def rows(sql: str, params: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, params).fetchall()]


def one(sql: str, params: tuple | list = ()) -> dict | None:
    r = conn().execute(sql, params).fetchone()
    return dict(r) if r else None
