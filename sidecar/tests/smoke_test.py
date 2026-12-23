"""Run:  python sidecar/tests/smoke_test.py   (uses a temp data dir, touches nothing real)"""
import json, os, sys, tempfile, subprocess, gzip, sqlite3, time
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="rewind-test-")
os.environ["REWIND_DATA_DIR"] = tmp
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db, api, portability, integrations
from tracker import classify_exe, Tracker

def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        global failed; failed = True
failed = False

db.init_db()
check("schema + settings seeded", db.get_setting("theme") == "system" and db.get_setting("afk_timeout_minutes") == "10")
check("autostart + start-minimized are on by default", db.get_setting("autostart_enabled") == "1" and db.get_setting("start_minimized_tray") == "1" and db.get_setting("autostart_registered") == "0")
check("wal mode", db.conn().execute("PRAGMA journal_mode").fetchone()[0] == "wal")

# --- watchlist + FTS + +1 Ep
for i, (t, g, y, tot) in enumerate([("Cowboy Bebop", "Action, Sci-Fi", 1998, 26), ("Breaking Bad", "Drama, Crime", 2008, 62), ("Fight Club", "Drama", 1999, 1)]):
    mt = "anime" if i == 0 else "series" if i == 1 else "movie"
    api.watchlist_add({"item": {"id": f"t:{i}", "media_type": mt, "title": t, "genres": g, "release_year": y, "poster_url": None, "total_episodes": tot}})
check("fts search prefix", [r["title"] for r in api.watchlist_list({"q": "bebo"})["items"]] == ["Cowboy Bebop"])
check("genre filter", len(api.watchlist_list({"genre": "Drama"})["items"]) == 2)
check("year+type filter", len(api.watchlist_list({"year": 1999, "media_type": "movie"})["items"]) == 1)
r = api.watchlist_inc({"id": "t:0"})
check("+1 ep moves plan_to_watch -> watching", r["item"]["status"] == "watching" and r["item"]["progress"] == 1)
api.watchlist_update({"id": "t:0", "progress": 25})
r = api.watchlist_inc({"id": "t:0"})
check("auto-complete at total", r["completed"] and r["item"]["status"] == "completed")
check("fts survives updates", len(api.watchlist_list({"q": "bebop"})["items"]) == 1)
# --- episode adjust (+10 / -10 / -100 ...)
api.watchlist_add({"item": {"id": "t:long", "media_type": "anime", "title": "One Long Show", "genres": "Action", "release_year": 1999, "poster_url": None, "total_episodes": 1000}})
r = api.watchlist_adjust({"id": "t:long", "delta": 100})
check("+100 moves to watching", r["item"]["progress"] == 100 and r["item"]["status"] == "watching" and not r["completed"])
r = api.watchlist_adjust({"id": "t:long", "delta": -10})
check("-10 subtracts", r["item"]["progress"] == 90)
r = api.watchlist_adjust({"id": "t:long", "delta": -100})
check("-100 clamps at 0 and returns to plan_to_watch", r["item"]["progress"] == 0 and r["item"]["status"] == "plan_to_watch")
r = api.watchlist_adjust({"id": "t:long", "delta": 100}); r = api.watchlist_adjust({"id": "t:long", "delta": 100})
r = api.watchlist_adjust({"id": "t:long", "delta": 1000})
check("+N clamps at total and completes once", r["item"]["progress"] == 1000 and r["item"]["status"] == "completed" and r["completed"])
r = api.watchlist_adjust({"id": "t:long", "delta": 10})
check("adding past the end does not re-trigger rating prompt", r["item"]["progress"] == 1000 and not r["completed"])
r = api.watchlist_adjust({"id": "t:long", "delta": -1})
check("subtracting from completed goes back to watching", r["item"]["progress"] == 999 and r["item"]["status"] == "watching")
for bad in (0, 5000, "x"):
    try: api.watchlist_adjust({"id": "t:long", "delta": bad}); check(f"rejects delta {bad!r}", False)
    except api.UserError: check(f"rejects delta {bad!r}", True)
try: api.watchlist_adjust({"id": "t:2", "delta": 1}); check("rejects movies", False)
except api.UserError: check("rejects movies", True)
api.watchlist_delete({"id": "t:long"})
api.watchlist_delete({"id": "t:2"})
check("fts delete trigger", api.watchlist_list({"q": "fight"})["items"] == [])

# --- sessions
api.session_add({"kind": "game", "exe_name": "eldenring.exe", "display_name": "Elden Ring", "started_at": "2026-01-01T10:00:00Z", "ended_at": "2026-01-01T12:30:00Z"})
api.session_add({"kind": "discord", "session_type": "voice_call", "started_at": "2026-01-01T20:00:00Z", "ended_at": "2026-01-01T21:15:00Z"})
sl = api.sessions_list({})
check("sessions union", sl["total"] == 2 and {i["kind"] for i in sl["items"]} == {"game", "discord"})
gid = [i for i in sl["items"] if i["kind"] == "game"][0]["session_id"]
api.session_update({"kind": "game", "session_id": gid, "started_at": "2026-01-01T10:00:00Z", "ended_at": "2026-01-01T11:00:00Z"})
check("trim recalculates duration", db.one("SELECT duration_seconds d FROM game_sessions")["d"] == 3600)
try:
    api.session_add({"kind": "game", "exe_name": "x.exe", "started_at": "2026-01-01T10:00:00Z", "ended_at": "2026-01-01T09:00:00Z"}); check("rejects end<start", False)
except api.UserError: check("rejects end<start", True)

# --- games: merge
api.session_add({"kind": "game", "exe_name": "eldenring_launcher.exe", "started_at": "2026-01-02T10:00:00Z", "ended_at": "2026-01-02T10:10:00Z"})
api.game_merge({"from_exe": "eldenring_launcher.exe", "into_exe": "eldenring.exe"})
g = {x["exe_name"]: x for x in api.games_list({"status": "all"})["items"]}
check("merge moves sessions + hides source", g["eldenring.exe"]["session_count"] == 2 and g["eldenring_launcher.exe"]["is_ignored"] == 1)
check("ignored games hidden by default", [x["exe_name"] for x in api.games_list({})["items"]] == ["eldenring.exe"])

# --- games: remove / re-track / delete
api.session_add({"kind": "game", "exe_name": "doom.exe", "display_name": "DOOM", "started_at": "2026-01-03T10:00:00Z", "ended_at": "2026-01-03T12:00:00Z"})
try:
    api.game_remove({"exe_name": "ghost.exe"}); check("remove of unknown game rejected", False)
except api.UserError: check("remove of unknown game rejected", True)
check("remove keeps sessions, drops the entry",
      api.game_remove({"exe_name": "doom.exe"})["never_again"] == 0
      and db.one("SELECT 1 FROM games WHERE exe_name='doom.exe'") is None
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='doom.exe'")["n"] == 1)
api.session_add({"kind": "game", "exe_name": "doom.exe", "display_name": "DOOM", "started_at": "2026-01-04T10:00:00Z", "ended_at": "2026-01-04T11:00:00Z"})
check("unticked remove re-detects on next launch",
      db.one("SELECT is_ignored v FROM games WHERE exe_name='doom.exe'")["v"] == 0
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='doom.exe'")["n"] == 2)
check("never_again hides instead of dropping",
      api.game_remove({"exe_name": "doom.exe", "never_again": True})["never_again"] == 1
      and db.one("SELECT is_ignored v FROM games WHERE exe_name='doom.exe'")["v"] == 1
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='doom.exe'")["n"] == 2)
check("manual hide is stamped as a real hidden game",
      db.one("SELECT hide_reason v FROM games WHERE exe_name='doom.exe'")["v"] == "user")
check("re-track popup sees the hidden games",
      api.games_list({})["ignored_count"] == 2
      and [x["exe_name"] for x in api.games_list({"status": "ignored"})["items"]] == ["doom.exe", "eldenring_launcher.exe"])
check("the ignored list exposes the hide reason",
      {x["exe_name"]: x["hide_reason"] for x in api.games_list({"status": "ignored"})["items"]} == {"doom.exe": "user", "eldenring_launcher.exe": "user"})
api.game_update({"exe_name": "doom.exe", "is_ignored": False})
check("re-tracking a hidden game restores it", db.one("SELECT is_ignored v FROM games WHERE exe_name='doom.exe'")["v"] == 0)
import integrations as I
I.queue_cover("doom.exe")
cov = I._cover_file("doom.exe"); cov.parent.mkdir(parents=True, exist_ok=True)
cov.write_bytes(b"fake"); cov.with_suffix(".none").write_bytes(b"")
custom = db.covers_dir() / f"{db.sanitize_id('doom.exe')}.custom-1.jpg"; custom.write_bytes(b"fake")
api.game_delete({"exe_name": "doom.exe"})
check("delete wipes entry, sessions, pictures and pending lookups",
      db.one("SELECT 1 FROM games WHERE exe_name='doom.exe'") is None
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='doom.exe'")["n"] == 0
      and not cov.exists() and not cov.with_suffix(".none").exists() and not custom.exists()
      and all(json.loads(r["payload"]).get("exe_name") != "doom.exe" for r in db.rows("SELECT payload FROM offline_queue WHERE task_type='fetch_cover'")))
try:
    api.game_delete({"exe_name": "doom.exe"}); check("delete of unknown game rejected", False)
except api.UserError: check("delete of unknown game rejected", True)

# --- removing while the game is running ---
import threading
import types
c = db.conn()
c.execute("INSERT INTO games(exe_name, display_name, platform, first_seen_at, sort_order) VALUES ('rmvg.exe','Rmv G','PC','2026-01-01T00:00:00Z',1)")
c.execute("INSERT INTO game_sessions(session_id, exe_name, device_name, started_at, ended_at, duration_seconds) VALUES ('rmv1','rmvg.exe','PC','2026-01-01T00:00:00Z','2026-01-01T01:00:00Z',3600)")
c.commit()
api.tracker = types.SimpleNamespace(lock=threading.RLock(), _all_active=lambda: [types.SimpleNamespace(session_id="rmv1")])
check("remove-from-list works while the game is running (never_again hides, sessions kept)",
      api.game_remove({"exe_name": "rmvg.exe", "never_again": True})["never_again"] == 1
      and db.one("SELECT is_ignored v FROM games WHERE exe_name='rmvg.exe'")["v"] == 1
      and db.one("SELECT hide_reason v FROM games WHERE exe_name='rmvg.exe'")["v"] == "user"
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='rmvg.exe'")["n"] == 1)
try:
    api.game_delete({"exe_name": "rmvg.exe"}); check("data delete still blocked while the game is running", False)
except api.UserError:
    check("data delete still blocked while the game is running",
          db.one("SELECT 1 FROM games WHERE exe_name='rmvg.exe'") is not None
          and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='rmvg.exe'")["n"] == 1)
check("remove-from-list without never_again works while running (row dropped, sessions kept)",
      api.game_remove({"exe_name": "rmvg.exe"})["never_again"] == 0
      and db.one("SELECT 1 FROM games WHERE exe_name='rmvg.exe'") is None
      and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='rmvg.exe'")["n"] == 1)
api.tracker = None
c = db.conn()
c.execute("DELETE FROM game_sessions WHERE session_id='rmv1'")
c.commit()

# --- classification
check("steam path detected", classify_exe("hades2.exe", r"C:\Program Files (x86)\Steam\steamapps\common\Hades II\Ship\Hades2.exe")[:2] == ("Hades II", "Steam"))
check("crash handler ignored", classify_exe("unitycrashhandler64.exe", r"C:\x\steamapps\common\G\UnityCrashHandler64.exe") is None)
check("epic launcher ignored", classify_exe("epicgameslauncher.exe", r"C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe") is None)
check("random app ignored", classify_exe("chrome.exe", r"C:\Program Files\Google\Chrome\chrome.exe") is None)
check("plain \\games\\ folder no longer auto-trusted", classify_exe("mygame.exe", r"D:\Games\MyGame\mygame.exe") is None)

# --- pending game candidates (games that live outside any known library)
c = db.conn()
c.execute("INSERT INTO pending_games(exe_name, display_name, hint, first_seen_at) VALUES ('sekiro.exe','Sekiro','Runs on the Unreal Engine','2026-01-01T00:00:00Z')")
c.commit()
plist = api.pending_games_list({})
check("pending list returns candidates with hint + running flag",
      any(r["exe_name"] == "sekiro.exe" and r["hint"] == "Runs on the Unreal Engine" and isinstance(r["running"], bool) for r in plist["items"]))
res = api.pending_game_decide({"exe_name": "sekiro.exe", "decision": "track"})
check("track a candidate: joins the catalog, leaves the pending list",
      res["decided"] is True
      and db.one("SELECT 1 v FROM games WHERE exe_name='sekiro.exe' AND is_ignored=0") is not None
      and db.one("SELECT 1 v FROM pending_games WHERE exe_name='sekiro.exe'") is None)
check("tracked candidate carries the default hide reason",
      db.one("SELECT hide_reason v FROM games WHERE exe_name='sekiro.exe'")["v"] == "user")
c.execute("INSERT INTO pending_games(exe_name, display_name, hint, first_seen_at) VALUES ('fakegame.exe','Fake Game','Lives in a games folder','2026-01-01T00:00:00Z')")
c.commit()
res = api.pending_game_decide({"exe_name": "fakegame.exe", "decision": "ignore"})
check("ignore a candidate: cataloged as hidden, never proposed again",
      res["decided"] is False
      and db.one("SELECT is_ignored v FROM games WHERE exe_name='fakegame.exe'")["v"] == 1
      and db.one("SELECT 1 v FROM pending_games WHERE exe_name='fakegame.exe'") is None)
check("ignored candidate is stamped as a rejected false positive",
      db.one("SELECT hide_reason v FROM games WHERE exe_name='fakegame.exe'")["v"] == "not_a_game")
try:
    api.pending_game_decide({"exe_name": "fakegame.exe", "decision": "ignore"}); check("deciding twice is a friendly error", False)
except api.UserError: check("deciding twice is a friendly error", True)

# --- tracker session lifecycle with a fake process
import tracker as T, psutil
events = []
tr = Tracker(events.append)
db.set_setting("track_discord_client", "0"); db.set_setting("track_discord_calls", "0")
db.set_setting("afk_enabled", "0")
class P:
    def __init__(s, n, e): s.info = {"name": n, "exe": e}
fake = [P("hades2.exe", r"C:\Games\steamapps\common\Hades II\Hades2.exe")]
orig = psutil.process_iter
psutil.process_iter = lambda attrs=None: iter(fake)
tr._tick()
check("game auto-discovered + session row opened", db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='hades2.exe'")["n"] == 1)
check("status emitted", events and events[-1]["game"] == "Hades II")
# backdate and checkpoint
sid = list(tr.games.values())[0]
sid.started = sid.started.replace(year=sid.started.year) - __import__("datetime").timedelta(minutes=5)
T.CHECKPOINT_INTERVAL = 0
tr._tick()
d = db.one("SELECT duration_seconds d FROM game_sessions WHERE exe_name='hades2.exe'")["d"]
check("60s checkpoint writes duration", d >= 299)
fake.clear(); tr._tick()
check("session closed when process exits", not tr.games)
# pause
fake.append(P("hades2.exe", "")); tr.set_pause(60); tr._tick()
check("pause blocks new sessions", not tr.games)
tr.set_pause(None)
psutil.process_iter = orig

# --- exports / imports
jp, dp = os.path.join(tmp, "x.json"), os.path.join(tmp, "x.db")
api.export_json({"path": jp}); api.export_db({"path": dp})
payload = json.load(open(jp))
check("json export envelope", payload["app"] == "Rewind" and payload["schema_version"] == 1 and "device_name" in payload and "settings" not in payload["data"])
check("db export valid", portability.inspect_file(dp)["ok"])
before = db.one("SELECT COUNT(*) n FROM game_sessions")["n"]
res = api.import_file({"path": jp})
check("json re-import is idempotent", db.one("SELECT COUNT(*) n FROM game_sessions")["n"] == before and res["game_sessions"] == 0)
# simulate a second PC: new data dir with different sessions, export, merge here
pc2 = tempfile.mkdtemp(); jp2 = os.path.join(tmp, "pc2.json")
open(jp2, "w").write(json.dumps({"app": "Rewind", "schema_version": 1, "exported_at": "x", "device_name": "PC2", "data": {
    "games": [{"exe_name": "eldenring.exe", "display_name": "ZZZ", "platform": "PC", "genres": None, "release_year": None, "first_seen_at": "2026-01-01T00:00:00Z", "is_ignored": 0}],
    "game_sessions": [{"session_id": "aaaa", "exe_name": "eldenring.exe", "device_name": "PC2", "started_at": "2026-02-01T10:00:00Z", "ended_at": "2026-02-01T11:00:00Z", "duration_seconds": 3600, "is_manual": 0}],
    "watchlist": [{"id": "t:1", "media_type": "series", "title": "Breaking Bad", "genres": "Drama", "release_year": 2008, "poster_url": None, "local_poster_path": None, "status": "completed", "progress": 62, "total_episodes": 62, "rating": 10, "updated_at": "2099-01-01T00:00:00Z"}],
    "discord_sessions": [], "spotify_plays": []}}))
res = api.import_file({"path": jp2})
bb = db.one("SELECT status, rating FROM watchlist WHERE id='t:1'")
check("merge adds new session once", res["game_sessions"] == 1 and api.import_file({"path": jp2})["game_sessions"] == 0)
check("merge keeps local game display name", db.one("SELECT display_name FROM games WHERE exe_name='eldenring.exe'")["display_name"] == "Elden Ring")
check("watchlist newer-wins", bb["status"] == "completed" and bb["rating"] == 10)
check("fts consistent after merge update", len(api.watchlist_list({"q": "breaking"})["items"]) == 1)
res = api.import_file({"path": dp, "mode": "merge"})
check("db merge idempotent", res["game_sessions"] == 0)
# replace with a different db
other = os.path.join(tmp, "other.db"); c = sqlite3.connect(other); c.executescript(db.SCHEMA)
c.execute("INSERT INTO games(exe_name,display_name,platform,genres,release_year,first_seen_at,is_ignored) VALUES ('only.exe','Only','PC',NULL,NULL,'2026-01-01T00:00:00Z',0)"); c.commit(); c.close()
api.import_file({"path": other, "mode": "replace"})
check("replace swaps database", [r["exe_name"] for r in db.rows("SELECT exe_name FROM games")] == ["only.exe"])
check("replace keeps WAL + settings", db.conn().execute("PRAGMA journal_mode").fetchone()[0] == "wal" and db.get_setting("theme") is not None)
check("pre-import safety backup created", len(list(db.backups_dir().glob("pre-import-*.db.gz"))) == 1)
bad = os.path.join(tmp, "bad.db"); open(bad, "wb").write(b"not a database at all, just some text bytes" * 50)
check("rejects corrupt db", not portability.inspect_file(bad)["ok"])
check("rejects foreign json", not portability.inspect_file(__import__("tempfile").mktemp(suffix=".json"))["ok"])

# --- daily backup + 7-day retention
from datetime import date, timedelta
for n in (1, 6, 7, 10):
    (db.backups_dir() / f"auto-backup-{(date.today()-timedelta(days=n)).isoformat()}.db.gz").write_bytes(b"x")
portability.daily_backup_if_needed()
names = sorted(p.name for p in db.backups_dir().glob("auto-backup-*"))
check("daily backup created + >=7d pruned", f"auto-backup-{date.today().isoformat()}.db.gz" in names and len(names) == 3)
today_gz = db.backups_dir() / f"auto-backup-{date.today().isoformat()}.db.gz"
restored = os.path.join(tmp, "r.db"); open(restored, "wb").write(gzip.open(today_gz).read())
check("backup gz is a valid db", portability.inspect_file(restored)["ok"])

# --- spotify history import
hist = os.path.join(tmp, "Streaming_History_Audio_2020.json")
json.dump([{"ts": "2020-01-01T10:00:00Z", "ms_played": 200000, "master_metadata_track_name": "Song", "master_metadata_album_artist_name": "Artist", "master_metadata_album_album_name": "Alb", "spotify_track_uri": "spotify:track:abc"},
           {"ts": "2020-01-01T11:00:00Z", "ms_played": 5000, "master_metadata_track_name": None, "spotify_track_uri": None}], open(hist, "w"))
r1 = api.spotify_import_history({"paths": [hist]}); r2 = api.spotify_import_history({"paths": [hist]})
check("spotify history import + dedupe", r1["inserted"] == 1 and r1["skipped"] == 1 and r2["inserted"] == 0)
check("spotify stats", api.spotify_stats({})["plays"] == 1 and api.spotify_stats({})["top_artists"][0]["artist"] == "Artist")


# --- live services list + now playing
import nowplaying as NP
check("now-playing ignores ads / idle titles", NP._clean("Advertisement", "", "x") is None and NP._clean("Spotify Premium", "", "x") is None and NP._clean(" Song ", "Art", "x")["title"] == "Song")
got = []
w = NP.NowPlayingWatcher(got.append)
seq = iter([None, {"title": "A", "artist": "B", "source": "s"}, {"title": "A", "artist": "B", "source": "s"}, None])
w._poll = lambda: next(seq); NP.POLL_SECONDS = 0.01
db.set_setting("track_now_playing", "1")
w.start(); time.sleep(0.5); w.stop()
check("watcher reports only changes (A, then stopped)", [g and g["title"] for g in got] == ["A", None])

ev2 = []
tr2 = Tracker(ev2.append)
for k, v in {"track_games": "1", "track_discord_client": "1", "track_discord_calls": "0", "afk_enabled": "0", "track_now_playing": "1"}.items():
    db.set_setting(k, v)
db.delete_setting("paused_until")
fake2 = []
psutil.process_iter = lambda attrs=None: iter(fake2)
tr2._tick(); st = tr2.current_status()
check("nothing running -> 0 services", st["services"] == [] and st["now_playing"] is None)
fake2.append(P("hades2.exe", r"C:\Games\steamapps\common\Hades II\Hades2.exe")); tr2._tick(); st = tr2.current_status()
check("one game -> 1 service with summary", len(st["services"]) == 1 and st["services"][0]["kind"] == "game" and st["services"][0]["summary"].startswith("Hades II ("))
fake2.append(P("discord.exe", "")); tr2._tick(); st = tr2.current_status()
check("game + Discord open -> 2 services", [x["kind"] for x in st["services"]] == ["game", "client"])
n_before = len(ev2)
tr2.set_now_playing({"title": "Song", "artist": "Artist", "source": "windows-media"}); st = tr2.current_status()
check("song adds a 3rd service immediately", [x["kind"] for x in st["services"]] == ["game", "music", "client"] and len(ev2) == n_before + 1 and ev2[-1]["now_playing"]["title"] == "Song")
check("music summary shows song and artist", st["services"][1]["summary"].endswith("Song - Artist") and st["services"][1]["detail"] == "Artist")
tr2.set_pause(60); tr2._tick(); st = tr2.current_status()
check("pause hides all services + song", st["services"] == [] and st["now_playing"] is None and st["paused_until"])
tr2.set_pause(None); tr2._tick()
db.set_setting("track_now_playing", "0"); st = tr2.current_status()
check("turning the setting off hides the song", st["now_playing"] is None and all(x["kind"] != "music" for x in st["services"]))
db.set_setting("track_now_playing", "1")
tr2.now_playing = None; fake2.clear(); tr2._tick(); st = tr2.current_status()
check("everything closes -> back to 0 services", st["services"] == [])
psutil.process_iter = orig




# --- airing shows: mapping, completion rules, daily refresh, migration
import integrations as I
check("anilist: releasing -> latest aired = next - 1", I.anilist_meta({"status": "RELEASING", "episodes": None, "nextAiringEpisode": {"episode": 9}}) == {"airing": 1, "total_episodes": None, "latest_aired": 8, "next_air_at": None})
check("anilist: releasing with announced total keeps it", I.anilist_meta({"status": "RELEASING", "episodes": 12, "nextAiringEpisode": {"episode": 5}}) == {"airing": 1, "total_episodes": 12, "latest_aired": 4, "next_air_at": None})
check("anilist: finished", I.anilist_meta({"status": "FINISHED", "episodes": 24}) == {"airing": 0, "total_episodes": 24, "latest_aired": 24, "next_air_at": None})
check("anilist: not yet released -> 0 aired", I.anilist_meta({"status": "NOT_YET_RELEASED"})["latest_aired"] == 0)
check("anilist: no status -> unknown", I.anilist_meta({"episodes": 3}) is None)
tv_ret = {"status": "Returning Series", "number_of_episodes": 30, "last_episode_to_air": {"season_number": 3, "episode_number": 4},
          "seasons": [{"season_number": 0, "episode_count": 5}, {"season_number": 1, "episode_count": 10}, {"season_number": 2, "episode_count": 10}, {"season_number": 3, "episode_count": 10}]}
m = I.tmdb_tv_meta(tv_ret)
check("tmdb: returning series -> aired count (no specials, no unaired), total unknown", m == {"airing": 1, "total_episodes": None, "latest_aired": 24, "next_air_at": None})
check("tmdb: ended series -> confirmed total", I.tmdb_tv_meta({"status": "Ended", "number_of_episodes": 62}) == {"airing": 0, "total_episodes": 62, "latest_aired": 62, "next_air_at": None})
check("tmdb: not aired yet -> 0", I.tmdb_tv_meta({"status": "In Production", "last_episode_to_air": None, "seasons": []})["latest_aired"] == 0)

def mk(id_, mt, st, prog, total, airing, latest, upd="2026-01-01T00:00:00Z"):
    c_ = db.conn()
    c_.execute("INSERT INTO watchlist(id,media_type,title,genres,release_year,poster_url,status,progress,total_episodes,airing,latest_aired,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (id_, mt, id_, "Action", 2024, None, st, prog, total, airing, latest, upd)); c_.commit()
mk("a:air", "anime", "watching", 7, None, 1, 8)
r = api.watchlist_adjust({"id": "a:air", "delta": 1})
check("airing, unknown total: catching up does NOT complete", r["item"]["progress"] == 8 and r["item"]["status"] == "watching" and not r["completed"])
r = api.watchlist_adjust({"id": "a:air", "delta": 10})
check("airing, unknown total: adds are capped at the latest aired episode", r["item"]["progress"] == 8 and r["item"]["latest_aired"] == 8 and not r["completed"])
mk("a:air2", "anime", "watching", 11, 12, 1, 11)
r = api.watchlist_adjust({"id": "a:air2", "delta": 1})
check("airing with announced total: adds are capped at the latest aired episode, no completion", r["item"]["progress"] == 11 and r["item"]["status"] == "watching" and not r["completed"])
mk("a:done", "anime", "watching", 11, 12, 0, 12)
r = api.watchlist_adjust({"id": "a:done", "delta": 1})
check("finished show: reaching the final episode completes", r["item"]["status"] == "completed" and r["completed"])
r = api.watchlist_update({"id": "a:air", "status": "completed"})
check("manually completing an airing show keeps total unknown", r["status"] == "completed" and r["total_episodes"] is None and r["progress"] == 8)
r = api.watchlist_adjust({"id": "a:air", "delta": -1})
check("subtracting from a completed airing show returns it to watching", r["item"]["status"] == "watching" and r["item"]["progress"] == 7)

add = I.add_to_watchlist({"id": "anilist:555", "media_type": "anime", "title": "Fresh", "genres": "A", "release_year": 2026, "poster_url": None, "airing": 1, "latest_aired": 3, "total_episodes": None})
row = db.one("SELECT airing, latest_aired, progress, status FROM watchlist WHERE id='anilist:555'")
check("adding an airing show stores airing + latest aired", add["added"] and row["airing"] == 1 and row["latest_aired"] == 3 and row["progress"] == 0)

class FakeResp:
    def __init__(s, data, code=200): s._d, s.status_code, s.headers = data, code, {"Content-Type": "application/json"}
    def json(s): return s._d
ANI = {101: {"id": 101, "status": "RELEASING", "episodes": None, "nextAiringEpisode": {"episode": 7, "airingAt": 1765000000}},
       102: {"id": 102, "status": "RELEASING", "episodes": 12, "nextAiringEpisode": {"episode": 3, "airingAt": 1765100000}},
       103: {"id": 103, "status": "FINISHED", "episodes": 12, "nextAiringEpisode": None}}
TMDB = {"201": {"status": "Returning Series", "seasons": [{"season_number": 1, "episode_count": 8}], "last_episode_to_air": {"season_number": 1, "episode_number": 5}, "next_episode_to_air": {"season_number": 1, "episode_number": 6, "air_date": "2026-12-26"}},
        "203": {"status": "Ended", "number_of_episodes": 8}}
calls = []
def fake_request(method, url, **kw):
    calls.append((method, url, kw))
    if "graphql.anilist.co" in url:
        ids = kw["json"]["variables"]["ids"]
        return FakeResp({"data": {"Page": {"media": [ANI[i] for i in ids if i in ANI]}}})
    if "api.themoviedb.org/3/tv/" in url:
        d = TMDB.get(url.rsplit("/", 1)[1]); return FakeResp(d) if d else FakeResp({}, 404)
    return FakeResp({}, 404)
real_request = I._request; I._request = fake_request
db.set_setting("tmdb_api_key", "k" * 32); db.set_setting("enable_tmdb", "1")
mk("anilist:101", "anime", "watching", 3, None, 1, 4)            # airing -> checked
mk("anilist:102", "anime", "plan_to_watch", 0, 12, 0, None)      # legacy row, no airing info yet -> checked once
mk("anilist:103", "anime", "watching", 12, 12, 1, 11)            # about to finish airing while you are on the last episode
mk("anilist:104", "anime", "completed", 12, 12, 1, 12)           # completed -> skipped
mk("anilist:105", "anime", "dropped", 2, None, 1, 4)             # dropped -> skipped
mk("anilist:106", "anime", "watching", 5, 12, 0, 12)             # finished + count known -> skipped
mk("tmdb:movie:1", "movie", "plan_to_watch", 0, 1, 0, None)      # movie -> skipped
mk("tmdb:tv:201", "series", "watching", 2, None, 1, 3)           # airing -> checked
mk("tmdb:tv:202", "series", "watching", 2, 10, 0, 10)            # finished + count known -> skipped
mk("tmdb:tv:203", "series", "plan_to_watch", 0, None, 0, None)   # missing count -> checked
res = I.refresh_airing_metadata()
ani_calls = [c_ for c_ in calls if "anilist" in c_[1]]
check("anime checks are batched into ONE request", len(ani_calls) == 1 and res["anime_requests"] == 1)
check("only qualifying anime are sent (watching/plan, airing or missing info)", sorted(ani_calls[0][2]["json"]["variables"]["ids"]) == [101, 102, 103, 555] or sorted(ani_calls[0][2]["json"]["variables"]["ids"]) == [101, 102, 103])
check("only qualifying series are requested", sorted(c_[1].rsplit("/", 1)[1] for c_ in calls if "/tv/" in c_[1]) == ["201", "203"])
check("no poster/image downloads during refresh", not any(("image" in c_[1] or c_[1].endswith(".jpg")) for c_ in calls))
g = lambda i: db.one("SELECT * FROM watchlist WHERE id=?", (i,))
check("airing anime: latest aired updated, progress untouched", g("anilist:101")["latest_aired"] == 6 and g("anilist:101")["airing"] == 1 and g("anilist:101")["progress"] == 3)
check("airing anime: next_air_at persisted from batch refresh", g("anilist:101")["next_air_at"] is not None)
check("metadata refresh leaves updated_at alone", g("anilist:101")["updated_at"] == "2026-01-01T00:00:00Z")
check("legacy row gets airing info + announced total", g("anilist:102")["airing"] == 1 and g("anilist:102")["total_episodes"] == 12 and g("anilist:102")["latest_aired"] == 2)
check("finished airing + you're on the final episode -> completed", g("anilist:103")["status"] == "completed" and g("anilist:103")["airing"] == 0 and res["completed"] == 1)
check("completed / dropped / finished / movie rows are untouched", g("anilist:104")["latest_aired"] == 12 and g("anilist:105")["latest_aired"] == 4 and g("anilist:106")["latest_aired"] == 12 and g("tmdb:movie:1")["latest_aired"] is None)
check("series: airing counted, total stays unknown", g("tmdb:tv:201")["latest_aired"] == 5 and g("tmdb:tv:201")["total_episodes"] is None and g("tmdb:tv:201")["airing"] == 1)
check("series: ended gets confirmed total", g("tmdb:tv:203")["total_episodes"] == 8 and g("tmdb:tv:203")["airing"] == 0 and g("tmdb:tv:203")["status"] == "plan_to_watch")

# already-cached posters are never downloaded again
(db.posters_dir() / "anilist_101.jpg").write_bytes(b"jpegdata"); calls.clear()
I.cache_poster("anilist:101", "https://img.example/x.jpg")
check("cached poster -> zero network requests", calls == [] and g("anilist:101")["local_poster_path"].endswith("anilist_101.jpg"))

# once per 24 hours
db.delete_setting("meta_refreshed_at"); calls.clear()
I.refresh_if_due(); first = len(calls)
calls.clear(); out = I.refresh_if_due()
check("runs once, then waits 24h", first > 0 and out is None and calls == [])
db.set_setting("meta_refreshed_at", db.iso(db.utcnow() - timedelta(hours=25))); calls.clear(); I.refresh_if_due()
check("runs again after 24h", len(calls) > 0)
# one-off backfill: while airing titles lack next-air dates, the 24h gate is bypassed
db.delete_setting("air_date_backfill")
db.conn().execute("UPDATE watchlist SET next_air_at='2026-12-28T00:00:00Z' WHERE airing = 1 AND next_air_at IS NULL"); db.conn().commit()
db.set_setting("meta_refreshed_at", db.iso(db.utcnow() - timedelta(hours=1))); calls.clear()
out = I.refresh_if_due()
check("gate held while every airing title has a next-air date", out is None and calls == [] and I._needs_air_date_backfill() is False)
db.conn().execute("UPDATE watchlist SET next_air_at=NULL WHERE id='anilist:101'"); db.conn().commit()
calls.clear(); out = I.refresh_if_due()
check("gate bypassed to backfill missing next-air dates", out is not None and g("anilist:101")["next_air_at"] is not None)
mk("anilist:599", "anime", "watching", 0, None, 1, None)   # unknown to the mock API: the date never arrives
calls.clear(); out = I.refresh_if_due()
check("dates that can never arrive get a one-shot marker", db.get_setting("air_date_backfill") == "done" and g("anilist:599")["next_air_at"] is None)
calls.clear(); out = I.refresh_if_due()
check("gate held again after the backfill attempt", out is None and calls == [])
def offline(*a, **k): raise I.OfflineError("no network")
I._request = offline; db.delete_setting("meta_refreshed_at")
try: I.refresh_if_due(); check("offline raises", False)
except I.OfflineError: check("offline raises and is NOT marked as done (retries later)", db.get_setting("meta_refreshed_at") is None)
I._request = real_request

# upgrading a database created before airing support
legacy = os.path.join(tmp, "legacy.db"); lc = sqlite3.connect(legacy); lc.executescript(db.SCHEMA)
for col_ in ("airing", "latest_aired", "sort_order", "added_at"): lc.execute(f"ALTER TABLE watchlist DROP COLUMN {col_}")
lc.execute("ALTER TABLE games DROP COLUMN sort_order")
lc.execute("INSERT INTO watchlist(id,media_type,title,genres,release_year,poster_url,status,progress,total_episodes,updated_at) VALUES ('old:1','anime','Old','A',2000,NULL,'watching',3,12,'2026-01-01T00:00:00Z')")
lc.commit(); lc.close()
api.import_file({"path": legacy, "mode": "replace"})
cols = {r["name"] for r in db.conn().execute("PRAGMA table_info(watchlist)")}
row = db.one("SELECT airing, latest_aired FROM watchlist WHERE id='old:1'")
check("older database is upgraded with airing columns", {"airing", "latest_aired"} <= cols)
check("legacy rows default to not airing / unchecked", row["airing"] == 0 and row["latest_aired"] is None)
check("upgrade adds sort_order / added_at and backfills 'added' from the last change", {"sort_order", "added_at"} <= cols and db.one("SELECT added_at, updated_at FROM watchlist WHERE id='old:1'")["added_at"] == "2026-01-01T00:00:00Z" and "sort_order" in {r["name"] for r in db.conn().execute("PRAGMA table_info(games)")})
check("legacy row gets the one-time catch-up check", any(r["id"] == "old:1" for r in I._refresh_candidates()))


# --- next episode air date / countdown
check("anilist_meta returns next_air_at", I.anilist_meta({"status": "RELEASING", "episodes": None, "nextAiringEpisode": {"episode": 9, "airingAt": 1734690600}})["next_air_at"] == "2024-12-20T10:30:00Z")
check("anilist_meta finished -> no next_air_at", I.anilist_meta({"status": "FINISHED", "episodes": 24})["next_air_at"] is None)
check("tmdb_tv_meta returns next_air_at", I.tmdb_tv_meta({"status": "Returning Series", "number_of_episodes": None, "last_episode_to_air": None, "seasons": [], "next_episode_to_air": {"air_date": "2026-12-20"}})["next_air_at"] == "2026-12-20")
check("tmdb_tv_meta ended -> no next_air_at", I.tmdb_tv_meta({"status": "Ended", "number_of_episodes": 62})["next_air_at"] is None)

c2 = db.conn(); c2.execute("INSERT INTO watchlist(id,media_type,title,genres,release_year,poster_url,status,progress,total_episodes,airing,latest_aired,next_air_at,updated_at) VALUES ('n:air','anime','N airing','A',2024,NULL,'watching',5,NULL,1,4,'2026-12-20T05:10:00Z','2026-12-18T00:00:00Z')"); c2.commit()
check("watchlist_list returns next_air_at", [r["next_air_at"] for r in api.watchlist_list({"q": "N airing"})["items"]] == ["2026-12-20T05:10:00Z"])
check("watchlist migration adds next_air_at column", "next_air_at" in {r["name"] for r in db.conn().execute("PRAGMA table_info(watchlist)")})

# --- ordering, rating edits, bulk actions
import types, threading
for n in (1, 2, 3):
    mk(f"r:{n}", "anime", "watching", 2, 12, 0, 12, upd="2026-02-0%dT00:00:00Z" % n)
api.watchlist_reorder({"ids": ["r:3", "r:1", "r:2"]})
manual = [i["id"] for i in api.watchlist_list({"sort": "manual"})["items"]]
check("manual order: your order first", manual[:3] == ["r:3", "r:1", "r:2"])
recent = [i["id"] for i in api.watchlist_list({})["items"] if i["id"].startswith("r:")]
check("recent order is unchanged by manual order", recent == ["r:3", "r:2", "r:1"])
I.add_to_watchlist({"id": "r:new", "media_type": "movie", "title": "New One", "genres": "A", "release_year": 2026, "poster_url": None, "total_episodes": 1})
check("a newly added title goes to the top of your order", api.watchlist_list({"sort": "manual"})["items"][0]["id"] == "r:new")
before = db.one("SELECT updated_at FROM watchlist WHERE id='r:1'")["updated_at"]
r = api.watchlist_update({"id": "r:1", "rating": 7})
check("rating can be edited, and doesn't count as watching activity", r["rating"] == 7 and r["updated_at"] == before)
check("rating can be cleared", api.watchlist_update({"id": "r:1", "rating": None})["rating"] is None)
for bad in (0, 11):
    try: api.watchlist_update({"id": "r:1", "rating": bad}); check(f"rejects rating {bad}", False)
    except api.UserError: check(f"rejects rating {bad}", True)
res = api.watchlist_bulk({"ids": ["r:1", "r:2"], "action": "update", "status": "completed", "rating": 8})
check("bulk edit sets status + rating on every selected title", res["updated"] == 2 and all(db.one("SELECT status, rating FROM watchlist WHERE id=?", (i,)) == {"status": "completed", "rating": 8.0} for i in ("r:1", "r:2")) and db.one("SELECT status FROM watchlist WHERE id='r:3'")["status"] == "watching")
api.watchlist_bulk({"ids": ["r:1"], "action": "update", "rating": None})
check("bulk edit can clear ratings", db.one("SELECT rating FROM watchlist WHERE id='r:1'")["rating"] is None)
for bad in ({"ids": [], "action": "delete"}, {"ids": ["r:1"], "action": "update"}, {"ids": ["r:1"], "action": "update", "status": "nope"}, {"ids": ["r:1"], "action": "update", "rating": 11}, {"ids": ["r:1"], "action": "explode"}):
    try: api.watchlist_bulk(bad); check(f"bulk rejects {bad}", False)
    except api.UserError: check(f"bulk rejects {bad}", True)
res = api.watchlist_bulk({"ids": ["r:1", "r:2", "r:nope"], "action": "delete"})
check("bulk delete removes the selected titles (missing ids ignored)", res["deleted"] == 2 and db.one("SELECT COUNT(*) n FROM watchlist WHERE id IN ('r:1','r:2')")["n"] == 0 and len(api.watchlist_list({"q": "r"})["items"]) >= 0)

# --- refresh one title now
ANI[301] = {"id": 301, "status": "RELEASING", "episodes": None, "nextAiringEpisode": {"episode": 6}}
I._request = fake_request; calls.clear()
mk("anilist:301", "anime", "watching", 2, None, 1, 3)
r = api.watchlist_refresh_one({"id": "anilist:301"})
check("refresh-one pulls the latest aired episode", r["result"] == "updated" and r["item"]["latest_aired"] == 5 and len(calls) == 1 and calls[0][2]["json"]["variables"]["ids"] == [301])
check("refresh-one again -> unchanged", api.watchlist_refresh_one({"id": "anilist:301"})["result"] == "unchanged")
ANI[301] = {"id": 301, "status": "FINISHED", "episodes": 12, "nextAiringEpisode": None}
mk("anilist:302", "anime", "watching", 12, 12, 1, 12); ANI[302] = {"id": 302, "status": "FINISHED", "episodes": 12}
r = api.watchlist_refresh_one({"id": "anilist:302"})
check("refresh-one completes a show that just finished while you're on the last episode", r["completed"] and r["item"]["status"] == "completed")
try: api.watchlist_refresh_one({"id": "tmdb:movie:1"}); check("refresh-one rejects movies", False)
except api.UserError: check("refresh-one rejects movies", True)
db.set_setting("tmdb_api_key", "")
mk("tmdb:tv:900", "series", "watching", 1, None, 1, 2)
try: api.watchlist_refresh_one({"id": "tmdb:tv:900"}); check("series refresh without a TMDB key explains what to do", False)
except api.UserError as e: check("series refresh without a TMDB key explains what to do", "TMDB" in str(e))
I._request = lambda *a, **k: (_ for _ in ()).throw(I.OfflineError("x"))
try: api.watchlist_refresh_one({"id": "anilist:301"}); check("refresh-one offline message", False)
except api.UserError as e: check("refresh-one offline message", "offline" in str(e).lower())
I._request = real_request

# --- bulk session edits
db.delete_setting("paused_until")
now_ = db.utcnow()
def stamp(minutes_ago): return db.iso(now_ - timedelta(minutes=minutes_ago))
api.session_add({"kind": "game", "exe_name": "bulka.exe", "display_name": "Bulk A", "started_at": stamp(600), "ended_at": stamp(540)})
api.session_add({"kind": "game", "exe_name": "bulka.exe", "display_name": "Bulk A", "started_at": stamp(500), "ended_at": stamp(440)})
api.session_add({"kind": "game", "exe_name": "bulkb.exe", "display_name": "Bulk B", "started_at": stamp(400), "ended_at": stamp(340)})
api.session_add({"kind": "discord", "session_type": "voice_call", "started_at": stamp(300), "ended_at": stamp(240)})
rows_ = [i for i in api.sessions_list({"limit": 50})["items"] if i["sub"] in ("bulka.exe", "bulkb.exe") or i["title"] == "Discord voice call"]
a_ids = [{"kind": "game", "session_id": i["session_id"]} for i in rows_ if i["sub"] == "bulka.exe"]
d_id = [{"kind": "discord", "session_id": i["session_id"]} for i in rows_ if i["kind"] == "discord" and i["sub"] == "voice_call"][:1]
res = api.sessions_bulk({"items": a_ids + d_id, "action": "update", "move_to_exe": "bulkb.exe", "device_name": "LAPTOP"})
check("bulk: move game sessions to another game + set device", res["done"] == 3 and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='bulkb.exe'")["n"] == 3 and db.one("SELECT device_name d FROM discord_sessions WHERE session_id=?", (d_id[0]["session_id"],))["d"] == "LAPTOP")
check("bulk: the Discord session ignored the game move", db.one("SELECT COUNT(*) n FROM discord_sessions WHERE session_id=?", (d_id[0]["session_id"],))["n"] == 1)
res = api.sessions_bulk({"items": a_ids, "action": "update", "shift_minutes": -30})
check("bulk: shorten each by 30 min", res["done"] == 2 and all(db.one("SELECT duration_seconds d FROM game_sessions WHERE session_id=?", (i["session_id"],))["d"] in (1800, 1800) for i in a_ids))
res = api.sessions_bulk({"items": a_ids, "action": "update", "shift_minutes": -30})
check("bulk: a shift that would erase a session is skipped, not applied", res["done"] == 0 and res["skipped"] == 2)
res = api.sessions_bulk({"items": a_ids, "action": "update", "shift_minutes": 100000})
check("bulk: a shift into the future is skipped", res["done"] == 0 and res["skipped"] == 2)
api.tracker = types.SimpleNamespace(lock=threading.RLock(), _all_active=lambda: [types.SimpleNamespace(session_id=a_ids[0]["session_id"])])
res = api.sessions_bulk({"items": a_ids, "action": "delete"})
api.tracker = None
check("bulk delete skips a session that is running right now", res["done"] == 1 and res["skipped"] == 1)
for bad in ({"items": [], "action": "delete"}, {"items": a_ids, "action": "update"}, {"items": a_ids, "action": "update", "move_to_exe": "nogame.exe"}, {"items": a_ids, "action": "x"}):
    try: api.sessions_bulk(bad); check(f"sessions bulk rejects {list(bad)[1:]}", False)
    except api.UserError: check(f"sessions bulk rejects {list(bad)[1:]}", True)
res = api.sessions_bulk({"items": [{"kind": "game", "session_id": i["session_id"]} for i in api.sessions_list({"limit": 50})["items"] if i["sub"] == "bulkb.exe"], "action": "delete"})
check("bulk delete removes sessions", res["done"] == 2 and db.one("SELECT COUNT(*) n FROM game_sessions WHERE exe_name='bulkb.exe'")["n"] == 0)

# --- Steam cover art
check("cover match: exact beats DLC", I.pick_steam_match("Elden Ring", [{"type": "dlc", "name": "Elden Ring Shadow of the Erdtree", "id": 1}, {"type": "app", "name": "ELDEN RING", "id": 2}])["id"] == 2)
check("cover match: sequel is not confused with the original", I.pick_steam_match("Hades 2", [{"type": "app", "name": "Hades", "id": 1}]) is None and I.pick_steam_match("Hades II", [{"type": "app", "name": "Hades", "id": 1}]) is None)
check("cover match: unrelated names rejected", I.pick_steam_match("Zorblax", [{"type": "app", "name": "Portal", "id": 1}]) is None)
class FakeImg:
    status_code = 200; headers = {"Content-Type": "image/jpeg"}
    def iter_content(self, n): yield b"\xff\xd8jpegbytes"
STEAM = {"Elden Ring": [{"type": "app", "name": "ELDEN RING", "id": 1245620, "tiny_image": "http://tiny"}], "Obscure Game": [], "Phantom Game": [{"type": "app", "name": "An Entirely Different Game", "id": 99}], "Fallback Game": [{"type": "app", "name": "Fallback Game", "id": 77}]}
akamai_ok = {"v": True}
def fake_steam(method, url, **kw):
    calls.append((method, url, kw))
    if "storesearch" in url: return FakeResp({"items": STEAM.get(kw["params"]["term"], [])})
    if "appdetails" in url: return FakeResp({str(kw["params"]["appids"]): {"success": True, "data": {"header_image": "https://hdr.example/h.jpg"}}})
    if url.startswith("https://shared.akamai"): return FakeImg() if akamai_ok["v"] else FakeResp({}, 404)
    if url in ("https://hdr.example/h.jpg", "http://tiny"): return FakeImg()
    return FakeResp({}, 404)
I._request = fake_steam
for exe, name in (("eldenring.exe", "Elden Ring"), ("obscure.exe", "Obscure Game"), ("phantom.exe", "Phantom Game"), ("fallback.exe", "Fallback Game"), ("launcher.exe", "Launcher")):
    db.conn().execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, first_seen_at, is_ignored) VALUES (?,?,?,?,?)", (exe, name, "PC", db.now_iso(), 1 if exe == "launcher.exe" else 0)); db.conn().commit()
calls.clear()
check("cover: saved from the Steam header image", I.fetch_cover("eldenring.exe") == "saved" and I.cover_path("eldenring.exe") and I.cover_path("eldenring.exe").endswith("eldenring_exe.jpg") or I.cover_path("eldenring.exe"))
check("cover: file lives in the games-covers folder", "games-covers" in (I.cover_path("eldenring.exe") or ""))
calls.clear()
check("cover: already cached -> no network at all", I.fetch_cover("eldenring.exe") == "cached" and calls == [])
check("cover: ignored games (launchers) are skipped", I.fetch_cover("launcher.exe") == "skipped")
calls.clear()
check("cover: empty Steam result -> 'none' with NO permanent memory (retried later)", I.fetch_cover("obscure.exe") == "none" and not I._cover_file("obscure.exe").with_suffix(".none").exists())
calls.clear()
check("cover: an empty result is searched again on the next look", I.fetch_cover("obscure.exe") == "none" and len(calls) > 0)
calls.clear()
check("cover: candidates exist but none close enough -> 'none' with NO memory", I.fetch_cover("phantom.exe") == "none" and not I._cover_file("phantom.exe").with_suffix(".none").exists())
calls.clear()
check("cover: a previous miss is NOT skipped, it is searched again", I.fetch_cover("phantom.exe") == "none" and len(calls) > 0)
akamai_ok["v"] = False
check("cover: falls back to Steam's app details when the CDN path fails", I.fetch_cover("fallback.exe") == "saved")
akamai_ok["v"] = True
check("cover: force re-fetches a cover", I.fetch_cover("eldenring.exe", force=True) == "saved")
I._request = lambda *a, **k: (_ for _ in ()).throw(I.OfflineError("x"))
res = I.fetch_cover("eldenring.exe", force=True)
check("cover: offline returns 'none' (queue retries later)", res == "none")
I._request = fake_steam
db.conn().execute("DELETE FROM offline_queue"); db.conn().commit()
I.queue_cover("newgame.exe"); I.queue_cover("newgame.exe")
check("cover queue ignores duplicates", db.one("SELECT COUNT(*) n FROM offline_queue WHERE task_type='fetch_cover'")["n"] == 1)
db.conn().execute("DELETE FROM offline_queue"); db.conn().execute("UPDATE games SET display_name='Elden Ring' WHERE exe_name='eldenring.exe'"); db.conn().commit()
I._cover_file("eldenring.exe").unlink(missing_ok=True)
n_missing = I.queue_missing_covers()
_q = " ".join(r["payload"] for r in db.rows("SELECT payload FROM offline_queue"))
check("backfill queues coverless games, skips ignored", 'eldenring.exe' in _q and 'obscure.exe' in _q and 'phantom.exe' in _q and 'launcher.exe' not in _q)
I.process_queue()
check("queue downloads the cover and clears the task", I.cover_path("eldenring.exe") is not None and db.one("SELECT COUNT(*) n FROM offline_queue WHERE task_type='fetch_cover'")["n"] == 0)
api.game_update({"exe_name": "eldenring.exe", "display_name": "Elden Ring (my copy)"})
check("renaming a game re-queues a fresh cover search", any('eldenring.exe' in r["payload"] and '"force": true' in r["payload"] for r in db.rows("SELECT payload FROM offline_queue")))
check("games list exposes cover_path", [g for g in api.games_list({"status": "all"})["items"] if g["exe_name"] == "eldenring.exe"][0]["cover_path"] is not None)
I._request = real_request

# --- Rewind Wrapped numbers
api.session_add({"kind": "game", "exe_name": "wa.exe", "display_name": "Wrapped A", "started_at": "2025-03-10T10:00:00Z", "ended_at": "2025-03-10T13:00:00Z"})
api.session_add({"kind": "game", "exe_name": "wb.exe", "display_name": "Wrapped B", "started_at": "2025-03-12T10:00:00Z", "ended_at": "2025-03-12T11:00:00Z"})
api.session_add({"kind": "game", "exe_name": "wa.exe", "display_name": "Wrapped A", "started_at": "2025-04-12T10:00:00Z", "ended_at": "2025-04-12T11:00:00Z"})
api.session_add({"kind": "discord", "session_type": "voice_call", "started_at": "2025-03-14T20:00:00Z", "ended_at": "2025-03-14T22:00:00Z"})
for i, (ts, trk, art, ms) in enumerate((("2025-03-05T12:00:00Z", "t1", "Artist X, Artist Y", 200000), ("2025-03-06T12:00:00Z", "t1", "Artist X, Artist Y", 200000), ("2025-03-07T12:00:00Z", "t2", "Artist Z", 100000), ("2025-05-07T12:00:00Z", "t3", "Artist Q", 100000))):
    db.conn().execute("INSERT INTO spotify_plays VALUES (?,?,?,?,?,?)", (ts, trk, trk, art, None, ms)); db.conn().commit()
mk("wd:1", "anime", "completed", 12, 12, 0, 12, upd="2025-03-15T12:00:00Z"); mk("wd:2", "anime", "completed", 12, 12, 0, 12, upd="2025-03-20T12:00:00Z")
mk("wd:3", "movie", "completed", 1, 1, 0, None, upd="2025-03-21T12:00:00Z"); mk("wd:4", "movie", "completed", 1, 1, 0, None, upd="2025-04-21T12:00:00Z")
w = api.wrapped_stats({"period": "month", "year": 2025, "month": 3})
check("wrapped: label", w["label"] == "March 2025" and w["period"] == "month")
check("wrapped: top game by hours", w["games"]["top"][0]["name"] == "Wrapped A" and w["games"]["top"][0]["secs"] == 10800 and w["games"]["total_seconds"] == 14400)
check("wrapped: call hours", w["calls"]["seconds"] == 7200 and w["calls"]["count"] == 1)
check("wrapped: top artist uses first credited artist", w["music"]["top_artists"][0]["name"] == "Artist X" and w["music"]["top_track"]["name"] == "t1" and w["music"]["plays"] == 3)
check("wrapped: completed titles only in that month", w["watched"]["total"] == 3 and w["watched"]["by_type"]["anime"] == 2 and w["watched"]["by_type"]["movie"] == 1)
y = api.wrapped_stats({"period": "year", "year": 2025})
check("wrapped: year covers every month", y["label"] == "2025" and y["games"]["total_seconds"] == 18000 and y["music"]["plays"] == 4 and y["watched"]["total"] == 4)
e = api.wrapped_stats({"period": "month", "year": 2020, "month": 1})
check("wrapped: empty period is all zeros", e["games"]["top"] == [] and e["calls"]["seconds"] == 0 and e["music"]["top_artists"] == [] and e["watched"]["total"] == 0)
check("wrapped: December rolls into next year correctly", api.wrapped_stats({"period": "month", "year": 2025, "month": 12})["label"] == "December 2025")

# --- save a PNG
import base64 as b64
png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
out = os.path.join(tmp, "card.png"); api.save_image({"path": out, "data": "data:image/png;base64," + b64.b64encode(png).decode()})
check("save_image writes the PNG", open(out, "rb").read() == png)
for bad in ({"path": os.path.join(tmp, "x.txt"), "data": b64.b64encode(png).decode()}, {"path": out, "data": b64.b64encode(b"not a png").decode()}):
    try: api.save_image(bad); check("save_image rejects non-PNG", False)
    except api.UserError: check("save_image rejects non-PNG", True)

# --- JSON import can replace as well as merge
db.set_setting("tmdb_api_key", "keep-me")
jp3 = os.path.join(tmp, "snap.json"); api.export_json({"path": jp3})
db.conn().execute("INSERT INTO watchlist(id,media_type,title,genres,release_year,poster_url,status,progress,total_episodes,updated_at) VALUES ('x:extra','movie','Extra','A',2000,NULL,'plan_to_watch',0,1,'2026-01-01T00:00:00Z')"); db.conn().commit()
res = api.import_file({"path": jp3, "mode": "merge"})
check("JSON merge keeps data you added since the export", db.one("SELECT COUNT(*) n FROM watchlist WHERE id='x:extra'")["n"] == 1 and res["mode"] == "merge")
res = api.import_file({"path": jp3, "mode": "replace"})
check("JSON replace removes what isn't in the file", db.one("SELECT COUNT(*) n FROM watchlist WHERE id='x:extra'")["n"] == 0 and db.one("SELECT COUNT(*) n FROM watchlist WHERE id='wd:1'")["n"] == 1)
check("JSON replace keeps settings and saves a safety backup", db.get_setting("tmdb_api_key") == "keep-me" and os.path.exists(res["safety_backup"]) and res["mode"] == "replace")
bad = os.path.join(tmp, "bad.json"); json.dump({"app": "Rewind", "schema_version": 1, "data": {"watchlist": [{"title": "no id"}]}}, open(bad, "w"))
n_before = db.one("SELECT COUNT(*) n FROM watchlist")["n"]
try: api.import_file({"path": bad, "mode": "replace"}); check("damaged JSON is refused before anything is deleted", False)
except api.UserError: check("damaged JSON is refused before anything is deleted", db.one("SELECT COUNT(*) n FROM watchlist")["n"] == n_before)
orphan = os.path.join(tmp, "orphan.json"); json.dump({"app": "Rewind", "schema_version": 1, "data": {"game_sessions": [{"session_id": "z", "exe_name": "ghost.exe"}]}}, open(orphan, "w"))
try: api.import_file({"path": orphan, "mode": "replace"}); check("sessions for unknown games are refused", False)
except api.UserError: check("sessions for unknown games are refused", db.one("SELECT COUNT(*) n FROM watchlist")["n"] == n_before)


# --- watchlist sort options
def put(id_, title, mt, st, yr, added, upd):
    c_ = db.conn()
    c_.execute("INSERT INTO watchlist(id,media_type,title,genres,release_year,poster_url,status,progress,total_episodes,airing,latest_aired,added_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (id_, mt, title, "A", yr, None, st, 0, 12, 0, 12, added, upd)); c_.commit()
put("s:1", "banana", "movie", "completed", 2010, "2026-03-01T00:00:00Z", "2026-05-01T00:00:00Z")
put("s:2", "Apple", "anime", "watching", 2024, "2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z")
put("s:3", "cherry", "series", "plan_to_watch", None, "2026-02-01T00:00:00Z", "2026-04-01T00:00:00Z")
put("s:4", "Date", "anime", "dropped", 1999, "2026-04-01T00:00:00Z", "2026-03-01T00:00:00Z")
def wl(sort, reverse=False): return [i["id"] for i in api.watchlist_list({"sort": sort, "reverse": reverse})["items"] if i["id"].startswith("s:")]
check("sort by title (case-insensitive) and reversed", wl("title") == ["s:2", "s:1", "s:3", "s:4"] and wl("title", True) == ["s:4", "s:3", "s:1", "s:2"])
check("sort by status: watching, plan, completed, dropped", wl("status") == ["s:2", "s:3", "s:1", "s:4"] and wl("status", True) == ["s:4", "s:1", "s:3", "s:2"])
check("sort by year: newest first, no-year last either way", wl("year") == ["s:2", "s:1", "s:4", "s:3"] and wl("year", True) == ["s:4", "s:1", "s:2", "s:3"])
check("sort by type: movies, series, anime (ties by title)", wl("type") == ["s:1", "s:3", "s:2", "s:4"] and wl("type", True) == ["s:2", "s:4", "s:3", "s:1"])
check("sort by recently added", wl("added") == ["s:4", "s:1", "s:3", "s:2"] and wl("added", True) == ["s:2", "s:3", "s:1", "s:4"])
check("sort by recently modified (and the old 'recent' name)", wl("modified") == ["s:2", "s:1", "s:3", "s:4"] and wl("recent") == wl("modified") and wl("modified", True) == ["s:4", "s:3", "s:1", "s:2"])
api.watchlist_reorder({"ids": ["s:4", "s:2"]})
check("custom order puts your dragged titles first, in your order", wl("manual")[:2] == ["s:4", "s:2"] and wl("manual", True)[:2] == ["s:4", "s:2"])
I.add_to_watchlist({"id": "s:new", "media_type": "movie", "title": "Brand New", "genres": "A", "release_year": 2026, "poster_url": None, "total_episodes": 1})
check("a title records when it was added, and joins the top of custom order", db.one("SELECT added_at FROM watchlist WHERE id='s:new'")["added_at"] is not None and api.watchlist_list({"sort": "manual"})["items"][0]["id"] == "s:new")

# --- games: sorting + custom order (genre/year/platform filters are gone)
def put_game(exe, name, platform, seen, hours, last):
    c_ = db.conn()
    c_.execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, first_seen_at) VALUES (?,?,?,?)", (exe, name, platform, seen)); c_.commit()
    if hours:
        api.session_add({"kind": "game", "exe_name": exe, "started_at": last, "ended_at": db.iso(db.parse_iso(last) + timedelta(hours=hours))})
put_game("zeta.exe", "Zeta", "Steam", "2026-01-01T00:00:00Z", 3, "2026-01-10T10:00:00Z")
put_game("alpha.exe", "alpha", "Epic", "2026-03-01T00:00:00Z", 1, "2026-03-10T10:00:00Z")
put_game("mid.exe", "Mid", "GOG", "2026-02-01T00:00:00Z", 2, "2026-02-10T10:00:00Z")
put_game("never.exe", "Never", "PC", "2026-04-01T00:00:00Z", 0, None)
def gl(sort, reverse=False): return [g["exe_name"].split(".")[0] for g in api.games_list({"sort": sort, "reverse": reverse})["items"] if g["exe_name"] in ("zeta.exe", "alpha.exe", "mid.exe", "never.exe", "fresh.exe")]
check("games: most played (and least)", gl("playtime") == ["zeta", "mid", "alpha", "never"] and gl("playtime", True) == ["never", "alpha", "mid", "zeta"])
check("games: by name", gl("name") == ["alpha", "mid", "never", "zeta"] and gl("name", True) == ["zeta", "never", "mid", "alpha"])
check("games: last played, never-played always last", gl("last") == ["alpha", "mid", "zeta", "never"] and gl("last", True) == ["zeta", "mid", "alpha", "never"])
check("games: recently added", gl("added") == ["never", "alpha", "mid", "zeta"] and gl("added", True) == ["zeta", "mid", "alpha", "never"])
check("games: by platform", gl("platform") == ["alpha", "mid", "never", "zeta"])
api.games_reorder({"ids": ["MID.exe", "zeta.exe"]})
check("games: custom order (names are case-insensitive)", gl("manual")[:2] == ["mid", "zeta"])
api.session_add({"kind": "game", "exe_name": "fresh.exe", "display_name": "Fresh", "started_at": "2026-05-01T10:00:00Z", "ended_at": "2026-05-01T11:00:00Z"})
check("a newly discovered game joins the top of custom order", gl("manual")[0] == "fresh")
check("games list no longer needs filters, but still hides ignored games", "launcher.exe" not in [g["exe_name"] for g in api.games_list({})["items"]])

# --- your own game picture (Steam must never overwrite it)
from PIL import Image
db.conn().execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, first_seen_at) VALUES ('cust.exe','Cust Game','PC',?)", (db.now_iso(),)); db.conn().commit()
png1 = os.path.join(tmp, "big.png"); Image.new("RGBA", (2400, 1200), (255, 0, 0, 128)).save(png1)
png2 = os.path.join(tmp, "small.jpg"); Image.new("RGB", (300, 200), (0, 128, 255)).save(png2)
r1 = api.game_set_cover({"exe_name": "cust.exe", "path": png1})["cover_path"]
im1 = Image.open(r1)
check("custom picture: converted to a JPEG no bigger than 1000px", im1.format == "JPEG" and max(im1.size) == 1000 and "custom" in r1)
im1.close()
check("custom picture is reported by the games list", [g for g in api.games_list({"status": "all"})["items"] if g["exe_name"] == "cust.exe"][0]["has_custom_cover"] is True)
r2 = api.game_set_cover({"exe_name": "cust.exe", "path": png2})["cover_path"]
check("choosing another picture replaces the old one", r2 != r1 and not os.path.exists(r1) and len(list(db.covers_dir().glob("cust.exe.custom-*.jpg"))) == 1)
I._request = fake_steam; calls.clear(); STEAM["Cust Game"] = [{"type": "app", "name": "Cust Game", "id": 5}]
check("Steam lookup never touches a game with your picture", I.fetch_cover("cust.exe", force=True) == "custom" and calls == [] and I.cover_path("cust.exe") == r2)
db.conn().execute("DELETE FROM offline_queue"); db.conn().commit(); I.queue_missing_covers()
check("backfill skips games with your picture", not any("cust.exe" in r["payload"] for r in db.rows("SELECT payload FROM offline_queue")))
api.game_update({"exe_name": "cust.exe", "display_name": "Cust Game Renamed"}); I.process_queue()
check("renaming a game keeps your picture", I.cover_path("cust.exe") == r2)
I._request = real_request
txt = os.path.join(tmp, "notimage.png"); open(txt, "w").write("this is not an image")
for bad, why in (({"exe_name": "cust.exe", "path": txt}, "text file"), ({"exe_name": "cust.exe", "path": os.path.join(tmp, "nope.png")}, "missing file"), ({"exe_name": "nogame.exe", "path": png2}, "unknown game")):
    try: api.game_set_cover(bad); check(f"custom picture rejects {why}", False)
    except api.UserError: check(f"custom picture rejects {why}", True)
check("a rejected file leaves your current picture alone", I.cover_path("cust.exe") == r2)
import sys as _sys
tiny = os.path.join(tmp, "tiny.png"); Image.new("RGB", (40, 40)).save(tiny)
real_pil = _sys.modules.get("PIL"); _sys.modules["PIL"] = None          # pretend Pillow didn't get packaged
fb = api.game_set_cover({"exe_name": "cust.exe", "path": tiny})["cover_path"]
try: api.game_set_cover({"exe_name": "cust.exe", "path": txt}); fb_bad = False
except api.UserError: fb_bad = True
_sys.modules["PIL"] = real_pil
check("without the image library, real PNG/JPG/WebP files are still accepted (and junk is not)", os.path.exists(fb) and fb_bad)
api.game_clear_cover({"exe_name": "cust.exe"})
check("removing your picture deletes it and asks Steam for the artwork", not I.has_custom_cover("cust.exe") and any("cust.exe" in r["payload"] for r in db.rows("SELECT payload FROM offline_queue")))


# --- title details popup: live, one shape for everything, never stored
ANI_D = {"id": 777, "siteUrl": "https://anilist.co/anime/777", "title": {"romaji": "Sousou no Frieren", "english": "Frieren: Beyond Journey's End", "native": "葬送のフリーレン"},
         "description": "An elf mage.<br><br>Second <i>paragraph</i> &amp; more. ~!Big spoiler!~", "format": "TV", "status": "RELEASING", "episodes": None, "duration": 24,
         "season": "FALL", "seasonYear": 2023, "source": "MANGA", "countryOfOrigin": "JP", "startDate": {"year": 2023, "month": 9, "day": 29},
         "genres": ["Adventure", "Drama", "Fantasy"], "averageScore": 91, "trailer": {"id": "abc123", "site": "youtube"},
         "studios": {"nodes": [{"name": "MADHOUSE"}]}, "nextAiringEpisode": {"airingAt": 1765000000, "episode": 9},
         "tags": [{"name": "Secret Twist", "rank": 95, "isMediaSpoiler": True, "isGeneralSpoiler": False}, {"name": "Elf", "rank": 90, "isMediaSpoiler": False, "isGeneralSpoiler": False}, {"name": "Magic", "rank": 80, "isMediaSpoiler": False, "isGeneralSpoiler": False}],
         "characters": {"edges": [{"node": {"name": {"full": "Frieren"}}, "voiceActors": [{"name": {"full": "Atsumi Tanezaki"}}]}, {"node": {"name": {"full": "Fern"}}, "voiceActors": []}]}}
a = I.anilist_details(ANI_D)
check("details (anime): text cleaned (tags, entities, spoilers removed)", a["synopsis"] == "An elf mage.\n\nSecond paragraph & more.")
check("details (anime): title, original title, score, date, status, runtime", a["title"] == "Frieren: Beyond Journey's End" and a["original_title"] == "葬送のフリーレン" and a["score"] == 9.1 and a["release_date"] == "2023-09-29" and a["status"] == "airing" and a["runtime_minutes"] == 24)
check("details (anime): episodes aired from the next airing episode", a["episodes"] == {"total": None, "aired": 8})
check("details (anime): next episode with a UTC time", a["next_episode"]["number"] == 9 and a["next_episode"]["air_date"] == "2025-12-06T05:46:40Z")
check("details (anime): studio, country, genres, trailer", a["studios"] == ["MADHOUSE"] and a["countries"] == ["JP"] and a["genres"] == ["Adventure", "Drama", "Fantasy"] and a["trailer_url"] == "https://www.youtube.com/watch?v=abc123")
check("details (anime): cast is 'voice actor as character' (character alone if no voice actor)", a["cast"][0] == {"person": "Atsumi Tanezaki", "role": "Frieren"} and a["cast"][1] == {"person": "Fern", "role": None})
check("details (anime): anime-only block (format, source, season, romaji, non-spoiler tags)", a["anime"] == {"format": "TV series", "source": "Manga", "season": "Fall 2023", "romaji": "Sousou no Frieren", "tags": ["Elf", "Magic"]})
TV_D = {"id": 1396, "name": "Breaking Bad", "original_name": "Breaking Bad", "overview": "A chemistry teacher turns to crime.", "genres": [{"name": "Drama"}, {"name": "Crime"}],
        "vote_average": 8.912, "vote_count": 14000, "first_air_date": "2008-01-20", "status": "Ended", "number_of_episodes": 62, "episode_run_time": [],
        "last_episode_to_air": {"season_number": 5, "episode_number": 16, "runtime": 47}, "seasons": [{"season_number": 0, "episode_count": 9}, {"season_number": 1, "episode_count": 7}],
        "production_companies": [{"name": "Sony Pictures Television"}, {"name": "High Bridge"}], "origin_country": ["US"],
        "credits": {"cast": [{"name": "Bryan Cranston", "character": "Walter White"}, {"name": "Aaron Paul", "character": "Jesse Pinkman"}]},
        "videos": {"results": [{"site": "YouTube", "type": "Teaser", "key": "t1"}, {"site": "YouTube", "type": "Trailer", "key": "tr9", "official": True}]}}
b = I.tmdb_details(TV_D, "tv")
check("details (series): same fields as anime, and no anime block", set(b) == set(a) and b["anime"] is None)
check("details (series): title, score, date, status, runtime fallback", b["title"] == "Breaking Bad" and b["original_title"] is None and b["score"] == 8.9 and b["release_date"] == "2008-01-20" and b["status"] == "finished" and b["runtime_minutes"] == 47)
check("details (series): ended show -> confirmed episode total", b["episodes"] == {"total": 62, "aired": 62} and b["next_episode"] is None)
check("details (series): studios, country, cast, official trailer", b["studios"] == ["Sony Pictures Television", "High Bridge"] and b["countries"] == ["US"] and b["cast"][0] == {"person": "Bryan Cranston", "role": "Walter White"} and b["trailer_url"].endswith("tr9"))
tv_air = {"id": 5, "name": "Still Going", "status": "Returning Series", "vote_count": 0, "seasons": [{"season_number": 1, "episode_count": 10}, {"season_number": 2, "episode_count": 10}],
          "last_episode_to_air": {"season_number": 2, "episode_number": 4}, "next_episode_to_air": {"air_date": "2026-12-20", "season_number": 2, "episode_number": 5}}
c = I.tmdb_details(tv_air, "tv")
check("details (series): airing -> aired so far, total unknown, next episode as a running number", c["episodes"] == {"total": None, "aired": 14} and c["next_episode"] == {"number": 15, "air_date": "2026-12-20"} and c["status"] == "airing" and c["score"] is None)
MOV_D = {"id": 550, "title": "Fight Club", "original_title": "Fight Club", "overview": "An insomniac...", "release_date": "1999-10-15", "runtime": 139, "status": "Released",
         "vote_average": 8.4, "vote_count": 30000, "genres": [{"name": "Drama"}], "production_companies": [{"name": "Fox 2000 Pictures"}], "production_countries": [{"iso_3166_1": "US"}],
         "credits": {"cast": [{"name": "Brad Pitt", "character": "Tyler Durden"}]}, "videos": {"results": []}}
m_ = I.tmdb_details(MOV_D, "movie")
check("details (movie): same shape, runtime, no episodes, no trailer", set(m_) == set(a) and m_["runtime_minutes"] == 139 and m_["episodes"] is None and m_["trailer_url"] is None and m_["status"] == "finished" and m_["countries"] == ["US"])
check("details: links point at the right service", a["link"]["label"] == "AniList" and b["link"] == {"label": "TMDB", "url": "https://www.themoviedb.org/tv/1396"} and m_["link"]["url"].endswith("/movie/550"))

mk("anilist:777", "anime", "watching", 3, None, 1, 8); mk("tmdb:tv:1396", "series", "plan_to_watch", 0, 62, 0, 62); mk("tmdb:movie:550", "movie", "plan_to_watch", 0, 1, 0, None)
d_calls = []
def fake_details(method, url, **kw):
    d_calls.append((method, url, kw))
    if "graphql.anilist.co" in url: return FakeResp({"data": {"Media": ANI_D if kw["json"]["variables"]["id"] == 777 else None}})
    if url.endswith("/tv/1396"): return FakeResp(TV_D)
    if url.endswith("/movie/550"): return FakeResp(MOV_D)
    return FakeResp({}, 404)
def snapshot(): return (db.rows("SELECT * FROM watchlist ORDER BY id"), db.all_settings(), sorted(str(x.relative_to(tmp)) for x in __import__("pathlib").Path(tmp).rglob("*") if x.is_file() and not x.name.startswith("tracker.db")))
I._request = fake_details; db.set_setting("enable_tmdb", "1"); db.set_setting("tmdb_api_key", "k" * 32)
before = snapshot()
r1 = api.watchlist_details({"id": "anilist:777"}); r2 = api.watchlist_details({"id": "tmdb:tv:1396"}); r3 = api.watchlist_details({"id": "tmdb:movie:550"})
check("popup details: anime, series and movie all come back ok", [r["state"] for r in (r1, r2, r3)] == ["ok"] * 3 and r1["details"]["source"] == "anilist" and r2["details"]["source"] == "tmdb")
check("popup details: ONE request per title (credits + trailers ride along)", len(d_calls) == 3 and d_calls[1][2]["params"]["append_to_response"] == "credits,videos")
check("popup details are NOT stored anywhere (database, settings, files unchanged)", snapshot() == before)
db.set_setting("enable_tmdb", "0")
check("popup details: anime still work with TMDB off", api.watchlist_details({"id": "anilist:777"})["state"] == "ok")
r = api.watchlist_details({"id": "tmdb:tv:1396"})
check("popup details: series with TMDB off -> asks you to turn it on", r["state"] == "needs_tmdb" and "TMDB" in r["message"])
db.set_setting("enable_tmdb", "1"); db.set_setting("tmdb_api_key", "")
check("popup details: no TMDB key -> same helpful state", api.watchlist_details({"id": "tmdb:movie:550"})["state"] == "needs_tmdb")
db.set_setting("tmdb_api_key", "k" * 32)
mk("tmdb:tv:404", "series", "watching", 0, None, 0, None); mk("anilist:999", "anime", "watching", 0, None, 0, None); mk("odd:1", "anime", "watching", 0, None, 0, None)
check("popup details: title removed from TMDB / AniList / unknown source -> clear errors", [api.watchlist_details({"id": i})["state"] for i in ("tmdb:tv:404", "anilist:999", "odd:1")] == ["error"] * 3)
before_offline = snapshot()
I._request = lambda *a_, **k_: (_ for _ in ()).throw(I.OfflineError("no network"))
check("popup details: offline -> 'offline' state (the screen shows the no-wifi icon)", [api.watchlist_details({"id": i})["state"] for i in ("anilist:777", "tmdb:tv:1396")] == ["offline", "offline"])
check("going offline changed nothing on disk either", snapshot() == before_offline)
I._request = real_request

# --- "Info" in the search modal: details for a title BEFORE it is added ---
I._request = fake_details
m1 = api.media_details({"id": "anilist:777"}); m2 = api.media_details({"id": "tmdb:tv:1396"})
check("info (pre-add): works for titles NOT in the watchlist, same payload on repeat calls", [x["state"] for x in (m1, m2)] == ["ok"] * 2 and m1["details"]["source"] == "anilist" and api.media_details({"id": "anilist:777"})["details"] == m1["details"])
check("info (pre-add): unknown source / missing id -> clear error state", [api.media_details({"id": i})["state"] for i in ("odd:1", "")] == ["error"] * 2)
I._request = lambda *a_, **k_: (_ for _ in ()).throw(I.OfflineError("no network"))
check("info (pre-add): offline -> 'offline' state", api.media_details({"id": "anilist:777"})["state"] == "offline")
I._request = real_request

# --- away detection counts controller input
check("controller: pressing / pulling / pushing counts, rest and drift do not",
      T._gamepad_active(1, 0, 0, 0, 0, 0, 0) and T._gamepad_active(0, 200, 0, 0, 0, 0, 0) and T._gamepad_active(0, 0, 0, 20000, 0, 0, 0)
      and not T._gamepad_active(0, 0, 0, 0, 0, 0, 0) and not T._gamepad_active(0, 10, 0, 3000, -2000, 500, 100))
class Ctl:
    secs = 5.0
    def seconds_since_activity(self): return self.secs
ctl = Ctl()
for k, v in {"afk_enabled": "1", "afk_timeout_minutes": "10", "track_games": "1", "track_discord_client": "0", "track_discord_calls": "0"}.items():
    db.set_setting(k, v)
db.delete_setting("paused_until")
fake3 = [P("hades2.exe", r"C:\Games\steamapps\common\Hades II\Hades2.exe")]
psutil.process_iter = lambda attrs=None: iter(fake3)
real_idle = T.idle_seconds
T.idle_seconds = lambda: 1200.0          # keyboard + mouse idle for 20 minutes
tr3 = Tracker(lambda e: None); tr3.controller = ctl
tr3._tick()
check("recent controller input keeps the game running (not away)", "hades2.exe" in tr3.games and not tr3._afk)
ctl.secs = 1500.0                          # controller idle too
tr3._tick()
check("no keyboard, mouse or controller input -> away, session closed", tr3._afk and not tr3.games)
tr4 = Tracker(lambda e: None); tr4.controller = None
tr4._tick()
check("without a controller watcher, keyboard idle alone triggers away", tr4._afk)
T.idle_seconds = real_idle; psutil.process_iter = orig
db.set_setting("afk_enabled", "0")

# --- paging: slices, totals, tiebreak walks, snapshot freeze
now = db.utcnow()
# watchlist: total + page slicing, walking all pages covers every row exactly once
for i in range(12):
    api.watchlist_add({"item": {"id": f"pg:{i}", "media_type": "movie", "title": f"Paging Movie {i:02d}", "genres": "Drama", "release_year": 2030, "poster_url": None}})
w0 = api.watchlist_list({"limit": 5, "offset": 0})
check("watchlist page: total is the full count, slice is bounded", w0["total"] >= 12 and len(w0["items"]) == 5)
seen_ids, off = [], 0
while True:
    pg = api.watchlist_list({"limit": 5, "offset": off})
    seen_ids += [r["id"] for r in pg["items"]]
    off += 5
    if off >= pg["total"]:
        break
check("watchlist pages: walking slices covers every row exactly once", len(seen_ids) == len(set(seen_ids)) == w0["total"])

# games: playtime ties fall back to name, pages never dup or miss
for i in range(7):
    api.session_add({"kind": "game", "exe_name": f"pggame{i}.exe", "display_name": f"PG Game {i:02d}",
                     "started_at": db.iso(now - timedelta(days=30)), "ended_at": db.iso(now - timedelta(days=30) + timedelta(hours=1))})
g0 = api.games_list({"limit": 4, "offset": 0})
check("games page: total + bounded slice", g0["total"] >= 7 and len(g0["items"]) == 4)
seen_exe, off = [], 0
while True:
    pg = api.games_list({"limit": 4, "offset": off})
    seen_exe += [r["exe_name"] for r in pg["items"]]
    off += 4
    if off >= pg["total"]:
        break
check("games pages: no dup/miss across tied playtimes", len(seen_exe) == len(set(seen_exe)) == g0["total"])

# sessions: equal second-precision timestamps walk cleanly (keyset tiebreak).
# All rows start in the month 3 months back, which no other test (fixed dates
# or tracker "now" sessions) touches, so the month filter isolates them.
T1 = db.iso(now - timedelta(days=90))
for i in range(6):
    api.session_add({"kind": "game", "exe_name": f"pgtie{i}.exe", "display_name": "PGTIEZ",
                     "started_at": T1, "ended_at": db.iso(db.parse_iso(T1) + timedelta(minutes=30))})
    api.session_add({"kind": "discord", "session_type": "voice_call",
                     "started_at": T1, "ended_at": db.iso(db.parse_iso(T1) + timedelta(minutes=10))})
s0 = api.sessions_list({"month": T1[:7], "limit": 5, "offset": 0})
check("sessions page: total + bounded slice", s0["total"] == 12 and len(s0["items"]) == 5)
keys, off, snap = [], 0, s0["items"][0]["started_at"]
while True:
    pg = api.sessions_list({"month": T1[:7], "limit": 5, "offset": off})
    keys += [(r["started_at"], r["session_id"]) for r in pg["items"]]
    off += 5
    if off >= pg["total"]:
        break
check("sessions pages: equal timestamps never repeat or miss", len(keys) == len(set(keys)) == 12)
check("sessions snapshot: frozen page stays put", len(api.sessions_list({"month": T1[:7], "limit": 5, "offset": 5, "snapshot": snap})["items"]) == 5)
check("sessions month + snapshot combine", api.sessions_list({"month": T1[:7], "limit": 10, "snapshot": snap})["total"] == 12)
# The snapshot/new_count pair is checked under the `q` filter: the six tied game
# rows carry the display name, the discord rows don't (their sub is the session type).
api.session_add({"kind": "game", "exe_name": "pgtie9.exe", "display_name": "PGTIEZ",
                 "started_at": db.iso(now - timedelta(minutes=30)), "ended_at": db.iso(now - timedelta(minutes=29))})
frozen = api.sessions_list({"q": "PGTIEZ", "limit": 6, "offset": 0, "snapshot": snap})
check("sessions snapshot: new row counted but not mixed in", frozen["total"] == 6 and frozen["new_count"] == 1
      and all(r["started_at"] == snap for r in frozen["items"]))
live = api.sessions_list({"q": "PGTIEZ", "limit": 10})
check("sessions without snapshot: new row joins, new_count is zero", live["total"] == 7 and live["new_count"] == 0
      and live["items"][0]["started_at"] == db.iso(now - timedelta(minutes=30)))

# cross-page select-all: every id matching the filters, not just the visible page
res = api.watchlist_add({"item": {"id": "pg:w", "media_type": "movie", "title": "PGWatch", "genres": "Drama", "release_year": 2030, "poster_url": None}, "status": "watching"})
ids = api.watchlist_match_ids({"q": "PGWatch"})["ids"]
check("watchlist select-all: search filter returns exactly the matches", set(ids) == {res["id"]})
all_watching = api.watchlist_match_ids({"status": "watching"})["ids"]
live_watching = [r["id"] for r in api.watchlist_list({"status": "watching", "limit": 9999})["items"]]
check("watchlist select-all: matches the filtered list, across every page", set(all_watching) == set(live_watching) and res["id"] in set(all_watching))

# --- delete all data
(db.posters_dir() / "t_1.jpg").write_bytes(b"fake")
api.watchlist_add({"item": {"id": "w:1", "media_type": "series", "title": "Wipe Me", "genres": "Drama", "release_year": 2000, "poster_url": None, "total_episodes": 5}})
api.session_add({"kind": "game", "exe_name": "wipe.exe", "started_at": "2026-01-01T10:00:00Z", "ended_at": "2026-01-01T11:00:00Z"})
db.set_setting("tmdb_api_key", "secret-key"); db.set_setting("theme", "dark")
for bad in ({}, {"confirm": "delete"}, {"confirm": "yes"}):
    try: api.delete_all_data(bad); check(f"wipe needs exact confirmation {bad}", False)
    except api.UserError: check(f"wipe needs exact confirmation {bad}", True)
check("nothing deleted without confirmation", db.one("SELECT COUNT(*) n FROM watchlist")["n"] >= 1)
res = api.delete_all_data({"confirm": "DELETE", "reset_settings": False})
check("wipe empties every data table", all(db.one(f"SELECT COUNT(*) n FROM {t_}")["n"] == 0 for t_ in ("watchlist", "games", "game_sessions", "discord_sessions", "spotify_plays", "offline_queue")))
check("wipe reports what it deleted", res["counts"]["watchlist"] >= 1 and res["counts"]["game_sessions"] >= 1)
check("wipe clears search index", api.watchlist_list({"q": "wipe"})["items"] == [])
check("wipe removes cached posters", list(db.posters_dir().glob("*")) == [] and res["posters_removed"] >= 1)
check("wipe keeps settings by default", db.get_setting("tmdb_api_key") == "secret-key" and db.get_setting("theme") == "dark")
check("wipe saves a safety backup first", __import__("os").path.exists(res["safety_backup"]) and len(list(db.backups_dir().glob("pre-delete-*.db.gz"))) == 1)
api.watchlist_add({"item": {"id": "w:2", "media_type": "movie", "title": "After Wipe", "genres": "Drama", "release_year": 2001, "poster_url": None, "total_episodes": 1}})
check("app still works after wipe (fts + inserts)", len(api.watchlist_list({"q": "after"})["items"]) == 1)
res = api.delete_all_data({"confirm": "DELETE", "reset_settings": True})
check("reset_settings removes keys and restores defaults", db.get_setting("tmdb_api_key") is None and db.get_setting("theme") == "system" and db.get_setting("device_name"))
check("first-run card returns after full reset", api.get_home({})["first_run"] is True)

# --- home aggregate runs on populated + empty db
check("get_home works", "heatmap" in api.get_home({}) and "stats" in api.get_home({}))

print("\nALL PASSED" if not failed else "\nSOME FAILED"); sys.exit(1 if failed else 0)
