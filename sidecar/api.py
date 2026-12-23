"""Rewind - JSON-RPC handlers (the UI talks to these through Tauri's `rpc` command)."""
from __future__ import annotations

import os
import sys
import base64
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import db
import integrations
import portability


class UserError(Exception):
    """An error whose message is safe to show directly to the user."""


tracker = None  # set by main.init()

MIN_PER_EP = {"movie": 120, "series": 45, "anime": 24}
STATUSES = {"plan_to_watch", "watching", "completed", "dropped"}


def init(t) -> None:
    global tracker
    tracker = t


def _local_day(ts: str):
    return db.parse_iso(ts).astimezone().date()


def _active_ids() -> set[str]:
    if not tracker:
        return set()
    with tracker.lock:
        return {s.session_id for s in tracker._all_active()}


# --------------------------------------------------------------------------
# Settings / status
# --------------------------------------------------------------------------
def ping(_p):
    return {"pong": True}


def get_settings(_p):
    return db.public_settings()


def set_settings(p):
    for k, v in p.items():
        if k not in db.UI_SETTING_KEYS:
            raise UserError(f"Unknown setting: {k}")
        db.set_setting(k, "1" if v is True else "0" if v is False else str(v))
    if tracker:
        tracker.wake.set()
    return db.public_settings()


def get_status(_p):
    return tracker.current_status() if tracker else {"type": "status"}


def set_pause(p):
    return tracker.set_pause(p.get("minutes")) if tracker else {}


def open_backups(_p):
    folder = db.backups_dir()
    if sys.platform == "win32":
        os.startfile(str(folder))  # type: ignore[attr-defined]
    return {"path": str(folder)}


# --------------------------------------------------------------------------
# Home
# --------------------------------------------------------------------------
def get_home(_p):
    now = db.utcnow()
    week_ago = db.iso(now - timedelta(days=7))
    year_ago = db.iso(now - timedelta(days=371))

    one = db.one
    watch_rows = db.rows("SELECT media_type, progress, status, updated_at FROM watchlist")
    ep_total = sum(r["progress"] or 0 for r in watch_rows)
    mins_total = sum((r["progress"] or 0) * MIN_PER_EP.get(r["media_type"], 30) for r in watch_rows)
    stats = {
        "watch": {
            "episodes": ep_total, "hours": round(mins_total / 60, 1),
            "titles": len(watch_rows),
            "completed": sum(1 for r in watch_rows if r["status"] == "completed"),
            "week_titles": sum(1 for r in watch_rows if r["updated_at"] >= week_ago
                               and r["status"] in ("watching", "completed")),
        },
        "games": {
            "all": one("SELECT COALESCE(SUM(s.duration_seconds),0) AS s, COUNT(*) AS n FROM game_sessions s "
                       "JOIN games g ON g.exe_name = s.exe_name WHERE g.is_ignored = 0"),
            "week": one("SELECT COALESCE(SUM(s.duration_seconds),0) AS s, COUNT(*) AS n FROM game_sessions s "
                        "JOIN games g ON g.exe_name = s.exe_name WHERE g.is_ignored = 0 AND s.started_at >= ?",
                        (week_ago,)),
        },
        "discord": {
            "call_all": one("SELECT COALESCE(SUM(duration_seconds),0) AS s FROM discord_sessions WHERE session_type='voice_call'")["s"],
            "client_all": one("SELECT COALESCE(SUM(duration_seconds),0) AS s FROM discord_sessions WHERE session_type='client_open'")["s"],
            "call_week": one("SELECT COALESCE(SUM(duration_seconds),0) AS s FROM discord_sessions WHERE session_type='voice_call' AND started_at >= ?", (week_ago,))["s"],
            "client_week": one("SELECT COALESCE(SUM(duration_seconds),0) AS s FROM discord_sessions WHERE session_type='client_open' AND started_at >= ?", (week_ago,))["s"],
        },
        "spotify": {
            "all_ms": one("SELECT COALESCE(SUM(duration_ms),0) AS s FROM spotify_plays")["s"],
            "week_ms": one("SELECT COALESCE(SUM(duration_ms),0) AS s FROM spotify_plays WHERE played_at >= ?", (week_ago,))["s"],
            "plays": one("SELECT COUNT(*) AS n FROM spotify_plays")["n"],
        },
    }

    # Unified 52-week heatmap (minutes per local day, per source)
    days: dict[str, dict[str, float]] = defaultdict(lambda: {"games": 0, "discord": 0, "spotify": 0, "watch": 0})
    for r in db.rows("SELECT s.started_at, s.duration_seconds FROM game_sessions s JOIN games g "
                     "ON g.exe_name = s.exe_name WHERE g.is_ignored = 0 AND s.started_at >= ?", (year_ago,)):
        days[_local_day(r["started_at"]).isoformat()]["games"] += r["duration_seconds"] / 60
    for r in db.rows("SELECT started_at, duration_seconds FROM discord_sessions "
                     "WHERE session_type = 'voice_call' AND started_at >= ?", (year_ago,)):
        days[_local_day(r["started_at"]).isoformat()]["discord"] += r["duration_seconds"] / 60
    for r in db.rows("SELECT played_at, duration_ms FROM spotify_plays WHERE played_at >= ?", (year_ago,)):
        days[_local_day(r["played_at"]).isoformat()]["spotify"] += r["duration_ms"] / 60000
    for r in db.rows("SELECT updated_at FROM watchlist WHERE status IN ('watching','completed') "
                     "AND updated_at >= ?", (year_ago,)):
        days[_local_day(r["updated_at"]).isoformat()]["watch"] += 30  # one watch event ~ 30 min
    heat = [{"date": d, **{k: round(v, 1) for k, v in comp.items()},
             "total": round(sum(comp.values()), 1)} for d, comp in sorted(days.items())]

    continue_watching = db.rows(
        "SELECT * FROM watchlist WHERE status = 'watching' ORDER BY updated_at DESC LIMIT 14")

    timeline = []
    for r in db.rows("SELECT s.started_at, s.duration_seconds, g.display_name, s.exe_name FROM game_sessions s "
                     "LEFT JOIN games g ON g.exe_name = s.exe_name WHERE COALESCE(g.is_ignored,0)=0 "
                     "AND s.duration_seconds > 0 ORDER BY s.started_at DESC LIMIT 20"):
        timeline.append({"kind": "game", "title": r["display_name"] or r["exe_name"],
                         "at": r["started_at"], "seconds": r["duration_seconds"]})
    for r in db.rows("SELECT started_at, duration_seconds FROM discord_sessions WHERE session_type='voice_call' "
                     "AND duration_seconds > 0 ORDER BY started_at DESC LIMIT 20"):
        timeline.append({"kind": "call", "title": "Discord voice call", "at": r["started_at"],
                         "seconds": r["duration_seconds"]})
    for r in db.rows("SELECT title, updated_at, media_type FROM watchlist WHERE status='completed' "
                     "ORDER BY updated_at DESC LIMIT 20"):
        timeline.append({"kind": "watched", "title": r["title"], "at": r["updated_at"],
                         "seconds": None, "media_type": r["media_type"]})
    timeline.sort(key=lambda x: x["at"], reverse=True)

    has_data = (one("SELECT COUNT(*) AS n FROM game_sessions")["n"]
                + one("SELECT COUNT(*) AS n FROM discord_sessions")["n"]
                + one("SELECT COUNT(*) AS n FROM watchlist")["n"]) > 0
    return {
        "stats": stats, "heatmap": heat, "continue_watching": continue_watching,
        "timeline": timeline[:25],
        "first_run": (not has_data) and db.get_setting("first_run_dismissed") != "1",
        "status": tracker.current_status() if tracker else None,
    }


# --------------------------------------------------------------------------
# Watchlist
# --------------------------------------------------------------------------
def _genre_list(rows_: list[dict]) -> list[str]:
    out = set()
    for r in rows_:
        for g in (r["genres"] or "").split(","):
            if g.strip():
                out.add(g.strip())
    return sorted(out)


def _flip(direction: str, reverse: bool) -> str:
    return direction if not reverse else ("ASC" if direction == "DESC" else "DESC")


def _watch_order(sort: str | None, reverse: bool) -> str:
    """ORDER BY clause for the watchlist. `reverse` flips the main key (not for custom order)."""
    tail = "w.title COLLATE NOCASE ASC"
    if sort == "manual":      # your own order first; titles never dragged fall back to recently modified
        return "(w.sort_order IS NULL), w.sort_order ASC, w.updated_at DESC"
    if sort == "title":
        return f"w.title COLLATE NOCASE {_flip('ASC', reverse)}"
    if sort == "status":
        key = "CASE w.status WHEN 'watching' THEN 0 WHEN 'plan_to_watch' THEN 1 WHEN 'completed' THEN 2 ELSE 3 END"
        return f"{key} {_flip('ASC', reverse)}, {tail}"
    if sort == "year":        # titles without a year always go last
        return f"(w.release_year IS NULL), w.release_year {_flip('DESC', reverse)}, {tail}"
    if sort == "type":
        key = "CASE w.media_type WHEN 'movie' THEN 0 WHEN 'series' THEN 1 ELSE 2 END"
        return f"{key} {_flip('ASC', reverse)}, {tail}"
    if sort == "added":
        return f"COALESCE(w.added_at, w.updated_at) {_flip('DESC', reverse)}, {tail}"
    return f"w.updated_at {_flip('DESC', reverse)}, {tail}"          # "modified" (also the old "recent")


def _watch_where(p) -> tuple[str, list]:
    """WHERE fragment + params for a filtered watchlist query; shared by the paged
    list and the cross-page select-all so the two can never disagree."""
    where, args = "WHERE 1=1", []
    q = db.fts_query(p.get("q", ""))
    if q:
        where += " AND w.rowid IN (SELECT rowid FROM watchlist_fts WHERE watchlist_fts MATCH ?)"
        args.append(q)
    if p.get("media_type") not in (None, "", "all"):
        where += " AND w.media_type = ?"; args.append(p["media_type"])
    if p.get("status") not in (None, "", "all"):
        where += " AND w.status = ?"; args.append(p["status"])
    if p.get("year") not in (None, "", "all"):
        where += " AND w.release_year = ?"; args.append(int(p["year"]))
    if p.get("genre") not in (None, "", "all"):
        where += (" AND (',' || REPLACE(REPLACE(COALESCE(w.genres,''), ', ', ','), ' ,', ',') || ',') "
                  "LIKE '%,' || ? || ',%'")
        args.append(p["genre"])
    return where, args


def watchlist_list(p):
    where, args = _watch_where(p)
    sql = "SELECT w.* FROM watchlist w " + where + " ORDER BY " + _watch_order(p.get("sort"), bool(p.get("reverse")))

    # Count total for paging (same WHERE, no ORDER/LIMIT/OFFSET)
    total = db.one("SELECT COUNT(*) AS n FROM watchlist w " + where, args)["n"]

    # Apply limit/offset for the page (limit=0 or absent = no limit, return all)
    limit, offset = int(p.get("limit", 0)), int(p.get("offset", 0))
    if limit > 0:
        paged = db.rows(sql + " LIMIT ? OFFSET ?", [*args, limit, offset])
    else:
        paged = db.rows(sql, args)
    everything = db.rows("SELECT genres, release_year FROM watchlist")
    return {
        "items": paged,
        "genres": _genre_list(everything),
        "years": sorted({r["release_year"] for r in everything if r["release_year"]}, reverse=True),
        "total": total,
    }


def watchlist_match_ids(p):
    """Every id matching the current filters - for the cross-page "select all"."""
    where, args = _watch_where(p)
    return {"ids": [r["id"] for r in db.rows("SELECT w.id FROM watchlist w " + where, args)]}


def search_media(p):
    query = (p.get("query") or "").strip()
    if len(query) < 2:
        return {"results": [], "errors": []}
    return integrations.search_media(query, p.get("source", "all"))


def test_tmdb(p):
    return integrations.test_tmdb(p.get("key", ""))


def watchlist_add(p):
    status = p.get("status", "plan_to_watch")
    if status not in STATUSES:
        raise UserError("Invalid status.")
    return integrations.add_to_watchlist(p["item"], status)


def _item(item_id: str) -> dict:
    row = db.one("SELECT * FROM watchlist WHERE id = ?", (item_id,))
    if not row:
        raise UserError("That title is no longer in your watchlist.")
    return row


def _update_item(p):
    row = _item(p["id"])
    fields = {}
    if "status" in p:
        if p["status"] not in STATUSES:
            raise UserError("Invalid status.")
        fields["status"] = p["status"]
        if p["status"] == "completed":
            if row.get("airing"):
                # still airing: everything released so far counts as watched
                fields["progress"] = max(row["progress"] or 0, row.get("latest_aired") or 0)
            else:
                total = row["total_episodes"] or (1 if row["media_type"] == "movie" else None)
                if total:
                    fields["progress"] = total
                    fields["total_episodes"] = total
    if "progress" in p:
        prog = max(0, int(p["progress"]))
        if row["total_episodes"]:
            prog = min(prog, row["total_episodes"])
        fields["progress"] = prog
        if row.get("airing") and prog > (row.get("latest_aired") or 0):
            fields["latest_aired"] = prog
    if "rating" in p:
        if p["rating"] is None:
            fields["rating"] = None
        else:
            r = float(p["rating"])
            if not 1 <= r <= 10:
                raise UserError("Rating must be between 1 and 10.")
            fields["rating"] = r
    if not fields:
        return row
    if set(fields) - {"rating"}:      # editing only the rating isn't watching activity
        fields["updated_at"] = db.now_iso()
    c = db.conn()
    c.execute(f"UPDATE watchlist SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
              [*fields.values(), p["id"]])
    c.commit()
    return _item(p["id"])


def watchlist_update(p):
    return _update_item(p)


def watchlist_reorder(p):
    ids = p.get("ids")
    if not isinstance(ids, list) or not ids:
        raise UserError("Nothing to reorder.")
    c = db.conn()
    for position, item_id in enumerate(ids):
        c.execute("UPDATE watchlist SET sort_order = ? WHERE id = ?", (position, str(item_id)))
    c.commit()
    return {"ok": True}


def watchlist_bulk(p):
    ids = [i for i in (p.get("ids") or []) if isinstance(i, str)]
    if not ids:
        raise UserError("Select at least one title.")
    c = db.conn()
    if p.get("action") == "delete":
        n = 0
        for item_id in ids:
            row = db.one("SELECT local_poster_path FROM watchlist WHERE id = ?", (item_id,))
            if not row:
                continue
            c.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
            if row["local_poster_path"]:
                Path(row["local_poster_path"]).unlink(missing_ok=True)
            n += 1
        c.commit()
        return {"deleted": n}
    if p.get("action") == "update":
        fields: dict = {}
        if p.get("status"):
            if p["status"] not in STATUSES:
                raise UserError("Invalid status.")
            fields["status"] = p["status"]
        if "rating" in p:
            if p["rating"] is not None and not 1 <= float(p["rating"]) <= 10:
                raise UserError("Rating must be between 1 and 10.")
            fields["rating"] = p["rating"]
        if not fields:
            raise UserError("Choose something to change.")
        n = 0
        for item_id in ids:
            if db.one("SELECT 1 FROM watchlist WHERE id = ?", (item_id,)):
                _update_item({"id": item_id, **fields})
                n += 1
        return {"updated": n}
    raise UserError("Unknown action.")


def watchlist_details(p):
    """Live details for the popup. Offline / setup problems come back as states, not errors."""
    row = _item(p["id"])
    try:
        return {"state": "ok", "details": integrations.fetch_details(row)}
    except integrations.OfflineError:
        return {"state": "offline"}
    except integrations.SetupError as e:
        return {"state": "needs_tmdb", "message": str(e)}
    except integrations.ApiError as e:
        return {"state": "error", "message": str(e)}


def media_details(p):
    """The same live details, but for a title that is NOT on the watchlist yet (the search
    modal's "Info" button). Only the provider id is needed - nothing is written anywhere."""
    try:
        return {"state": "ok", "details": integrations.fetch_details({"id": str(p.get("id") or "")})}
    except integrations.OfflineError:
        return {"state": "offline"}
    except integrations.SetupError as e:
        return {"state": "needs_tmdb", "message": str(e)}
    except integrations.ApiError as e:
        return {"state": "error", "message": str(e)}


def watchlist_refresh_one(p):
    """Pull the latest episode count for one anime/series right now."""
    row = _item(p["id"])
    if row["media_type"] == "movie":
        raise UserError("Movies don't have episodes to refresh.")
    try:
        result = integrations.refresh_one(row)
    except integrations.OfflineError:
        raise UserError("You're offline. Try again when you're connected.")
    except integrations.ApiError as e:
        raise UserError(str(e))
    return {"item": _item(p["id"]), "result": result, "completed": result == "completed"}


def _apply_delta(item_id: str, delta: int) -> dict:
    """Add or subtract episodes, keeping progress and status consistent.

    A show that is still airing is never auto-completed: its episode count only reflects what has
    been released so far. It completes once it has finished airing and you reach the final episode.
    """
    row = _item(item_id)
    if row["media_type"] == "movie":
        raise UserError("Movies don't have episodes.")
    total = row["total_episodes"]
    airing = bool(row.get("airing"))
    latest_aired = row.get("latest_aired") or 0
    old = row["progress"] or 0
    prog = max(0, old + delta)
    # Episodes that haven't been released can't be watched: for a show still airing, cap at the
    # latest aired episode (the confirmed total, if it is smaller). Shows that haven't started
    # airing yet fall back to the confirmed total, or to no cap when it is unknown.
    if airing and latest_aired:
        cap = min(latest_aired, total) if total else latest_aired
        prog = min(prog, cap)
    elif total:
        prog = min(prog, total)
    status = row["status"]
    if delta > 0 and status in ("plan_to_watch", "dropped") and prog > 0:
        status = "watching"
    if delta < 0 and status == "completed" and (airing or not total or prog < total):
        status = "watching"
    if prog == 0 and status == "watching":
        status = "plan_to_watch"
    completed = bool(total) and prog >= total and delta > 0 and not airing
    if completed:
        status = "completed"
    completed = completed and row["status"] != "completed"
    latest = row.get("latest_aired")
    if airing and prog > (latest or 0):
        latest = prog                      # you are ahead of our last check; don't contradict you
    if prog != old or status != row["status"] or latest != row.get("latest_aired"):
        c = db.conn()
        c.execute("UPDATE watchlist SET progress = ?, status = ?, latest_aired = ?, updated_at = ? "
                  "WHERE id = ?", (prog, status, latest, db.now_iso(), item_id))
        c.commit()
    return {"item": _item(item_id), "completed": completed}


def watchlist_inc(p):
    return _apply_delta(p["id"], 1)


def watchlist_adjust(p):
    try:
        delta = int(p["delta"])
    except (KeyError, TypeError, ValueError):
        raise UserError("Invalid episode change.")
    if delta == 0 or abs(delta) > 1000:
        raise UserError("Invalid episode change.")
    return _apply_delta(p["id"], delta)


def watchlist_delete(p):
    row = _item(p["id"])
    c = db.conn()
    c.execute("DELETE FROM watchlist WHERE id = ?", (p["id"],))
    c.commit()
    if row["local_poster_path"]:
        Path(row["local_poster_path"]).unlink(missing_ok=True)
    return {"deleted": True}


# --------------------------------------------------------------------------
# Games
# --------------------------------------------------------------------------
def _games_order(sort: str | None, reverse: bool) -> str:
    tail = "total_seconds DESC, g.display_name COLLATE NOCASE ASC"
    if sort == "manual":
        return "(g.sort_order IS NULL), g.sort_order ASC, " + tail
    if sort == "name":
        return f"g.display_name COLLATE NOCASE {_flip('ASC', reverse)}"
    if sort == "last":        # never-played games always go last
        return f"(last_played IS NULL), last_played {_flip('DESC', reverse)}, {tail}"
    if sort == "added":
        return f"g.first_seen_at {_flip('DESC', reverse)}, {tail}"
    if sort == "platform":
        return f"COALESCE(g.platform, '') COLLATE NOCASE {_flip('ASC', reverse)}, {tail}"
    return f"total_seconds {_flip('DESC', reverse)}, g.display_name COLLATE NOCASE ASC"   # "playtime"


def games_list(p):
    grouped = ("SELECT g.*, COALESCE(SUM(s.duration_seconds),0) AS total_seconds, "
               "COUNT(s.session_id) AS session_count, MAX(s.started_at) AS last_played "
               "FROM games g LEFT JOIN game_sessions s ON s.exe_name = g.exe_name WHERE 1=1")
    where_args: list = []

    status = p.get("status", "active")
    if status == "active":
        grouped += " AND g.is_ignored = 0"
    elif status == "ignored":
        grouped += " AND g.is_ignored = 1"

    if p.get("q"):
        grouped += " AND (g.display_name LIKE ? OR g.exe_name LIKE ?)"
        where_args += [f"%{p['q']}%"] * 2

    grouped += " GROUP BY g.exe_name"

    # Total count: the grouped query wrapped, same filters, no ORDER/LIMIT
    total = db.one("SELECT COUNT(*) AS n FROM (" + grouped + ")", where_args)["n"]

    # Paged fetch (limit=0 or absent = no limit, return all)
    limit, offset = int(p.get("limit", 0)), int(p.get("offset", 0))
    main_sql = grouped + " ORDER BY " + _games_order(p.get("sort"), bool(p.get("reverse")))
    if limit > 0:
        main_sql += " LIMIT ? OFFSET ?"
        items = db.rows(main_sql, [*where_args, limit, offset])
    else:
        items = db.rows(main_sql, where_args)
    for it in items:
        it["cover_path"] = integrations.cover_path(it["exe_name"])
        it["has_custom_cover"] = integrations.has_custom_cover(it["exe_name"])
    all_games = db.rows("SELECT exe_name, display_name FROM games WHERE is_ignored = 0 ORDER BY display_name")
    ignored_count = db.one("SELECT COUNT(*) AS n FROM games WHERE is_ignored = 1")["n"]

    return {
        "items": items,
        "all_games": all_games,
        "ignored_count": ignored_count,
        "total": total,
    }


def games_reorder(p):
    ids = p.get("ids")
    if not isinstance(ids, list) or not ids:
        raise UserError("Nothing to reorder.")
    c = db.conn()
    for position, exe in enumerate(ids):
        c.execute("UPDATE games SET sort_order = ? WHERE exe_name = ?", (position, str(exe).lower()))
    c.commit()
    return {"ok": True}


def game_set_cover(p):
    exe = str(p.get("exe_name", "")).lower()
    if not db.one("SELECT 1 FROM games WHERE exe_name = ?", (exe,)):
        raise UserError("Game not found.")
    try:
        integrations.set_custom_cover(exe, str(p.get("path", "")))
    except integrations.ApiError as e:
        raise UserError(str(e))
    return {"cover_path": integrations.cover_path(exe)}


def game_clear_cover(p):
    exe = str(p.get("exe_name", "")).lower()
    if not db.one("SELECT 1 FROM games WHERE exe_name = ?", (exe,)):
        raise UserError("Game not found.")
    integrations.clear_custom_cover(exe)
    if not integrations.cover_path(exe):
        integrations.queue_cover(exe)         # fall back to Steam's artwork
    return {"cover_path": integrations.cover_path(exe)}


def game_refresh(p):
    """Re-fetch a game's cover (Steam) on demand. Called from the Games tab refresh
    button. Afterwards the UI re-lists games, so cover_path refreshes in the grid."""
    exe = str(p.get("exe_name", "")).lower()
    if not db.one("SELECT 1 FROM games WHERE exe_name = ?", (exe,)):
        raise UserError("Game not found.")
    integrations.fetch_cover(exe, force=True)
    return {"cover_path": integrations.cover_path(exe)}


def game_update(p):
    exe = p["exe_name"].lower()
    allowed = {"display_name", "platform", "genres", "release_year", "is_ignored"}
    fields = {k: v for k, v in p.items() if k in allowed}
    if "display_name" in fields and not str(fields["display_name"]).strip():
        raise UserError("Display name can't be empty.")
    if "release_year" in fields:
        fields["release_year"] = int(fields["release_year"]) if fields["release_year"] not in (None, "") else None
    if "is_ignored" in fields:
        fields["is_ignored"] = 1 if fields["is_ignored"] else 0
        fields["hide_reason"] = "user"
    if not fields:
        return {"updated": False}
    c = db.conn()
    before = db.one("SELECT display_name FROM games WHERE exe_name = ?", (exe,))
    cur = c.execute(f"UPDATE games SET {', '.join(k + ' = ?' for k in fields)} WHERE exe_name = ?",
                    [*fields.values(), exe])
    c.commit()
    if not cur.rowcount:
        raise UserError("Game not found.")
    if before and "display_name" in fields and fields["display_name"] != before["display_name"]:
        integrations.queue_cover(exe, force=True)   # renamed -> search again with the better name
    return {"updated": True}


def game_merge(p):
    src, dst = p["from_exe"].lower(), p["into_exe"].lower()
    if src == dst:
        raise UserError("Pick two different executables.")
    c = db.conn()
    if not (c.execute("SELECT 1 FROM games WHERE exe_name = ?", (src,)).fetchone()
            and c.execute("SELECT 1 FROM games WHERE exe_name = ?", (dst,)).fetchone()):
        raise UserError("Game not found.")
    active = _active_ids()
    if any(s for s in db.rows("SELECT session_id FROM game_sessions WHERE exe_name = ?", (src,))
           if s["session_id"] in active):
        raise UserError(f"{src} is running right now - close it and try again.")
    c.execute("UPDATE game_sessions SET exe_name = ? WHERE exe_name = ?", (dst, src))
    # keep the old row, hidden, so it is never auto-discovered (and double counted) again
    c.execute("UPDATE games SET is_ignored = 1 WHERE exe_name = ?", (src,))
    c.commit()
    return {"merged": True}


def _game_not_running(exe: str) -> None:
    row = db.one("SELECT display_name FROM games WHERE exe_name = ?", (exe,))
    active = _active_ids()
    if any(s["session_id"] in active
           for s in db.rows("SELECT session_id FROM game_sessions WHERE exe_name = ?", (exe,))):
        raise UserError(f"{row['display_name'] if row else exe} is running right now - close it and try again.")


def game_remove(p):
    """Take a game off the list. Its sessions are kept; with never_again the entry stays
    (hidden) so the tracker does not discover it again, otherwise it is dropped entirely
    and the next launch will bring the game back. Allowed while the game is running:
    with never_again the tracker closes the open session on its next tick; without it
    the still-running game is simply re-listed moments later, which is what
    "the next launch brings it back" means here."""
    exe = p["exe_name"].lower()
    if not db.one("SELECT 1 FROM games WHERE exe_name = ?", (exe,)):
        raise UserError("Game not found.")
    c = db.conn()
    if p.get("never_again"):
        c.execute("UPDATE games SET is_ignored = 1, hide_reason = 'user' WHERE exe_name = ?", (exe,))
    else:
        c.execute("DELETE FROM games WHERE exe_name = ?", (exe,))
    c.commit()
    return {"removed": True, "never_again": 1 if p.get("never_again") else 0}


def game_delete(p):
    """Delete the game and everything about it: entry, play sessions and pictures."""
    exe = p["exe_name"].lower()
    if not db.one("SELECT 1 FROM games WHERE exe_name = ?", (exe,)):
        raise UserError("Game not found.")
    _game_not_running(exe)
    integrations.delete_covers(exe)
    c = db.conn()
    c.execute("DELETE FROM game_sessions WHERE exe_name = ?", (exe,))
    c.execute("DELETE FROM games WHERE exe_name = ?", (exe,))
    c.commit()
    return {"deleted": True}


def pending_games_list(p):
    """Game candidates that live outside any known library and are waiting for
    the user to confirm them. `running` is true while the process is alive right now."""
    import psutil
    rows = db.rows("SELECT exe_name, display_name, hint, first_seen_at FROM pending_games ORDER BY first_seen_at DESC")
    running = set()
    for pr in psutil.process_iter(["name"]):
        try:
            running.add((pr.info.get("name") or "").lower())
        except Exception:
            continue
    return {"items": [{**r, "running": r["exe_name"] in running} for r in rows]}


def pending_game_decide(p):
    """Confirm a candidate: 'track' adds it to the games list (the next scan
    starts its session), 'ignore' hides it for good so it is never proposed again."""
    exe = p["exe_name"].lower()
    row = db.one("SELECT display_name, first_seen_at FROM pending_games WHERE exe_name = ?", (exe,))
    if not row:
        raise UserError("That game is no longer pending.")
    c = db.conn()
    if p.get("decision") == "track":
        c.execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, first_seen_at, sort_order) "
                  "VALUES (?,?,?,?, (SELECT MIN(sort_order) - 1 FROM games))",
                  (exe, row["display_name"], "PC", row["first_seen_at"]))
        try:
            integrations.queue_cover(exe)
        except Exception:
            pass
    else:
        c.execute("INSERT OR REPLACE INTO games(exe_name, display_name, platform, is_ignored, hide_reason, first_seen_at) "
                  "VALUES (?,?,?,?,?,?)", (exe, row["display_name"], "PC", 1, "not_a_game", row["first_seen_at"]))
    c.execute("DELETE FROM pending_games WHERE exe_name = ?", (exe,))
    c.commit()
    if tracker:  # if the game is running right now, start its session without waiting for the next scan
        try:
            tracker.wake.set()
        except Exception:
            pass
    return {"decided": p.get("decision") == "track"}


# --------------------------------------------------------------------------
# Sessions log
# --------------------------------------------------------------------------
_SESSIONS_SQL = """
SELECT * FROM (
  SELECT 'game' AS kind, s.session_id, COALESCE(g.display_name, s.exe_name) AS title,
         s.exe_name AS sub, s.device_name, s.started_at, s.ended_at, s.duration_seconds, s.is_manual
  FROM game_sessions s LEFT JOIN games g ON g.exe_name = s.exe_name
  UNION ALL
  SELECT 'discord', session_id,
         CASE session_type WHEN 'voice_call' THEN 'Discord voice call' ELSE 'Discord' END,
         session_type, device_name, started_at, ended_at, duration_seconds, is_manual
  FROM discord_sessions
) WHERE 1=1
"""


def sessions_list(p):
    where, args = "", []
    if p.get("kind") in ("game", "discord"):
        where += " AND kind = ?"; args.append(p["kind"])
    if p.get("q"):
        where += " AND (title LIKE ? OR sub LIKE ? OR device_name LIKE ?)"
        args += [f"%{p['q']}%"] * 3

    # Month filter: YYYY-MM — return only sessions that started in that calendar month.
    month = p.get("month")
    if month:
        try:
            y_str, m_str = month.split("-", 1)
            y, m = int(y_str), int(m_str)
            # month_start is the first moment of that month
            month_start = f"{y:04d}-{m:02d}-01T00:00:00Z"
            # month_end is the first moment of the next month
            if m == 12:
                month_end = f"{y+1:04d}-01-01T00:00:00Z"
            else:
                month_end = f"{y:04d}-{m+1:02d}-01T00:00:00Z"
            where += " AND started_at >= ? AND started_at < ?"
            args += [month_start, month_end]
        except (ValueError, TypeError):
            pass  # ignore malformed month

    # Snapshot freeze: the tracker keeps writing while the user browses, so the UI
    # remembers the newest session it saw and passes it back on later fetches.
    # Pages are then cut from the frozen set and never shift or duplicate.
    # `new_count` is how many matching rows have appeared since the freeze,
    # which drives the "new sessions arrived" prompt.
    snap_args: list = []
    where_snap = where
    if p.get("snapshot"):
        where_snap += " AND started_at <= ?"
        snap_args.append(p["snapshot"])

    # session_id tiebreaks equal timestamps (second-precision) so keyset walks
    # at page boundaries never repeat or miss rows; the (started_at, session_id)
    # indexes in db.py make the scan cheap.
    limit, offset = int(p.get("limit", 0)), int(p.get("offset", 0))
    main_sql = _SESSIONS_SQL + where_snap + " ORDER BY started_at DESC, session_id DESC"
    if limit > 0:
        main_sql += " LIMIT ? OFFSET ?"
        items = db.rows(main_sql, [*args, *snap_args, limit, offset])
    else:
        items = db.rows(main_sql, [*args, *snap_args])
    total = db.one("SELECT COUNT(*) AS n FROM (" + _SESSIONS_SQL + where_snap + ")",
                   [*args, *snap_args])["n"]
    new_count = 0
    if snap_args:
        new_count = db.one("SELECT COUNT(*) AS n FROM (" + _SESSIONS_SQL + where + ")", args)["n"] - total
    active = _active_ids()
    for it in items:
        it["active"] = it["session_id"] in active
    return {"items": items, "total": total, "new_count": new_count}


def _check_times(started: str, ended: str) -> tuple[str, str, int]:
    try:
        s, e = db.parse_iso(started), db.parse_iso(ended)
    except (ValueError, TypeError):
        raise UserError("Enter valid start and end times.")
    if e <= s:
        raise UserError("The end time must be after the start time.")
    if e > db.utcnow() + timedelta(minutes=1):
        raise UserError("A session can't end in the future.")
    return db.iso(s), db.iso(e), int((e - s).total_seconds())


def session_add(p):
    s, e, dur = _check_times(p["started_at"], p["ended_at"])
    c = db.conn()
    device = db.get_setting("device_name", "PC") or "PC"
    sid = db.new_id()
    if p["kind"] == "game":
        exe = (p.get("exe_name") or "").strip().lower()
        if not exe:
            raise UserError("Choose or enter a game executable.")
        if not exe.endswith(".exe"):
            exe += ".exe"
        name = (p.get("display_name") or "").strip() or exe[:-4].title()
        c.execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, first_seen_at, sort_order) "
                  "VALUES (?,?,?,?, (SELECT MIN(sort_order) - 1 FROM games))", (exe, name, "PC", db.now_iso()))
        c.execute("INSERT INTO game_sessions VALUES (?,?,?,?,?,?,1)", (sid, exe, device, s, e, dur))
    else:
        stype = p.get("session_type", "voice_call")
        if stype not in ("voice_call", "client_open"):
            raise UserError("Invalid Discord session type.")
        c.execute("INSERT INTO discord_sessions VALUES (?,?,?,?,?,?,1)", (sid, stype, device, s, e, dur))
    c.commit()
    return {"session_id": sid}


def session_update(p):
    if p["session_id"] in _active_ids():
        raise UserError("This session is still running. Edit it after it ends.")
    s, e, dur = _check_times(p["started_at"], p["ended_at"])
    table = "game_sessions" if p["kind"] == "game" else "discord_sessions"
    c = db.conn()
    cur = c.execute(f"UPDATE {table} SET started_at = ?, ended_at = ?, duration_seconds = ?, "
                    "is_manual = 1 WHERE session_id = ?", (s, e, dur, p["session_id"]))
    c.commit()
    if not cur.rowcount:
        raise UserError("Session not found.")
    return {"updated": True, "duration_seconds": dur}


def session_delete(p):
    if p["session_id"] in _active_ids():
        raise UserError("This session is still running. Delete it after it ends.")
    table = "game_sessions" if p["kind"] == "game" else "discord_sessions"
    c = db.conn()
    c.execute(f"DELETE FROM {table} WHERE session_id = ?", (p["session_id"],))
    c.commit()
    return {"deleted": True}


def sessions_bulk(p):
    items = p.get("items") or []
    action = p.get("action")
    if not items:
        raise UserError("Select at least one session.")
    c = db.conn()
    active = _active_ids()
    move = (p.get("move_to_exe") or "").lower() or None
    device = (p.get("device_name") or "").strip() or None
    shift = int(p.get("shift_minutes") or 0)
    if action == "update":
        if not (move or device or shift):
            raise UserError("Choose something to change.")
        if move and not c.execute("SELECT 1 FROM games WHERE exe_name = ?", (move,)).fetchone():
            raise UserError("Game not found.")
    elif action != "delete":
        raise UserError("Unknown action.")
    now = db.utcnow()
    done = skipped = 0
    for it in items:
        sid, kind = it.get("session_id"), it.get("kind")
        if kind not in ("game", "discord") or not sid or sid in active:
            skipped += 1                       # running sessions are left alone
            continue
        table = "game_sessions" if kind == "game" else "discord_sessions"
        if action == "delete":
            c.execute(f"DELETE FROM {table} WHERE session_id = ?", (sid,))
            done += 1
            continue
        row = c.execute(f"SELECT * FROM {table} WHERE session_id = ?", (sid,)).fetchone()
        if not row:
            skipped += 1
            continue
        sets: list[str] = []
        args: list = []
        if move and kind == "game":
            sets.append("exe_name = ?"); args.append(move)
        if device:
            sets.append("device_name = ?"); args.append(device)
        if shift:
            start, end = db.parse_iso(row["started_at"]), db.parse_iso(row["ended_at"]) + timedelta(minutes=shift)
            if end <= start or end > now + timedelta(minutes=1):
                skipped += 1                   # would end before it starts, or in the future
                continue
            sets += ["ended_at = ?", "duration_seconds = ?"]
            args += [db.iso(end), int((end - start).total_seconds())]
        if not sets:
            skipped += 1
            continue
        sets.append("is_manual = 1")
        c.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE session_id = ?", [*args, sid])
        done += 1
    c.commit()
    return {"done": done, "skipped": skipped}


# --------------------------------------------------------------------------
# Discord & Spotify tab
# --------------------------------------------------------------------------
def discord_stats(_p):
    call = db.rows("SELECT started_at, duration_seconds FROM discord_sessions WHERE session_type='voice_call'")
    client = db.rows("SELECT started_at, duration_seconds FROM discord_sessions WHERE session_type='client_open'")
    call_days: dict[str, int] = defaultdict(int)
    for r in call:
        call_days[_local_day(r["started_at"]).isoformat()] += r["duration_seconds"]
    client_days: dict[str, int] = defaultdict(int)
    for r in client:
        client_days[_local_day(r["started_at"]).isoformat()] += r["duration_seconds"]
    today = datetime.now().astimezone().date()
    daily = []
    for i in range(29, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        daily.append({"date": d, "call_seconds": call_days.get(d, 0), "client_seconds": client_days.get(d, 0)})
    total_call = sum(r["duration_seconds"] for r in call)
    return {
        "call_total": total_call,
        "client_total": sum(r["duration_seconds"] for r in client),
        "call_count": len(call),
        "avg_daily_call": int(total_call / len(call_days)) if call_days else 0,
        "longest_call": max((r["duration_seconds"] for r in call), default=0),
        "daily": daily,
    }


def spotify_stats(_p):
    first_artist = "substr(artist_name, 1, instr(artist_name || ', ', ', ') - 1)"
    return {
        "total_ms": db.one("SELECT COALESCE(SUM(duration_ms),0) AS s FROM spotify_plays")["s"],
        "plays": db.one("SELECT COUNT(*) AS n FROM spotify_plays")["n"],
        "top_tracks": db.rows(
            "SELECT track_name, artist_name, COUNT(*) AS plays, SUM(duration_ms) AS ms FROM spotify_plays "
            "GROUP BY track_id ORDER BY plays DESC, ms DESC LIMIT 10"),
        "top_artists": db.rows(
            f"SELECT {first_artist} AS artist, COUNT(*) AS plays, SUM(duration_ms) AS ms FROM spotify_plays "
            "GROUP BY artist ORDER BY ms DESC LIMIT 10"),
        "recent": db.rows("SELECT played_at, track_name, artist_name, duration_ms FROM spotify_plays "
                          "ORDER BY played_at DESC LIMIT 20"),
        "status": integrations.spotify_status(),
        "enabled": db.get_bool("track_spotify"),
    }


def spotify_connect(_p):
    return integrations.spotify_connect()


def spotify_status(_p):
    return integrations.spotify_status()


def spotify_disconnect(_p):
    integrations.spotify_disconnect()
    return {"ok": True}


def spotify_sync(_p):
    try:
        return integrations.spotify_sync()
    except integrations.OfflineError:
        raise UserError("You're offline. Rewind will retry automatically.")
    except integrations.ApiError as e:
        raise UserError(str(e))


def spotify_import_history(p):
    try:
        return integrations.import_spotify_history(p["paths"])
    except (OSError, ValueError) as e:
        raise UserError(f"Couldn't read that file: {e}")


# --------------------------------------------------------------------------
# Export / import
# --------------------------------------------------------------------------
def export_db(p):
    return portability.export_db(p["path"])


def export_json(p):
    return portability.export_json(p["path"])


def inspect_import(p):
    return portability.inspect_file(p["path"])


def import_file(p):
    info = portability.inspect_file(p["path"])
    if not info["ok"]:
        raise UserError(info["error"])
    try:
        if info["kind"] == "json":
            if p.get("mode") == "replace":
                if tracker:
                    with tracker.lock:
                        res = portability.import_json(p["path"], replace=True)
                        tracker.reset()
                else:
                    res = portability.import_json(p["path"], replace=True)
                return {"kind": "json", "mode": "replace", **res}
            return {"kind": "json", "mode": "merge", **portability.import_json(p["path"])}
        if p.get("mode") == "replace":
            if tracker:
                with tracker.lock:
                    res = portability.replace_db(p["path"])
                    tracker.reset()
            else:
                res = portability.replace_db(p["path"])
            return {"kind": "db", "mode": "replace", **res}
        return {"kind": "db", "mode": "merge", **portability.merge_db(p["path"])}
    except ValueError as e:
        raise UserError(str(e))


def wrapped_stats(p):
    """Numbers for the shareable recap card (month or year, local time)."""
    year = int(p.get("year") or datetime.now().year)
    if p.get("period") == "year":
        start_l, end_l = datetime(year, 1, 1), datetime(year + 1, 1, 1)
        label = str(year)
    else:
        month = min(12, max(1, int(p.get("month") or datetime.now().month)))
        start_l = datetime(year, month, 1)
        end_l = datetime(year + (month == 12), month % 12 + 1, 1)
        label = start_l.strftime("%B %Y")
    lo, hi = db.iso(start_l.astimezone()), db.iso(end_l.astimezone())   # naive = local time
    q = db.rows
    games = q("SELECT g.display_name AS name, SUM(s.duration_seconds) AS secs, COUNT(*) AS sessions "
              "FROM game_sessions s JOIN games g ON g.exe_name = s.exe_name "
              "WHERE g.is_ignored = 0 AND s.started_at >= ? AND s.started_at < ? "
              "GROUP BY s.exe_name ORDER BY secs DESC LIMIT 3", (lo, hi))
    game_total = db.one("SELECT COALESCE(SUM(s.duration_seconds),0) AS secs FROM game_sessions s JOIN games g "
                        "ON g.exe_name = s.exe_name WHERE g.is_ignored = 0 AND s.started_at >= ? AND s.started_at < ?",
                        (lo, hi))["secs"]
    calls = db.one("SELECT COALESCE(SUM(duration_seconds),0) AS secs, COUNT(*) AS n FROM discord_sessions "
                   "WHERE session_type = 'voice_call' AND started_at >= ? AND started_at < ?", (lo, hi))
    first_artist = "substr(artist_name, 1, instr(artist_name || ', ', ', ') - 1)"
    artists = q(f"SELECT {first_artist} AS name, SUM(duration_ms) AS ms, COUNT(*) AS plays FROM spotify_plays "
                "WHERE played_at >= ? AND played_at < ? GROUP BY name ORDER BY ms DESC LIMIT 3", (lo, hi))
    track = db.one("SELECT track_name AS name, artist_name AS artist, COUNT(*) AS plays FROM spotify_plays "
                   "WHERE played_at >= ? AND played_at < ? GROUP BY track_id ORDER BY plays DESC LIMIT 1", (lo, hi))
    listened = db.one("SELECT COALESCE(SUM(duration_ms),0) AS ms, COUNT(*) AS plays FROM spotify_plays "
                      "WHERE played_at >= ? AND played_at < ?", (lo, hi))
    done = q("SELECT title, media_type, rating FROM watchlist WHERE status = 'completed' "
             "AND updated_at >= ? AND updated_at < ? ORDER BY updated_at DESC", (lo, hi))
    by_type = {"anime": 0, "movie": 0, "series": 0}
    for d in done:
        by_type[d["media_type"]] = by_type.get(d["media_type"], 0) + 1
    return {
        "label": label, "period": "year" if p.get("period") == "year" else "month",
        "games": {"top": games, "total_seconds": game_total},
        "calls": {"seconds": calls["secs"], "count": calls["n"]},
        "music": {"top_artists": artists, "top_track": track, "ms": listened["ms"], "plays": listened["plays"]},
        "watched": {"total": len(done), "by_type": by_type, "titles": done[:8]},
    }


def save_image(p):
    path = str(p.get("path") or "")
    if not path.lower().endswith(".png"):
        raise UserError("Choose a file name ending in .png")
    data = base64.b64decode(str(p.get("data") or "").split(",")[-1])
    if not data.startswith(b"\x89PNG"):
        raise UserError("That doesn't look like a PNG image.")
    Path(path).write_bytes(data)
    return {"path": path, "bytes": len(data)}


def refresh_metadata(_p):
    try:
        return integrations.refresh_if_due(force=True)
    except integrations.OfflineError:
        raise UserError("You're offline.")
    except integrations.ApiError as e:
        raise UserError(str(e))


def delete_all_data(p):
    if p.get("confirm") != "DELETE":
        raise UserError("Type DELETE to confirm.")
    reset = bool(p.get("reset_settings"))
    if tracker:
        with tracker.lock:
            res = portability.wipe_data(reset)
            tracker.reset()
    else:
        res = portability.wipe_data(reset)
    if reset:
        integrations.spotify_disconnect()
        integrations._sync_state.update(last_sync=None, last_error=None, last_added=0)
    return res


def reset_covers_cache(_p):
    """Public handler: delete the games covers cache and re-queue missing looks."""
    return integrations.reset_covers_cache()


METHODS = {
    name: fn for name, fn in globals().items()
    if callable(fn) and not name.startswith("_") and name not in
    {"defaultdict", "datetime", "timedelta", "Path", "init", "UserError"}
    and getattr(fn, "__module__", None) == __name__
}
