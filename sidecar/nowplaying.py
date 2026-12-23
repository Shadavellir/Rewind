"""Rewind - live "now playing" for Spotify on this PC.

Primary source:  Windows' own media session (the info behind the volume pop-up),
                 read through the `winrt` Python packages.
Fallback source: the Spotify desktop window title ("Artist - Song" while playing),
                 read with plain ctypes - no extra packages needed.

Only music that is actually *playing* is reported; paused / ads / idle -> None.
"""
from __future__ import annotations

import asyncio
import ctypes
import sys
import threading
from ctypes import wintypes
from typing import Callable

import psutil

import db

IS_WIN = sys.platform == "win32"
POLL_SECONDS = 2.0
PLAYING = 4  # GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing

# Titles Spotify shows when it is NOT playing a real track.
NOT_A_SONG = {"", "spotify", "spotify free", "spotify premium", "advertisement", "spotify - web player"}
IGNORED_WINDOW_TITLES = {"chrome legacy window", "default ime", "msctfime ui", "gdi+ window"}

NowPlaying = dict  # {"title": str, "artist": str, "source": "windows-media" | "window-title"}


def _clean(title: str | None, artist: str | None, source: str) -> NowPlaying | None:
    title = (title or "").strip()
    if title.lower() in NOT_A_SONG:
        return None
    return {"title": title, "artist": (artist or "").strip(), "source": source}


# --------------------------------------------------------------------------
# Source 1: Windows media session (SMTC) via the winrt packages
# --------------------------------------------------------------------------
class _SmtcReader:
    def __init__(self) -> None:
        self.manager_cls = None
        self.manager = None
        self.loop = asyncio.new_event_loop()
        self.error: str | None = None
        try:
            from winrt.windows.media.control import (  # type: ignore[import-not-found]
                GlobalSystemMediaTransportControlsSessionManager as Manager,
            )
            self.manager_cls = Manager
        except Exception as e:  # not installed / not packaged / not Windows
            self.error = f"{type(e).__name__}: {e}"

    @property
    def available(self) -> bool:
        return self.manager_cls is not None

    async def _read(self) -> NowPlaying | None:
        if self.manager is None:
            self.manager = await self.manager_cls.request_async()
        for session in self.manager.get_sessions():
            app_id = (session.source_app_user_model_id or "").lower()
            if "spotify" not in app_id:
                continue
            if int(session.get_playback_info().playback_status) != PLAYING:
                continue
            props = await session.try_get_media_properties_async()
            if props is not None:
                found = _clean(props.title, props.artist, "windows-media")
                if found:
                    return found
        return None

    def read(self) -> NowPlaying | None:
        try:
            return self.loop.run_until_complete(self._read())
        except Exception as e:
            self.manager = None  # re-request next time
            self.error = f"{type(e).__name__}: {e}"
            raise


# --------------------------------------------------------------------------
# Source 2: Spotify window title (no dependencies)
# --------------------------------------------------------------------------
def _read_window_title() -> NowPlaying | None:
    if not IS_WIN:
        return None
    pids = set()
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info.get("name") or "").lower() == "spotify.exe":
                pids.add(p.pid)
        except (psutil.Error, OSError):
            continue
    if not pids:
        return None

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    titles: list[str] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                titles.append(buf.value)
        return True

    user32.EnumWindows(enum_proc(callback), 0)
    for t in titles:
        if t.strip().lower() in IGNORED_WINDOW_TITLES or " - " not in t:
            continue
        artist, _, song = t.partition(" - ")
        found = _clean(song, artist, "window-title")
        if found:
            return found
    return None


# --------------------------------------------------------------------------
# Watcher thread
# --------------------------------------------------------------------------
class NowPlayingWatcher(threading.Thread):
    """Polls every couple of seconds and calls `on_change(info_or_None)` when it changes."""

    def __init__(self, on_change: Callable[[NowPlaying | None], None]) -> None:
        super().__init__(daemon=True, name="now-playing")
        self.on_change = on_change
        self._halt = threading.Event()
        self._last: NowPlaying | None = None
        self._smtc: _SmtcReader | None = None

    def stop(self) -> None:
        self._halt.set()

    def _poll(self) -> NowPlaying | None:
        if not IS_WIN:
            return None
        if self._smtc is None:
            self._smtc = _SmtcReader()
            if not self._smtc.available:
                print(f"now-playing: Windows media reader unavailable ({self._smtc.error}); "
                      "using Spotify window title instead", file=sys.stderr, flush=True)
        if self._smtc.available:
            try:
                return self._smtc.read()
            except Exception as e:
                print(f"now-playing: media session read failed ({e}); using window title",
                      file=sys.stderr, flush=True)
        return _read_window_title()

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                found = self._poll() if db.get_bool("track_now_playing") else None
            except Exception as e:
                print(f"now-playing error: {e!r}", file=sys.stderr, flush=True)
                found = None
            key = (found or {}).get("title"), (found or {}).get("artist")
            last_key = (self._last or {}).get("title"), (self._last or {}).get("artist")
            if key != last_key:
                self._last = found
                try:
                    self.on_change(found)
                except Exception as e:
                    print(f"now-playing callback error: {e!r}", file=sys.stderr, flush=True)
            self._halt.wait(POLL_SECONDS)
