"""Rewind - TMDB / AniList metadata, poster cache, Spotify (PKCE), offline queue."""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

import db

UA = {"User-Agent": "Rewind/0.1 (local personal tracker)"}
TIMEOUT = 15

# --------------------------------------------------------------------------
# SteamGridDB (optional - add your free API key in settings)
# --------------------------------------------------------------------------
STEAMGRIDDB_URL = "https://www.steamgriddb.com/api/v2"
STEAMGRIDDB_SEARCH = f"{STEAMGRIDDB_URL}/search/autocomplete/{{name}}"
STEAMGRIDDB_COVER = f"{STEAMGRIDDB_URL}/grids/game/{{game_id}}"
SPOTIFY_REDIRECT_PORT = 8898
SPOTIFY_REDIRECT_URI = f"http://127.0.0.1:{SPOTIFY_REDIRECT_PORT}/callback"


class OfflineError(Exception):
    """Raised when the network is unreachable (so callers can queue a retry)."""


class ApiError(Exception):
    pass


class SetupError(ApiError):
    """A feature needs something the user hasn't set up yet (e.g. a TMDB key)."""


def _request(method: str, url: str, **kw) -> requests.Response:
    kw.setdefault("timeout", TIMEOUT)
    headers = {**UA, **kw.pop("headers", {})}
    try:
        return requests.request(method, url, headers=headers, **kw)
    except (requests.ConnectionError, requests.Timeout) as e:
        raise OfflineError(str(e)) from e
    except requests.RequestException as e:
        raise ApiError(str(e)) from e


# --------------------------------------------------------------------------
# AniList (public GraphQL, no key)
# --------------------------------------------------------------------------
ANILIST_URL = "https://graphql.anilist.co"
ANILIST_QUERY = """
query ($search: String) {
  Page(perPage: 15) {
    media(search: $search, type: ANIME, sort: SEARCH_MATCH) {
      id
      title { romaji english }
      coverImage { large }
      startDate { year }
      genres
      episodes
      status
      nextAiringEpisode { episode airingAt }
    }
  }
}
"""

# One request can carry up to 50 ids, so the daily check is a single call for a typical list.
ANILIST_BATCH_QUERY = """
query ($ids: [Int], $perPage: Int) {
  Page(perPage: $perPage) {
    media(id_in: $ids, type: ANIME) {
      id
      status
      episodes
      nextAiringEpisode { episode airingAt }
    }
  }
}
"""


def anilist_meta(m: dict) -> dict | None:
    """Airing info from an AniList media object. None when AniList gives no status."""
    status = m.get("status")
    if not status:
        return None
    eps = m.get("episodes") or None
    nxt = m.get("nextAiringEpisode") or {}
    nxt_ep = nxt.get("episode")
    nxt_air_at = None
    if nxt.get("airingAt"):
        nxt_air_at = db.iso(datetime.fromtimestamp(nxt["airingAt"], tz=timezone.utc))
    if status in ("FINISHED", "CANCELLED"):
        return {"airing": 0, "total_episodes": eps, "latest_aired": eps, "next_air_at": None}
    if status == "NOT_YET_RELEASED":
        return {"airing": 1, "total_episodes": eps, "latest_aired": 0, "next_air_at": nxt_air_at}
    # RELEASING / HIATUS: the next episode to air is nxt, so nxt - 1 have aired.
    return {"airing": 1, "total_episodes": eps, "latest_aired": (nxt_ep - 1) if nxt_ep else None, "next_air_at": nxt_air_at}


def search_anilist(query: str) -> list[dict]:
    r = _request("POST", ANILIST_URL,
                 json={"query": ANILIST_QUERY, "variables": {"search": query}})
    if r.status_code != 200:
        raise ApiError(f"AniList returned HTTP {r.status_code}")
    media = r.json().get("data", {}).get("Page", {}).get("media", [])
    out = []
    for m in media:
        title = m["title"].get("english") or m["title"].get("romaji") or "Untitled"
        meta = anilist_meta(m) or {"airing": 0, "total_episodes": m.get("episodes"),
                                   "latest_aired": m.get("episodes")}
        out.append({
            "id": f"anilist:{m['id']}",
            "media_type": "anime",
            "title": title,
            "genres": ", ".join(m.get("genres") or []),
            "release_year": (m.get("startDate") or {}).get("year"),
            "poster_url": (m.get("coverImage") or {}).get("large"),
            **meta,
        })
    return out


# --------------------------------------------------------------------------
# TMDB (user-supplied key; accepts v3 key or v4 read token)
# --------------------------------------------------------------------------
TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/w342"
_genre_cache: dict[str, dict[int, str]] = {}


def _tmdb(path: str, key: str, **params) -> dict:
    headers = {}
    if len(key) > 40:  # v4 read-access token
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    r = _request("GET", TMDB_BASE + path, params=params, headers=headers)
    if r.status_code == 401:
        raise ApiError("TMDB rejected the API key.")
    if r.status_code != 200:
        raise ApiError(f"TMDB returned HTTP {r.status_code}")
    return r.json()


def test_tmdb(key: str) -> dict:
    key = (key or "").strip()
    if not key:
        return {"ok": False, "message": "Enter an API key first."}
    try:
        _tmdb("/configuration", key)
        return {"ok": True, "message": "Connected to TMDB."}
    except OfflineError:
        return {"ok": False, "message": "No internet connection."}
    except ApiError as e:
        return {"ok": False, "message": str(e)}


def _genres(kind: str, key: str) -> dict[int, str]:
    if kind not in _genre_cache:
        data = _tmdb(f"/genre/{kind}/list", key)
        _genre_cache[kind] = {g["id"]: g["name"] for g in data.get("genres", [])}
    return _genre_cache[kind]


def search_tmdb(query: str) -> list[dict]:
    key = (db.get_setting("tmdb_api_key", "") or "").strip()
    if not key:
        raise ApiError("Add your TMDB API key in Settings first.")
    data = _tmdb("/search/multi", key, query=query, include_adult="false")
    out = []
    for m in data.get("results", []):
        kind = m.get("media_type")
        if kind not in ("movie", "tv"):
            continue
        names = _genres(kind, key)
        date_str = m.get("release_date") or m.get("first_air_date") or ""
        out.append({
            "id": f"tmdb:{kind}:{m['id']}",
            "media_type": "movie" if kind == "movie" else "series",
            "title": m.get("title") or m.get("name") or "Untitled",
            "genres": ", ".join(names.get(g, "") for g in m.get("genre_ids", []) if g in names),
            "release_year": int(date_str[:4]) if date_str[:4].isdigit() else None,
            "poster_url": TMDB_IMG + m["poster_path"] if m.get("poster_path") else None,
            "total_episodes": 1 if kind == "movie" else None,
        })
    return out[:15]


def tmdb_tv_meta(d: dict) -> dict | None:
    """Airing info from a TMDB /tv/{id} response. None when TMDB gives no status."""
    status = d.get("status") or ""
    if not status:
        return None
    if status in ("Ended", "Canceled"):
        n = d.get("number_of_episodes") or None
        return {"airing": 0, "total_episodes": n, "latest_aired": n, "next_air_at": None}
    # Still running: the final count is not known, so count what has actually aired.
    last = d.get("last_episode_to_air") or {}
    last_season = int(last.get("season_number") or 0)
    aired = 0
    if last_season >= 1:
        earlier = sum(int(x.get("episode_count") or 0) for x in (d.get("seasons") or [])
                      if 1 <= int(x.get("season_number") or 0) < last_season)
        aired = earlier + int(last.get("episode_number") or 0)
    nxt_air_at = (d.get("next_episode_to_air") or {}).get("air_date") or None
    return {"airing": 1, "total_episodes": None, "latest_aired": aired, "next_air_at": nxt_air_at}


def _enrich_tmdb_tv(item: dict) -> dict:
    """Fetch airing status, episode total (if final) and latest aired episode for a series."""
    key = (db.get_setting("tmdb_api_key", "") or "").strip()
    if not key:
        return item
    tv_id = item["id"].split(":")[-1]
    try:
        meta = tmdb_tv_meta(_tmdb(f"/tv/{tv_id}", key))
        if meta:
            item.update(meta)
    except (OfflineError, ApiError):
        pass
    return item


def search_media(query: str, source: str = "all") -> dict:
    results, errors = [], []
    if source in ("all", "anilist"):
        try:
            results += search_anilist(query)
        except OfflineError:
            errors.append("No internet connection - AniList search needs the network.")
        except ApiError as e:
            errors.append(str(e))
    if source in ("all", "tmdb") and db.get_bool("enable_tmdb"):
        try:
            results += search_tmdb(query)
        except OfflineError:
            errors.append("No internet connection - TMDB search needs the network.")
        except ApiError as e:
            errors.append(str(e))
    return {"results": results, "errors": errors}


# --------------------------------------------------------------------------
# Watchlist add + poster cache
# --------------------------------------------------------------------------
def add_to_watchlist(item: dict, status: str = "plan_to_watch") -> dict:
    if item["id"].startswith("tmdb:tv:") and item.get("latest_aired") is None:
        item = _enrich_tmdb_tv(dict(item))
    c = db.conn()
    existing = c.execute("SELECT id FROM watchlist WHERE id = ?", (item["id"],)).fetchone()
    if existing:
        return {"added": False, "id": item["id"]}
    total = item.get("total_episodes")
    # Added as "Completed": everything that exists (or has aired so far) counts as watched.
    progress = (total or item.get("latest_aired") or 0) if status == "completed" else 0
    lowest = c.execute("SELECT MIN(sort_order) FROM watchlist").fetchone()[0]
    c.execute(
        "INSERT INTO watchlist(id, media_type, title, genres, release_year, poster_url, "
        "status, progress, total_episodes, airing, latest_aired, next_air_at, sort_order, added_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (item["id"], item["media_type"], item["title"], item.get("genres"),
         item.get("release_year"), item.get("poster_url"), status, progress,
         total, 1 if item.get("airing") else 0, item.get("latest_aired"),
         item.get("next_air_at"),
         None if lowest is None else lowest - 1, db.now_iso(), db.now_iso()))
    c.commit()
    if item.get("poster_url"):
        try:
            cache_poster(item["id"], item["poster_url"])
        except OfflineError:
            queue_task("download_poster", {"id": item["id"], "url": item["poster_url"]})
        except ApiError:
            pass
    return {"added": True, "id": item["id"]}


def cache_poster(item_id: str, url: str) -> str:
    target = db.posters_dir() / f"{db.sanitize_id(item_id)}.jpg"
    if target.exists() and target.stat().st_size > 0:  # already cached: no network at all
        c = db.conn()
        c.execute("UPDATE watchlist SET local_poster_path = ? WHERE id = ?", (str(target), item_id))
        c.commit()
        return str(target)
    r = _request("GET", url, stream=True)
    if r.status_code != 200 or "image" not in r.headers.get("Content-Type", ""):
        raise ApiError(f"Poster download failed (HTTP {r.status_code})")
    target = db.posters_dir() / f"{db.sanitize_id(item_id)}.jpg"
    tmp = target.with_suffix(".part")
    with open(tmp, "wb") as f:
        for chunk in r.iter_content(65536):
            f.write(chunk)
    os.replace(tmp, target)
    c = db.conn()
    c.execute("UPDATE watchlist SET local_poster_path = ? WHERE id = ?", (str(target), item_id))
    c.commit()
    return str(target)


# --------------------------------------------------------------------------
# Daily airing-info refresh
# --------------------------------------------------------------------------
META_INTERVAL = timedelta(hours=24)


def _refresh_candidates() -> list[dict]:
    """Only anime/series you are watching or plan to watch that are airing or lack a count.

    Rows saved by older versions have no airing info yet (latest_aired is NULL), so they get one
    catch-up check; after that finished shows drop out of this list.
    """
    return db.rows(
        "SELECT id, media_type, status, progress, total_episodes, airing, latest_aired, next_air_at FROM watchlist "
        "WHERE media_type IN ('anime', 'series') AND status IN ('watching', 'plan_to_watch') "
        "AND (airing = 1 OR total_episodes IS NULL OR latest_aired IS NULL)")


def _apply_meta(row: dict, meta: dict) -> str:
    """Store fresh airing info. Returns '', 'updated' or 'completed'. Never lowers progress."""
    airing = 1 if meta["airing"] else 0
    total = meta["total_episodes"]
    if total is None and not airing:
        total = row["total_episodes"]           # finished but no count given: keep what we had
    progress = row["progress"] or 0
    latest = meta["latest_aired"] if meta["latest_aired"] is not None else row["latest_aired"]
    if latest is not None or progress:
        latest = max(latest or 0, progress)     # you may already be ahead of stale data
    next_air_at = meta.get("next_air_at")
    status = row["status"]
    # Finished airing and you are on the final episode -> now it really is complete.
    if not airing and total and progress >= total and status == "watching":
        status = "completed"
    changed = (airing, total, latest, next_air_at, status) != (row["airing"] or 0, row["total_episodes"],
                                                               row["latest_aired"], row["next_air_at"], row["status"])
    if not changed:
        return ""
    c = db.conn()
    if status != row["status"]:
        c.execute("UPDATE watchlist SET airing=?, total_episodes=?, latest_aired=?, next_air_at=?, status=?, "
                  "updated_at=? WHERE id=?", (airing, total, latest, next_air_at, status, db.now_iso(), row["id"]))
    else:  # metadata only: leave updated_at alone so ordering and "this week" stay meaningful
        c.execute("UPDATE watchlist SET airing=?, total_episodes=?, latest_aired=?, next_air_at=? WHERE id=?",
                  (airing, total, latest, next_air_at, row["id"]))
    c.commit()
    return "completed" if status != row["status"] else "updated"


def refresh_airing_metadata() -> dict:
    rows = _refresh_candidates()
    out = {"candidates": len(rows), "anime_requests": 0, "series_requests": 0, "updated": 0, "completed": 0}

    def tally(result: str) -> None:
        if result:
            out["updated"] += 1
        if result == "completed":
            out["completed"] += 1

    # Anime: one batched GraphQL request per 50 titles.
    anime = [r for r in rows if r["media_type"] == "anime" and r["id"].startswith("anilist:")]
    for i in range(0, len(anime), 50):
        chunk = anime[i:i + 50]
        ids = [int(r["id"].split(":", 1)[1]) for r in chunk]
        resp = _request("POST", ANILIST_URL, json={"query": ANILIST_BATCH_QUERY,
                                                   "variables": {"ids": ids, "perPage": 50}})
        out["anime_requests"] += 1
        if resp.status_code != 200:
            raise ApiError(f"AniList returned HTTP {resp.status_code}")
        media = {m["id"]: m for m in (resp.json().get("data") or {}).get("Page", {}).get("media", [])}
        for row in chunk:
            m = media.get(int(row["id"].split(":", 1)[1]))
            meta = anilist_meta(m) if m else None
            if meta:
                tally(_apply_meta(row, meta))

    # Series: TMDB has no batch endpoint, so one small request per title that qualifies.
    key = (db.get_setting("tmdb_api_key", "") or "").strip()
    if db.get_bool("enable_tmdb") and key:
        for row in (r for r in rows if r["media_type"] == "series" and r["id"].startswith("tmdb:tv:")):
            try:
                data = _tmdb(f"/tv/{row['id'].split(':')[-1]}", key)
            except ApiError as e:
                if "rejected" in str(e):        # bad key: don't try every title
                    break
                continue
            out["series_requests"] += 1
            meta = tmdb_tv_meta(data)
            if meta:
                tally(_apply_meta(row, meta))
    return out


def _needs_air_date_backfill() -> bool:
    """True while airing titles lack a next-air date, until the first backfill attempt.

    One-shot: the ``air_date_backfill`` marker stops a title whose date the API never
    provides from keeping the 24-hour gate bypassed forever.
    """
    return (db.get_setting("air_date_backfill") != "done"
            and db.one("SELECT 1 FROM watchlist WHERE airing = 1 AND next_air_at IS NULL LIMIT 1") is not None)


def refresh_if_due(force: bool = False) -> dict | None:
    """Run the refresh at most once per 24 hours. Offline -> raises, and tries again later.

    While any airing title is missing its next-air date (a fresh install), the 24-hour
    gate is bypassed so the countdown backfills on the next launch rather than waiting a day.
    """
    last = db.get_setting("meta_refreshed_at")
    if last and not force:
        try:
            if db.utcnow() - db.parse_iso(last) < META_INTERVAL and not _needs_air_date_backfill():
                return None
        except ValueError:
            pass
    result = refresh_airing_metadata()
    db.set_setting("meta_refreshed_at", db.now_iso())
    if _needs_air_date_backfill():          # some dates still unknown: stop bypassing
        db.set_setting("air_date_backfill", "done")
    return result


def refresh_one(row: dict) -> str:
    """Refresh a single anime/series on demand. Returns 'updated', 'completed' or 'unchanged'."""
    item_id = row["id"]
    if item_id.startswith("anilist:"):
        resp = _request("POST", ANILIST_URL, json={"query": ANILIST_BATCH_QUERY,
                                                   "variables": {"ids": [int(item_id.split(":", 1)[1])], "perPage": 1}})
        if resp.status_code != 200:
            raise ApiError(f"AniList returned HTTP {resp.status_code}")
        media = (resp.json().get("data") or {}).get("Page", {}).get("media", [])
        meta = anilist_meta(media[0]) if media else None
    elif item_id.startswith("tmdb:tv:"):
        key = (db.get_setting("tmdb_api_key", "") or "").strip()
        if not key:
            raise ApiError("Add your TMDB API key in Settings first.")
        meta = tmdb_tv_meta(_tmdb(f"/tv/{item_id.split(':')[-1]}", key))
    else:
        raise ApiError("This title can't be refreshed.")
    if not meta:
        raise ApiError("No up-to-date information is available for this title right now.")
    return _apply_meta(row, meta) or "unchanged"


# --------------------------------------------------------------------------
# Title details for the popup: fetched live, merged into ONE shape, never saved
# --------------------------------------------------------------------------
ANILIST_DETAIL_QUERY = """
query ($id: Int) {
  Media(id: $id, type: ANIME) {
    id
    siteUrl
    title { romaji english native }
    description(asHtml: false)
    format
    status
    episodes
    duration
    season
    seasonYear
    source
    countryOfOrigin
    startDate { year month day }
    genres
    averageScore
    trailer { id site }
    studios(isMain: true) { nodes { name } }
    nextAiringEpisode { airingAt episode }
    tags { name rank isMediaSpoiler isGeneralSpoiler }
    characters(role: MAIN, sort: [RELEVANCE], perPage: 8) {
      edges {
        node { name { full } }
        voiceActors(language: JAPANESE) { name { full } }
      }
    }
  }
}
"""

_STATUS_ANILIST = {"FINISHED": "finished", "RELEASING": "airing", "NOT_YET_RELEASED": "upcoming",
                   "CANCELLED": "cancelled", "HIATUS": "hiatus"}
_STATUS_TMDB = {"Released": "finished", "Ended": "finished", "Returning Series": "airing",
                "In Production": "upcoming", "Planned": "upcoming", "Pilot": "upcoming",
                "Post Production": "upcoming", "Rumored": "upcoming", "Canceled": "cancelled"}


def _clean_text(raw: str | None) -> str | None:
    """Plain text from AniList/TMDB descriptions (drops HTML tags and AniList spoiler blocks)."""
    if not raw:
        return None
    t = re.sub(r"~!.*?!~", "", raw, flags=re.S)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t or None


def _pretty(enum_value: str | None) -> str | None:
    return enum_value.replace("_", " ").title() if enum_value else None


def _ymd(parts: dict | None) -> str | None:
    p = parts or {}
    if not p.get("year"):
        return None
    out = f"{p['year']:04d}"
    if p.get("month"):
        out += f"-{p['month']:02d}"
        if p.get("day"):
            out += f"-{p['day']:02d}"
    return out


def _blank_details(source: str, link_label: str, url: str) -> dict:
    """Every title gets exactly these fields, whatever service the data came from."""
    return {
        "source": source, "link": {"label": link_label, "url": url},
        "title": None, "original_title": None, "synopsis": None, "genres": [],
        "score": None, "release_date": None, "status": None, "runtime_minutes": None,
        "episodes": None, "next_episode": None, "studios": [], "countries": [],
        "cast": [], "trailer_url": None,
        "anime": None,        # the only part that may differ: things only AniList has
    }


def anilist_details(m: dict) -> dict:
    d = _blank_details("anilist", "AniList", m.get("siteUrl") or f"https://anilist.co/anime/{m['id']}")
    t = m.get("title") or {}
    d["title"] = t.get("english") or t.get("romaji")
    native = t.get("native")
    d["original_title"] = native if native and native != d["title"] else None
    d["synopsis"] = _clean_text(m.get("description"))
    d["genres"] = m.get("genres") or []
    avg = m.get("averageScore")
    d["score"] = round(avg / 10, 1) if avg else None
    d["release_date"] = _ymd(m.get("startDate"))
    d["status"] = _STATUS_ANILIST.get(m.get("status") or "")
    d["runtime_minutes"] = m.get("duration") or None
    meta = anilist_meta(m)
    if meta and m.get("format") != "MOVIE":
        d["episodes"] = {"total": meta["total_episodes"], "aired": meta["latest_aired"]}
    nxt = m.get("nextAiringEpisode")
    if nxt and nxt.get("airingAt"):
        when = db.iso(datetime.fromtimestamp(nxt["airingAt"], tz=timezone.utc))
        d["next_episode"] = {"number": nxt.get("episode"), "air_date": when}
    d["studios"] = [n["name"] for n in (m.get("studios") or {}).get("nodes", []) if n.get("name")][:3]
    d["countries"] = [m["countryOfOrigin"]] if m.get("countryOfOrigin") else []
    for edge in (m.get("characters") or {}).get("edges", []):
        character = ((edge.get("node") or {}).get("name") or {}).get("full")
        actors = edge.get("voiceActors") or []
        actor = ((actors[0].get("name") or {}).get("full")) if actors else None
        if character or actor:
            d["cast"].append({"person": actor or character, "role": character if actor else None})
    tr = m.get("trailer") or {}
    if tr.get("id") and tr.get("site") == "youtube":
        d["trailer_url"] = f"https://www.youtube.com/watch?v={tr['id']}"
    elif tr.get("id") and tr.get("site") == "dailymotion":
        d["trailer_url"] = f"https://www.dailymotion.com/video/{tr['id']}"
    season = f"{_pretty(m.get('season'))} {m.get('seasonYear')}" if m.get("season") and m.get("seasonYear") else None
    tags = [x["name"] for x in sorted(m.get("tags") or [], key=lambda x: -(x.get("rank") or 0))
            if not x.get("isMediaSpoiler") and not x.get("isGeneralSpoiler")][:6]
    romaji = t.get("romaji")
    d["anime"] = {
        "format": {"TV": "TV series", "TV_SHORT": "TV short"}.get(m.get("format") or "", _pretty(m.get("format"))),
        "source": _pretty(m.get("source")),
        "season": season,
        "romaji": romaji if romaji and romaji not in (d["title"], native) else None,
        "tags": tags,
    }
    return d


def _tmdb_abs_episode(d: dict, season: int, episode: int) -> int:
    """Season-relative TMDB episode number -> the running count Rewind uses for progress."""
    earlier = sum(int(x.get("episode_count") or 0) for x in (d.get("seasons") or [])
                  if 1 <= int(x.get("season_number") or 0) < season)
    return earlier + episode


def tmdb_details(d: dict, kind: str) -> dict:
    url = f"https://www.themoviedb.org/{kind}/{d['id']}"
    out = _blank_details("tmdb", "TMDB", url)
    is_tv = kind == "tv"
    out["title"] = d.get("name") if is_tv else d.get("title")
    original = d.get("original_name") if is_tv else d.get("original_title")
    out["original_title"] = original if original and original != out["title"] else None
    out["synopsis"] = _clean_text(d.get("overview"))
    out["genres"] = [g["name"] for g in d.get("genres") or [] if g.get("name")]
    if d.get("vote_count") and d.get("vote_average"):
        out["score"] = round(float(d["vote_average"]), 1)
    out["release_date"] = (d.get("first_air_date") if is_tv else d.get("release_date")) or None
    out["status"] = _STATUS_TMDB.get(d.get("status") or "")
    runtimes = d.get("episode_run_time") or []
    out["runtime_minutes"] = ((runtimes[0] if runtimes else None) or (d.get("last_episode_to_air") or {}).get("runtime")
                              if is_tv else d.get("runtime")) or None
    if is_tv:
        meta = tmdb_tv_meta(d)
        if meta:
            out["episodes"] = {"total": meta["total_episodes"], "aired": meta["latest_aired"]}
        nxt = d.get("next_episode_to_air")
        if nxt and nxt.get("air_date"):
            out["next_episode"] = {"number": _tmdb_abs_episode(d, int(nxt.get("season_number") or 1), int(nxt.get("episode_number") or 1)),
                                   "air_date": nxt["air_date"]}
    out["studios"] = [c["name"] for c in d.get("production_companies") or [] if c.get("name")][:3]
    out["countries"] = (d.get("origin_country") or [])[:2] if is_tv else \
        [c["iso_3166_1"] for c in d.get("production_countries") or [] if c.get("iso_3166_1")][:2]
    out["cast"] = [{"person": c["name"], "role": c.get("character") or None}
                   for c in (d.get("credits") or {}).get("cast", [])[:8] if c.get("name")]
    vids = [v for v in (d.get("videos") or {}).get("results", [])
            if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("key")]
    vids.sort(key=lambda v: not v.get("official"))
    if vids:
        out["trailer_url"] = f"https://www.youtube.com/watch?v={vids[0]['key']}"
    return out


def fetch_details(row: dict) -> dict:
    """Live details for one watchlist title. Nothing is written anywhere."""
    item_id = row["id"]
    if item_id.startswith("anilist:"):
        resp = _request("POST", ANILIST_URL, json={"query": ANILIST_DETAIL_QUERY,
                                                   "variables": {"id": int(item_id.split(":", 1)[1])}})
        if resp.status_code == 404:
            raise ApiError("AniList no longer lists this title.")
        if resp.status_code != 200:
            raise ApiError(f"AniList returned HTTP {resp.status_code}")
        media = (resp.json().get("data") or {}).get("Media")
        if not media:
            raise ApiError("AniList no longer lists this title.")
        return anilist_details(media)
    if item_id.startswith(("tmdb:movie:", "tmdb:tv:")):
        _, kind, tmdb_id = item_id.split(":")
        key = (db.get_setting("tmdb_api_key", "") or "").strip()
        if not db.get_bool("enable_tmdb") or not key:
            raise SetupError("Details for movies and series come from TMDB. Turn on TMDB in Settings and add your API key.")
        try:
            data = _tmdb(f"/{kind}/{tmdb_id}", key, append_to_response="credits,videos")
        except ApiError as e:
            if "404" in str(e):
                raise ApiError("TMDB no longer lists this title.")
            raise
        return tmdb_details(data, kind)
    raise ApiError("There are no online details for this title.")


# --------------------------------------------------------------------------
# Game cover art (Steam's public store search - no key, with GOG's keyless catalog as a fallback)
# --------------------------------------------------------------------------
STEAM_SEARCH = "https://store.steampowered.com/api/storesearch/"
STEAM_DETAILS = "https://store.steampowered.com/api/appdetails"
STEAM_HEADER = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{id}/header.jpg"
COVER_RETRY_AFTER = 24 * 86400   # a game Steam doesn't know is searched again after 24 hours


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def pick_steam_match(name: str, items: list[dict]) -> dict | None:
    """Best store match for a game name, or None when nothing is close enough."""
    want = _norm_name(name)
    best, best_score = None, 0.0
    for it in items:
        if it.get("type") not in (None, "app"):      # skip DLC, bundles, soundtracks
            continue
        got = _norm_name(it.get("name", ""))
        if got == want:
            score = 1.0
        elif re.findall(r"\d+", got) != re.findall(r"\d+", want):
            continue                      # "Hades" vs "Hades 2": different game
        else:
            score = SequenceMatcher(None, want, got).ratio()
        if score > best_score:
            best, best_score = it, score
    return best if best is not None and best_score >= 0.9 else None


def _cover_file(exe_name: str):
    return db.covers_dir() / f"{db.sanitize_id(exe_name)}.jpg"


def _custom_files(exe_name: str) -> list:
    return sorted(db.covers_dir().glob(f"{db.sanitize_id(exe_name)}.custom-*.jpg"))


def has_custom_cover(exe_name: str) -> bool:
    return bool(_custom_files(exe_name))


def cover_path(exe_name: str) -> str | None:
    """A picture you chose always wins over the Steam one."""
    custom = _custom_files(exe_name)
    if custom:
        return str(custom[-1])
    f = _cover_file(exe_name)
    return str(f) if f.exists() and f.stat().st_size > 0 else None


MAX_COVER_BYTES = 40 * 1024 * 1024


def set_custom_cover(exe_name: str, source: str) -> str:
    """Save a picture you chose for a game. Steam lookups never touch or replace it."""
    src = Path(source)
    if not src.is_file():
        raise ApiError("That file couldn't be found.")
    if src.stat().st_size > MAX_COVER_BYTES:
        raise ApiError("That image is too large (40 MB maximum).")
    raw = src.read_bytes()
    out = db.covers_dir() / f"{db.sanitize_id(exe_name)}.custom-{int(time.time() * 1000)}.jpg"
    try:
        from PIL import Image, ImageOps          # resize + normalise to a light JPEG
    except ImportError:
        Image = None
    if Image is not None:
        try:
            import io
            with Image.open(io.BytesIO(raw)) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((1000, 1000))
                if im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGBA")
                    flat = Image.new("RGB", im.size, (24, 27, 41))
                    flat.paste(im, mask=im.split()[-1])
                    im = flat
                else:
                    im = im.convert("RGB")
                im.save(out, "JPEG", quality=88, optimize=True)
        except Exception:
            out.unlink(missing_ok=True)
            raise ApiError("That file isn't an image Rewind can read. Try a PNG, JPG or WebP picture.")
    else:                                         # no image library available: accept common formats as-is
        if not (raw[:3] == b"\xff\xd8\xff" or raw[:8] == b"\x89PNG\r\n\x1a\n" or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")):
            raise ApiError("Please choose a PNG, JPG or WebP picture.")
        if len(raw) > 6 * 1024 * 1024:
            raise ApiError("That image is too large (6 MB maximum).")
        out.write_bytes(raw)
    for old in _custom_files(exe_name):           # keep only the newest
        if old != out:
            old.unlink(missing_ok=True)
    return str(out)


def clear_custom_cover(exe_name: str) -> None:
    for f in _custom_files(exe_name):
        f.unlink(missing_ok=True)


def delete_covers(exe_name: str) -> None:
    """Remove every picture and pending Steam lookup for a game (used when it is deleted)."""
    clear_custom_cover(exe_name)
    f = _cover_file(exe_name)
    f.unlink(missing_ok=True)
    f.with_suffix(".none").unlink(missing_ok=True)
    c = db.conn()
    for r in c.execute("SELECT id, payload FROM offline_queue WHERE task_type = 'fetch_cover'"):
        if json.loads(r["payload"]).get("exe_name") == exe_name:
            c.execute("DELETE FROM offline_queue WHERE id = ?", (r["id"],))
    c.commit()


def reset_covers_cache() -> dict:
    """Delete the auto-fetched games covers cache and re-queue missing covers.

    Removes all .jpg and .none markers from the covers directory (preserving
    .custom-*.jpg user-picked covers), clears pending fetch_cover queue items,
    and re-queues games that are missing covers.

    Returns a summary dict with counts.
    """
    c = db.conn()
    covers_dir = db.covers_dir()
    if not covers_dir.exists():
        return {"deleted_jpg": 0, "deleted_none": 0, "requeued": 0}

    # Collect custom file names to preserve (any file with ".custom-" in the name)
    custom_names = set()
    for f in covers_dir.glob("*.custom-*.jpg"):
        custom_names.add(f.name)

    deleted_jpg = 0
    deleted_none = 0

    # Delete auto-fetched covers and .none markers; preserve .custom-*.jpg
    for f in list(covers_dir.iterdir()):
        if not f.is_file():
            continue
        name = f.name

        # Delete .none markers
        if name.endswith(".none"):
            f.unlink(missing_ok=True)
            deleted_none += 1
            continue

        # Delete .jpg files that are NOT custom covers
        if name.endswith(".jpg") and ".custom-" not in name:
            # This is an auto-fetched cover; skip if somehow it's a custom we missed
            if name not in custom_names:
                f.unlink(missing_ok=True)
                deleted_jpg += 1

    # Clear pending fetch_cover queue items
    c.execute("DELETE FROM offline_queue WHERE task_type = 'fetch_cover'")
    c.commit()

    # Re-queue missing covers
    requeued = queue_missing_covers(limit=100)

    return {"deleted_jpg": deleted_jpg, "deleted_none": deleted_none, "requeued": requeued}


def search_steamgriddb(name: str, api_key: str | None = None) -> list[dict] | None:
    """Search SteamGridDB for a game. Returns list of matches or None on error."""
    if api_key is None:
        return None
    headers = {"Authorization": f"Bearer {api_key}"}
    url = STEAMGRIDDB_SEARCH.format(name=name)
    try:
        r = _request("GET", url, headers=headers)
        data = r.json().get("data") or []
        # SteamGridDB v2 returns a list of matching games; pick the first verified Steam match
        for item in data:
            if item.get("types") and "steam" in item["types"]:
                return [item]
        return data[:1] or None
    except (OfflineError, ApiError):
        return None


def steamgriddb_cover(game_id: int, api_key: str) -> str | None:
    """Fetch the grid/covers for a SteamGridDB game ID. Returns image URL or None."""
    headers = {"Authorization": f"Bearer {api_key}"}
    url = STEAMGRIDDB_COVER.format(game_id=game_id)
    try:
        r = _request("GET", url, headers=headers)
        data = r.json().get("data") or []
        # Return the first grid image found; look for style="grid" or highest score
        # Grid items have: url, thumb, style, score, width, height
        for item in data:
            if item.get("style") == "grid":
                return item.get("url")
            if item.get("style") == "white_logo":
                return item.get("url")
        # Fall back to any item with a url
        if data:
            return data[0].get("url")
        return None
    except (OfflineError, ApiError):
        return None


def _save_image(url: str, dest) -> bool:
    r = _request("GET", url, stream=True)
    if r.status_code != 200 or "image" not in r.headers.get("Content-Type", ""):
        return False
    tmp = dest.with_suffix(".part")
    with open(tmp, "wb") as f:
        for chunk in r.iter_content(65536):
            f.write(chunk)
    os.replace(tmp, dest)
    return True


def _steam_cover(name: str, target) -> tuple:
    """Search Steam and cache its header image. Returns (saved, candidates):
    candidates is True when Steam had results but none were close enough (a definite
    miss), False when the search came back empty (inconclusive), and None when a match
    was found but the image could not be downloaded (inconclusive)."""
    resp = _request("GET", STEAM_SEARCH, params={"term": name, "l": "english", "cc": "US"})
    if resp.status_code != 200:
        raise ApiError(f"Steam returned HTTP {resp.status_code}")
    items = resp.json().get("items") or []
    match = pick_steam_match(name, items)
    if not match:
        return False, bool(items)
    app_id = match.get("id") or match.get("appid")
    for url in [u for u in [match.get("header_image"), STEAM_HEADER.format(id=app_id)] if u]:
        if _save_image(url, target):
            return True, None
    # Fall back to the official app-details record, then the small capsule from the search result.
    det = _request("GET", STEAM_DETAILS, params={"appids": app_id, "filters": "basic"})
    if det.status_code == 200:
        data = (det.json().get(str(app_id)) or {}).get("data") or {}
        if data.get("header_image") and _save_image(data["header_image"], target):
            return True, None
    tiny = match.get("tiny_image")
    if tiny and _save_image(tiny, target):
        return True, None
    return False, None


def fetch_cover(exe_name: str, force: bool = False) -> str:
    """Find a game's cover art - Steam only - and cache it.
    A game saved as eldenring.exe will still be searched as "Elden Ring" in the Steam API
    because the DB stores display_name separately (without .exe)."""
    game = db.one("SELECT display_name, is_ignored FROM games WHERE exe_name = ?", (exe_name,))
    if not game or game["is_ignored"]:
        return "skipped"
    if has_custom_cover(exe_name):
        return "custom"                       # your picture is final; no source replaces it
    target = _cover_file(exe_name)
    if force:
        target.unlink(missing_ok=True)        # clear any saved cover so Steam is asked again
    if cover_path(exe_name):
        return "cached"                                   # never downloaded twice
    # Try Steam; an unreachable source is just skipped (leaves nothing behind, retried later).
    try:
        saved, candidates = _steam_cover(game["display_name"], target)
    except OfflineError:
        return "none"                                   # offline: nothing saved, retried later
    except ApiError as e:
        return "none"                                   # Steam error: nothing saved, retried later
    if saved:
        return "saved"
    # Steam didn't find anything - try SteamGridDB if enabled and an API key is set
    sg_key = db.get_setting("steamgriddb_api_key", "")
    if db.get_bool("enable_steamgriddb") and sg_key:
        try:
            # Search SteamGridDB for the game by name
            sg_results = search_steamgriddb(game["display_name"], sg_key)
            if sg_results:
                # Find the best match and get a cover
                for sg_item in sg_results:
                    game_id = sg_item.get("id")
                    if game_id:
                        # Fetch cover for this game_id
                        cover_url = steamgriddb_cover(int(game_id), sg_key)
                        if cover_url:
                            # Save the cover image
                            if _save_image(cover_url, target):
                                return "saved"
                            break
            # If we got here, SteamGridDB didn't yield a savable image
            return "none"
        except (OfflineError, ApiError, Exception):
            # SteamGridDB error - just leave it, retry later
            return "none"
    # nothing found and nothing inconclusive to remember: leave no marker at all
    return "none"


def queue_cover(exe_name: str, force: bool = False) -> None:
    c = db.conn()
    for r in c.execute("SELECT payload FROM offline_queue WHERE task_type = 'fetch_cover'"):
        if json.loads(r["payload"]).get("exe_name") == exe_name:
            return
    c.execute("INSERT INTO offline_queue(task_type, payload, created_at) VALUES (?,?,?)",
              ("fetch_cover", json.dumps({"exe_name": exe_name, "force": force}), db.now_iso()))
    c.commit()


def queue_missing_covers(limit: int = 20) -> int:
    """Queue a cover lookup for games that have none (and no picture you chose).
    Misses leave no marker behind, so the 30-minute backfill simply searches again
    the next time it runs (a missed game is re-searched within a day)."""
    queued = 0
    for g in db.rows("SELECT exe_name FROM games WHERE is_ignored = 0"):
        if queued >= limit:
            break
        exe = g["exe_name"]
        if has_custom_cover(exe) or cover_path(exe):
            continue
        queue_cover(exe)
        queued += 1
    return queued


# --------------------------------------------------------------------------
# Offline queue
# --------------------------------------------------------------------------
MAX_RETRIES = 12


def queue_task(task_type: str, payload: dict) -> None:
    c = db.conn()
    if task_type == "spotify_sync":
        if c.execute("SELECT 1 FROM offline_queue WHERE task_type = 'spotify_sync'").fetchone():
            return
    c.execute("INSERT INTO offline_queue(task_type, payload, created_at) VALUES (?,?,?)",
              (task_type, json.dumps(payload), db.now_iso()))
    c.commit()


def process_queue() -> int:
    """Retry queued jobs with exponential backoff. Returns jobs completed."""
    c = db.conn()
    done = 0
    now = db.utcnow()
    for row in c.execute("SELECT * FROM offline_queue ORDER BY id").fetchall():
        wait_minutes = min(2 ** row["retry_count"] - 1, 360)
        if now < db.parse_iso(row["created_at"]) + timedelta(minutes=wait_minutes):
            continue
        payload = json.loads(row["payload"])
        try:
            if row["task_type"] == "download_poster":
                exists = c.execute("SELECT 1 FROM watchlist WHERE id = ?",
                                   (payload["id"],)).fetchone()
                if exists:
                    cache_poster(payload["id"], payload["url"])
            elif row["task_type"] == "spotify_sync":
                spotify_sync(queue_on_failure=False)
            elif row["task_type"] == "fetch_cover":
                fetch_cover(payload["exe_name"], bool(payload.get("force")))
                time.sleep(0.4)           # be polite to Steam when many are queued
            c.execute("DELETE FROM offline_queue WHERE id = ?", (row["id"],))
            done += 1
        except OfflineError:
            _bump(row)
            break  # still offline - stop hammering
        except ApiError:
            _bump(row)
        c.commit()
    return done


def _bump(row) -> None:
    c = db.conn()
    if row["retry_count"] + 1 >= MAX_RETRIES:
        c.execute("DELETE FROM offline_queue WHERE id = ?", (row["id"],))
    else:
        c.execute("UPDATE offline_queue SET retry_count = retry_count + 1 WHERE id = ?",
                  (row["id"],))
    c.commit()


# --------------------------------------------------------------------------
# Spotify (OAuth 2.0 PKCE, no client secret)
# --------------------------------------------------------------------------
SPOTIFY_AUTH = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN = "https://accounts.spotify.com/api/token"
SPOTIFY_RECENT = "https://api.spotify.com/v1/me/player/recently-played"

_connect_state: dict = {"phase": "idle", "message": ""}
_connect_lock = threading.Lock()
_sync_state: dict = {"last_sync": None, "last_error": None, "last_added": 0}


def _spotify_client_id() -> str:
    cid = (db.get_setting("spotify_client_id", "") or "").strip()
    if not cid:
        raise ApiError("Add your Spotify Client ID in Settings first.")
    return cid


def spotify_status() -> dict:
    return {
        "connected": bool(db.get_setting("spotify_refresh_token")),
        "connect_phase": _connect_state["phase"],
        "connect_message": _connect_state["message"],
        "redirect_uri": SPOTIFY_REDIRECT_URI,
        **_sync_state,
    }


def spotify_disconnect() -> None:
    for k in ("spotify_access_token", "spotify_refresh_token", "spotify_expires_at"):
        db.delete_setting(k)
    _connect_state.update(phase="idle", message="")


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def spotify_connect() -> dict:
    """Open the browser for PKCE login and wait for the loopback redirect in the background."""
    client_id = _spotify_client_id()
    with _connect_lock:
        if _connect_state["phase"] == "waiting":
            return {"started": False, "message": "Already waiting for Spotify login."}
        _connect_state.update(phase="waiting", message="Waiting for you to approve in the browser...")
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    url = SPOTIFY_AUTH + "?" + urlencode({
        "client_id": client_id, "response_type": "code",
        "redirect_uri": SPOTIFY_REDIRECT_URI, "scope": "user-read-recently-played",
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state,
    })
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != "/callback":
                self.send_response(404); self.end_headers(); return
            ok = q.get("state", [""])[0] == state and "code" in q
            result["code"] = q.get("code", [None])[0] if ok else None
            result["error"] = q.get("error", ["Login was cancelled or failed."])[0] if not ok else None
            body = ("<html><body style='font-family:sans-serif;padding:3rem'>"
                    f"<h2>{'Spotify connected' if ok else 'Spotify login failed'}</h2>"
                    "<p>You can close this tab and return to Rewind.</p></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):  # silence
            pass

    def run():
        server = None
        try:
            server = HTTPServer(("127.0.0.1", SPOTIFY_REDIRECT_PORT), Handler)
            server.timeout = 1
            deadline = time.time() + 180
            while time.time() < deadline and not result:
                server.handle_request()
            if not result:
                raise ApiError("Timed out waiting for Spotify login.")
            if not result.get("code"):
                raise ApiError(html.escape(str(result.get("error"))))
            r = _request("POST", SPOTIFY_TOKEN, data={
                "grant_type": "authorization_code", "code": result["code"],
                "redirect_uri": SPOTIFY_REDIRECT_URI, "client_id": client_id,
                "code_verifier": verifier})
            if r.status_code != 200:
                raise ApiError(f"Spotify token exchange failed (HTTP {r.status_code}).")
            _store_tokens(r.json())
            _connect_state.update(phase="connected", message="Spotify account connected.")
            try:
                spotify_sync()
            except Exception:
                pass
        except OSError as e:
            _connect_state.update(phase="error", message=f"Could not open port {SPOTIFY_REDIRECT_PORT}: {e}")
        except OfflineError:
            _connect_state.update(phase="error", message="No internet connection.")
        except ApiError as e:
            _connect_state.update(phase="error", message=str(e))
        finally:
            if server:
                server.server_close()

    threading.Thread(target=run, name="spotify-connect", daemon=True).start()
    import webbrowser
    webbrowser.open(url)
    return {"started": True, "url": url}


def _store_tokens(tok: dict) -> None:
    db.set_setting("spotify_access_token", tok["access_token"])
    if tok.get("refresh_token"):
        db.set_setting("spotify_refresh_token", tok["refresh_token"])
    db.set_setting("spotify_expires_at", str(int(time.time()) + int(tok.get("expires_in", 3600)) - 60))


def _access_token() -> str:
    refresh = db.get_setting("spotify_refresh_token")
    if not refresh:
        raise ApiError("Spotify is not connected.")
    if int(db.get_setting("spotify_expires_at", "0") or 0) > time.time() and db.get_setting("spotify_access_token"):
        return db.get_setting("spotify_access_token")  # type: ignore[return-value]
    r = _request("POST", SPOTIFY_TOKEN, data={
        "grant_type": "refresh_token", "refresh_token": refresh,
        "client_id": _spotify_client_id()})
    if r.status_code != 200:
        if r.status_code in (400, 401):
            spotify_disconnect()
            raise ApiError("Spotify login expired - connect your account again.")
        raise ApiError(f"Spotify token refresh failed (HTTP {r.status_code}).")
    _store_tokens(r.json())
    return db.get_setting("spotify_access_token")  # type: ignore[return-value]


def _norm_ts(value: str) -> str:
    """Spotify timestamps (with or without milliseconds) -> YYYY-MM-DDTHH:MM:SSZ."""
    return db.iso(db.parse_iso(value))


def spotify_sync(queue_on_failure: bool = True) -> dict:
    try:
        token = _access_token()
        r = _request("GET", SPOTIFY_RECENT, params={"limit": 50},
                     headers={"Authorization": f"Bearer {token}"})
        if r.status_code == 429:
            raise ApiError("Spotify rate limit hit - will retry later.")
        if r.status_code != 200:
            raise ApiError(f"Spotify returned HTTP {r.status_code}")
        c = db.conn()
        added = 0
        for it in r.json().get("items", []):
            t = it["track"]
            cur = c.execute(
                "INSERT OR IGNORE INTO spotify_plays(played_at, track_id, track_name, "
                "artist_name, album_name, duration_ms) VALUES (?,?,?,?,?,?)",
                (_norm_ts(it["played_at"]), t["id"] or t.get("uri", ""), t["name"],
                 ", ".join(a["name"] for a in t.get("artists", [])) or "Unknown",
                 (t.get("album") or {}).get("name"), int(t.get("duration_ms") or 0)))
            added += cur.rowcount
        c.commit()
        _sync_state.update(last_sync=db.now_iso(), last_error=None, last_added=added)
        return {"added": added}
    except OfflineError:
        _sync_state["last_error"] = "Offline - sync queued."
        if queue_on_failure:
            queue_task("spotify_sync", {})
        raise
    except ApiError as e:
        _sync_state["last_error"] = str(e)
        raise


def import_spotify_history(paths: list[str]) -> dict:
    """Import Spotify 'Extended Streaming History' (Streaming_History_Audio_*.json)."""
    c = db.conn()
    read = inserted = skipped = 0
    c.commit()
    c.execute("BEGIN")
    try:
        for path in paths:
            with open(path, "r", encoding="utf-8") as f:
                entries = json.load(f)
            if not isinstance(entries, list):
                raise ValueError(f"{Path(path).name} is not a Spotify streaming history file.")
            for e in entries:
                read += 1
                uri = e.get("spotify_track_uri") or ""
                name = e.get("master_metadata_track_name")
                ms = int(e.get("ms_played") or 0)
                if not uri or not name or ms <= 0 or not e.get("ts"):
                    skipped += 1
                    continue
                cur = c.execute(
                    "INSERT OR IGNORE INTO spotify_plays(played_at, track_id, track_name, "
                    "artist_name, album_name, duration_ms) VALUES (?,?,?,?,?,?)",
                    (_norm_ts(e["ts"]), uri.split(":")[-1], name,
                     e.get("master_metadata_album_artist_name") or "Unknown",
                     e.get("master_metadata_album_album_name"), ms))
                if cur.rowcount:
                    inserted += 1
                else:
                    skipped += 1
        c.commit()
    except Exception:
        c.rollback()
        raise
    return {"read": read, "inserted": inserted, "skipped": skipped}
