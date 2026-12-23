"""Rewind worker.

  rewind-worker daemon                run tracking + JSON IPC on stdin/stdout (used by Tauri)
  rewind-worker export-db PATH        write a full .db backup
  rewind-worker export-json PATH      write a portable .json file
  rewind-worker import PATH [--replace]   import a .db (merge by default) or .json (always merge)
  rewind-worker sync                  run one Spotify sync + retry the offline queue

IPC protocol (one JSON object per line):
  UI  -> worker : {"id": 7, "method": "get_home", "params": {...}}
  worker -> UI  : {"type": "response", "id": 7, "ok": true, "result": ...}
                  {"type": "status", ...}   (tray tooltip data, every state change / 30 s)
                  {"type": "ready", ...}    (once, after the database is initialised)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import api
import db
import integrations
import portability
from nowplaying import NowPlayingWatcher
from tracker import ControllerWatcher, Tracker

VERSION = "0.1.21"
_out_lock = threading.Lock()


def emit(obj: dict) -> None:
    line = json.dumps(obj, ensure_ascii=False, default=str)
    with _out_lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def _utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


# --------------------------------------------------------------------------
# Daemon
# --------------------------------------------------------------------------
def _handle(req: dict) -> None:
    rid = req.get("id")
    method = req.get("method")
    try:
        fn = api.METHODS.get(method)
        if fn is None:
            raise api.UserError(f"Unknown method: {method}")
        result = fn(req.get("params") or {})
        emit({"type": "response", "id": rid, "ok": True, "result": result})
    except api.UserError as e:
        emit({"type": "response", "id": rid, "ok": False, "error": str(e)})
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        emit({"type": "response", "id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"})


def _maintenance(stop: threading.Event) -> None:
    """Daily backups, offline-queue retries, 30-minute Spotify polling."""
    last_backup = last_queue = last_spotify = last_meta = last_covers = 0.0
    time.sleep(5)
    while not stop.is_set():
        now = time.monotonic()
        try:
            if now - last_backup >= 3600 or last_backup == 0.0:
                portability.daily_backup_if_needed()
                last_backup = now
            if now - last_queue >= 60:
                integrations.process_queue()
                last_queue = now
            if now - last_covers >= 1800 or last_covers == 0.0:   # games found before covers existed
                last_covers = now
                integrations.queue_missing_covers()
            if now - last_meta >= 600 or last_meta == 0.0:   # due-check is cheap; runs at most daily
                last_meta = now
                try:
                    integrations.refresh_if_due()
                except (integrations.OfflineError, integrations.ApiError):
                    pass  # offline or API hiccup: not marked done, so it retries in ~10 minutes
            if now - last_spotify >= 1800 or last_spotify == 0.0:
                if db.get_bool("track_spotify") and db.get_setting("spotify_refresh_token"):
                    try:
                        integrations.spotify_sync()
                    except (integrations.OfflineError, integrations.ApiError):
                        pass  # offline -> queued; API errors surface in the UI
                last_spotify = now
        except Exception:
            traceback.print_exc(file=sys.stderr)
        stop.wait(15)


def run_daemon() -> int:
    db.init_db()
    stop = threading.Event()
    tracker = Tracker(emit)
    tracker.controller = ControllerWatcher()
    tracker.controller.start()
    # Hide catalog entries that matched the exclusion rules but got in before the rules knew them.
    tracker.auto_ignore_junk_games()
    api.init(tracker)
    emit({"type": "ready", "version": VERSION, "data_dir": str(db.data_dir())})

    threading.Thread(target=tracker.run, name="tracker", daemon=True).start()
    now_playing = NowPlayingWatcher(tracker.set_now_playing)
    now_playing.start()
    threading.Thread(target=_maintenance, args=(stop,), name="maintenance", daemon=True).start()
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rpc")

    def read_stdin() -> None:
        # EOF here means Tauri closed our stdin (app quit) -> flush and exit cleanly.
        while True:
            line = sys.stdin.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except ValueError:
                continue
            if req.get("method") == "shutdown":
                emit({"type": "response", "id": req.get("id"), "ok": True, "result": {"bye": True}})
                break
            pool.submit(_handle, req)
        stop.set()

    threading.Thread(target=read_stdin, name="stdin", daemon=True).start()
    stop.wait()
    now_playing.stop()
    tracker.shutdown()          # writes final session durations
    pool.shutdown(wait=False)
    sys.stdout.flush()
    os._exit(0)                 # no orphaned threads / processes


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    parser = argparse.ArgumentParser(prog="rewind-worker")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("daemon")
    for name in ("export-db", "export-json"):
        sub.add_parser(name).add_argument("path")
    imp = sub.add_parser("import")
    imp.add_argument("path")
    imp.add_argument("--replace", action="store_true", help="replace instead of merge (.db only)")
    sub.add_parser("sync")
    args = parser.parse_args(argv)

    if args.cmd in (None, "daemon"):
        return run_daemon()

    db.init_db()
    try:
        if args.cmd == "export-db":
            print(json.dumps(portability.export_db(args.path)))
        elif args.cmd == "export-json":
            print(json.dumps(portability.export_json(args.path)))
        elif args.cmd == "import":
            info = portability.inspect_file(args.path)
            if not info["ok"]:
                print(info["error"], file=sys.stderr)
                return 2
            if info["kind"] == "json":
                res = portability.import_json(args.path)
            elif args.replace:
                res = portability.replace_db(args.path)
            else:
                res = portability.merge_db(args.path)
            print(json.dumps(res))
        elif args.cmd == "sync":
            res = {"queue_done": integrations.process_queue()}
            if db.get_setting("spotify_refresh_token"):
                res["spotify"] = integrations.spotify_sync()
            print(json.dumps(res))
    except (integrations.OfflineError, integrations.ApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
