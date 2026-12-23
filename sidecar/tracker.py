"""Rewind - OS scanner: games (psutil), Discord client + voice (pycaw), AFK (ctypes).

Every active session is written to SQLite the moment it starts and refreshed every
60 seconds, so a crash or power loss costs at most one minute of tracking.
"""
from __future__ import annotations

import ctypes
import re
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import psutil

import db

IS_WIN = sys.platform == "win32"
SCAN_INTERVAL = 15          # seconds between process scans
CHECKPOINT_INTERVAL = 60    # seconds between DB flushes of active sessions
STATUS_INTERVAL = 30        # seconds between forced status emissions
SUSPEND_GAP = 120           # a gap bigger than this between ticks = sleep/hibernate
SUSPECT_INTERVAL = 60       # seconds between "looks like a game" candidate sweeps
MIN_SUSPECT_AGE = 45        # a candidate must have been running this long (skips updaters)

DISCORD_EXES = {"discord.exe", "discordptb.exe", "discordcanary.exe"}

# --------------------------------------------------------------------------
# Game detection knowledge
# --------------------------------------------------------------------------
IGNORED_PATTERNS = re.compile(
    r"crash|anticheat|easyanticheat|^eac_|beservice|battleye|vcredist|vc_redist|dxsetup|"
    r"dotnet|directx|setup|unins|install|cefsubprocess|webhelper|crashpad|"
    r"wallpaper(32|64)|webwallpaper|^vr(server|monitor|compositor|dashboard|startup)|"
    r"^steam|losslessscaling|^ue4prereq|^redist|gameoverlay|hardwareupdater|^godot",
    re.IGNORECASE,
)

KNOWN_GAMES: dict[str, str] = {
    "valorant-win64-shipping.exe": "VALORANT", "cs2.exe": "Counter-Strike 2",
    "csgo.exe": "Counter-Strike: Global Offensive", "dota2.exe": "Dota 2",
    "eldenring.exe": "Elden Ring", "fortniteclient-win64-shipping.exe": "Fortnite",
    "gta5.exe": "Grand Theft Auto V", "rdr2.exe": "Red Dead Redemption 2",
    "witcher3.exe": "The Witcher 3", "cyberpunk2077.exe": "Cyberpunk 2077",
    "overwatch.exe": "Overwatch 2", "r5apex.exe": "Apex Legends",
    "league of legends.exe": "League of Legends", "rocketleague.exe": "Rocket League",
    "tslgame.exe": "PUBG: Battlegrounds", "rainbowsix.exe": "Rainbow Six Siege",
    "bg3.exe": "Baldur's Gate 3", "bg3_dx11.exe": "Baldur's Gate 3",
    "hogwartslegacy.exe": "Hogwarts Legacy", "starfield.exe": "Starfield",
    "helldivers2.exe": "Helldivers 2", "palworld-win64-shipping.exe": "Palworld",
    "terraria.exe": "Terraria", "stardew valley.exe": "Stardew Valley",
    "hades.exe": "Hades", "hollow_knight.exe": "Hollow Knight", "among us.exe": "Among Us",
    "fc24.exe": "EA Sports FC 24", "fc25.exe": "EA Sports FC 25",
    "ffxiv_dx11.exe": "Final Fantasy XIV", "wow.exe": "World of Warcraft",
    "genshinimpact.exe": "Genshin Impact", "starrail.exe": "Honkai: Star Rail",
    "zenlesszonezero.exe": "Zenless Zone Zero", "forzahorizon5.exe": "Forza Horizon 5",
    "robloxplayerbeta.exe": "Roblox", "javaw.exe": "Java game (rename me)",
}

# Real store / library folders: a process running from one of these is auto-tracked.
# Deliberately narrow — a bare \games\ folder is NOT trusted, it only flags a
# candidate (see _suspect_pass), because updaters and helpers live there too.
LIBRARY_MARKERS = [
    ("\\steamapps\\common\\", "Steam"),
    ("\\epic games\\", "Epic"),
    ("\\gog galaxy\\games\\", "GOG"),
    ("\\gog games\\", "GOG"),
    ("\\riot games\\", "Riot"),
    ("\\ubisoft game launcher\\games\\", "Ubisoft"),
    ("\\origin games\\", "EA"),
    ("\\ea games\\", "EA"),
    ("\\xboxgames\\", "Xbox"),
]
PATH_EXCLUDES = ("\\epic games\\launcher\\", "\\riot games\\riot client\\", "\\epic online services\\")
# System / application trees that are never candidate game locations.
SYSTEM_PATH_EXCLUDES = ("\\windows\\", "\\windowsapps\\", "\\programdata\\", "\\microsoft\\",
                       "\\mozilla\\", "\\python", "\\nodejs")
# Well-known non-game executables: even when they satisfy a candidate signal
# (fullscreen + GPU), they would only be noise in the pending list.
NON_GAME_EXES = {
    "chrome.exe", "msedge.exe", "explorer.exe", "code.exe", "vlc.exe",
    "powerpnt.exe", "winword.exe", "excel.exe", "outlook.exe",
    "unity.exe", "devenv.exe",
}

# Loaded-DLL fingerprints of game engines. No installer, updater or office app
# ever links these, so one hit is a strong "this is a game" signal.
ENGINE_MODULES: dict[str, str] = {
    "unityplayer": "Unity",
    "il2cpp": "Unity",
    "unrealengine": "Unreal Engine",
    "openvr": "OpenVR",
    "steam_api": "Steamworks",
    "cryengine": "CryEngine",
}
# A full-screen window that pushes the GPU (has these modules) is a game in
# most cases; maximized browsers are excluded via NON_GAME_EXES.
GPU_MODULES = ("d3d11.dll", "d3d12.dll", "dxgi.dll")


def _guess_display(exe_name: str, exe_path: str | None) -> str:
    if exe_name in KNOWN_GAMES:
        return KNOWN_GAMES[exe_name]
    if exe_path:
        m = re.search(r"\\steamapps\\common\\([^\\]+)\\", exe_path, re.IGNORECASE)
        if m:
            return m.group(1)
    base = re.sub(r"(-win(64|32)(-shipping)?)?\.exe$", "", exe_name, flags=re.IGNORECASE)
    return re.sub(r"[-_]+", " ", base).strip().title() or exe_name


def classify_exe(exe_name: str, exe_path: str | None) -> tuple[str, str] | None:
    """Return (display_name, platform) if this process looks like a game."""
    if IGNORED_PATTERNS.search(exe_name):
        return None
    norm = (exe_path or "").lower().replace("/", "\\")
    if any(x in norm for x in PATH_EXCLUDES):
        return None
    if exe_name in KNOWN_GAMES:
        platform = "PC"
        for frag, plat in LIBRARY_MARKERS:
            if frag in norm:
                platform = plat
                break
        return KNOWN_GAMES[exe_name], platform
    for frag, plat in LIBRARY_MARKERS:
        if frag in norm:
            return _guess_display(exe_name, exe_path), plat
    return None


# --------------------------------------------------------------------------
# Windows helpers
# --------------------------------------------------------------------------
class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    if not IS_WIN:
        return 0.0
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):  # type: ignore[attr-defined]
            return 0.0
        tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF  # type: ignore[attr-defined]
        return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _fullscreen_pids() -> set[int]:
    """PIDs of visible top-level windows that cover the whole primary screen
    (full-screen or borderless-window). Maximised apps count too — the caller
    cross-checks them against GPU/engine signals before calling it a game."""
    if not IS_WIN:
        return set()
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    screen_w, screen_h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    found: set[int] = set()
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RECT)]

    def _cb(hwnd: int, _lparam) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.GetParent(hwnd):
            return True
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        if pid.value:
            r = _RECT()
            if user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r)):
                if r.right - r.left >= screen_w and r.bottom - r.top >= screen_h:
                    found.add(pid.value)
        return True

    user32.EnumWindows(
        ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_cb), None)
    return found


# Controller input (XInput = Xbox-style pads, also PlayStation/other pads through Steam Input / DS4Windows)
STICK_DEADZONE = 10000   # of 32767; ignores stick drift
TRIGGER_THRESHOLD = 30   # of 255


def _gamepad_active(buttons: int, left_trigger: int, right_trigger: int,
                    lx: int, ly: int, rx: int, ry: int) -> bool:
    """True if the pad is being used (button held, trigger pulled, or stick pushed past the deadzone)."""
    return bool(
        buttons
        or left_trigger > TRIGGER_THRESHOLD or right_trigger > TRIGGER_THRESHOLD
        or max(abs(lx), abs(ly), abs(rx), abs(ry)) > STICK_DEADZONE
    )


class _XInputGamepad(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class _XInputState(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", _XInputGamepad)]


class ControllerWatcher(threading.Thread):
    """Samples XInput pads 4x a second so gamepad play counts as 'not idle'."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="controller")
        self._halt = threading.Event()
        self._last = 0.0  # monotonic time of the last controller input; 0 = never seen

    def stop(self) -> None:
        self._halt.set()

    def seconds_since_activity(self) -> float:
        return float("inf") if self._last == 0.0 else time.monotonic() - self._last

    @staticmethod
    def _load():
        for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                dll = ctypes.WinDLL(name)  # type: ignore[attr-defined]
                fn = dll.XInputGetState
                fn.argtypes = [ctypes.c_uint, ctypes.POINTER(_XInputState)]
                fn.restype = ctypes.c_uint
                return fn
            except (OSError, AttributeError):
                continue
        return None

    def run(self) -> None:
        if not IS_WIN:
            return
        get_state = self._load()
        if get_state is None:
            print("controller: XInput not available; controller input won't count as activity",
                  file=sys.stderr, flush=True)
            return
        next_check = [0.0] * 4       # empty slots are polled rarely (it is comparatively slow)
        enabled, enabled_at = True, 0.0
        state = _XInputState()
        while not self._halt.is_set():
            now = time.monotonic()
            if now - enabled_at > 2.0:  # only poll the pads while away detection is on
                enabled, enabled_at = db.get_bool("afk_enabled"), now
            if enabled:
                for slot in range(4):
                    if now < next_check[slot]:
                        continue
                    if get_state(slot, ctypes.byref(state)) != 0:  # not connected
                        next_check[slot] = now + 2.0
                        continue
                    g = state.Gamepad
                    if _gamepad_active(g.wButtons, g.bLeftTrigger, g.bRightTrigger,
                                       g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY):
                        self._last = now
            self._halt.wait(0.25 if enabled else 1.0)


_audio_warned = False


def discord_capture_active() -> tuple[bool, str | None]:
    """True when Discord holds an *active* microphone (capture) audio session."""
    global _audio_warned
    if not IS_WIN:
        return False, None
    try:
        import comtypes
        try:
            from pycaw.pycaw import (IAudioSessionControl2, IAudioSessionManager2,
                                     IMMDeviceEnumerator, EDataFlow)
            from pycaw.constants import CLSID_MMDeviceEnumerator
        except ImportError:  # older / newer pycaw layouts
            from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
            from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
            from pycaw.constants import CLSID_MMDeviceEnumerator, EDataFlow

        enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
        devices = []
        try:
            coll = enumerator.EnumAudioEndpoints(EDataFlow.eCapture.value, 1)  # active only
            devices = [coll.Item(i) for i in range(coll.GetCount())]
        except Exception:
            for role in (0, 2):
                try:
                    devices.append(enumerator.GetDefaultAudioEndpoint(EDataFlow.eCapture.value, role))
                except Exception:
                    pass
        for dev in devices:
            iface = dev.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
            mgr = iface.QueryInterface(IAudioSessionManager2)
            sessions = mgr.GetSessionEnumerator()
            for i in range(sessions.GetCount()):
                ctl = sessions.GetSession(i)
                ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                if ctl2.GetProcessId() == 0:
                    continue
                try:
                    name = psutil.Process(ctl2.GetProcessId()).name().lower()
                except psutil.Error:
                    continue
                if name in DISCORD_EXES and ctl.GetState() == 1:  # 1 = AudioSessionStateActive
                    return True, None
        return False, None
    except Exception as e:  # pycaw/COM problems must never crash the tracker
        msg = f"Audio session check failed: {e}"
        if not _audio_warned:
            _audio_warned = True
            print(msg, file=sys.stderr, flush=True)
        return False, msg


# --------------------------------------------------------------------------
# Tracker
# --------------------------------------------------------------------------
@dataclass
class Active:
    session_id: str
    key: str
    started: datetime
    table: str  # 'game_sessions' | 'discord_sessions'


class Tracker:
    def __init__(self, emit: Callable[[dict], None]):
        self.emit = emit
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.games: dict[str, Active] = {}
        self.client: Active | None = None
        self.call: Active | None = None
        self._last_tick: datetime | None = None
        self._last_checkpoint = 0.0
        self._last_status = 0.0
        self._last_sig: tuple | None = None
        self._audio_error: str | None = None
        self._afk = False
        self.now_playing: dict | None = None
        self.controller: ControllerWatcher | None = None  # set by main
        self._last_suspect = 0.0
        self._module_cache: dict[str, tuple[str | None, bool]] = {}

    # ---- control -------------------------------------------------------
    def run(self) -> None:
        if IS_WIN:
            try:
                import comtypes
                comtypes.CoInitialize()
            except Exception:
                pass
        while not self.stop_event.is_set():
            try:
                with self.lock:
                    self._tick()
            except Exception as e:  # never die
                print(f"tracker error: {e!r}", file=sys.stderr, flush=True)
            self.wake.wait(SCAN_INTERVAL)
            self.wake.clear()

    def shutdown(self) -> None:
        self.stop_event.set()
        self.wake.set()
        if self.controller:
            self.controller.stop()
        with self.lock:
            now = db.utcnow()
            self._close_all(now)

    def reset(self) -> None:
        """Forget in-memory sessions (used after the database is replaced)."""
        with self.lock:
            self.games.clear()
            self.client = None
            self.call = None
            self._module_cache.clear()

    def auto_ignore_junk_games(self) -> int:
        """One-time pass over the catalog: hide entries the exclusion rules match
        (Steam overlay helpers, updater utilities, ...) so they stop showing up as games."""
        n = 0
        for r in db.rows("SELECT exe_name FROM games WHERE is_ignored = 0"):
            if IGNORED_PATTERNS.search(r["exe_name"]):
                c = db.conn()
                c.execute("UPDATE games SET is_ignored = 1 WHERE exe_name = ?", (r["exe_name"],))
                c.commit()
                n += 1
        return n

    def _module_signals(self, p: psutil.Process, exe_name: str) -> tuple[str | None, bool]:
        """(engine label or None, has GPU module). Cached per exe: a process's
        loaded modules don't change while it runs, and a re-launch loads the same ones."""
        cached = self._module_cache.get(exe_name)
        if cached is not None:
            return cached
        engine: str | None = None
        has_d3d = False
        try:
            for m in p.memory_maps():
                base = (m.path or "").rsplit("\\", 1)[-1].lower()
                if not base:
                    continue  # unnamed shared-memory regions have no file behind them
                if engine is None:
                    for frag, label in ENGINE_MODULES.items():
                        if frag in base:
                            engine = label
                            break
                if not has_d3d and base in GPU_MODULES:
                    has_d3d = True
        except (psutil.Error, OSError):
            return engine, has_d3d  # unreadable (protected process): leave uncached, retry next sweep
        self._module_cache[exe_name] = (engine, has_d3d)
        return engine, has_d3d

    def _suspect_pass(self, now: datetime) -> None:
        """Sweep for processes that *look* like games but live outside any known
        library (manually installed copies, indie games, ...). A process becomes a
        pending candidate when it satisfies any strong signal:
          - it loads a game-engine DLL (Unity, Unreal, OpenVR, ...), or
          - it owns a full-screen/borderless window that pushes the GPU, or
          - it runs from a bare \\games\\ folder (not a store library).
        Candidates wait in pending_games until the user confirms them once."""
        catalog = {r["exe_name"] for r in db.rows("SELECT exe_name FROM games")}
        pending = {r["exe_name"] for r in db.rows("SELECT exe_name FROM pending_games")}
        fs_pids = _fullscreen_pids()
        added = 0
        for p in psutil.process_iter(["pid", "name", "exe", "create_time"]):
            try:
                name = (p.info.get("name") or "").lower()
                path = p.info.get("exe") or ""
                if not name or not path:
                    continue
                if name in catalog or name in pending:
                    continue
                if IGNORED_PATTERNS.search(name) or name in NON_GAME_EXES:
                    continue
                npath = path.lower().replace("/", "\\")
                if any(x in npath for x in (*PATH_EXCLUDES, *SYSTEM_PATH_EXCLUDES)):
                    continue
                hint: str | None = None
                if "\\games\\" in npath and not any(f in npath for f, _ in LIBRARY_MARKERS):
                    hint = "Lives in a games folder"
                if hint is None:
                    engine, has_d3d = self._module_signals(p, name)
                    if engine:
                        hint = f"Runs on the {engine} engine"
                    elif p.info.get("pid") in fs_pids and has_d3d:
                        hint = "Runs in a full-screen window"
                if hint is None:
                    continue
                age = time.time() - float(p.info.get("create_time") or 0)
                if age < MIN_SUSPECT_AGE:
                    continue
                c = db.conn()
                cur = c.execute(
                    "INSERT OR IGNORE INTO pending_games(exe_name, display_name, hint, first_seen_at) "
                    "VALUES (?,?,?,?)", (name, _guess_display(name, path), hint, db.iso(now)))
                if cur.rowcount:
                    c.commit()
                    added += 1
            except (psutil.Error, OSError):
                continue
        if added:
            print(f"suspect pass: {added} new game candidate(s)", file=sys.stderr, flush=True)

    def set_pause(self, minutes: int | None) -> dict:
        if minutes:
            until = db.utcnow() + timedelta(minutes=int(minutes))
            db.set_setting("paused_until", db.iso(until))
        else:
            db.delete_setting("paused_until")
        self.wake.set()
        return {"paused_until": db.get_setting("paused_until")}

    # ---- one scan ------------------------------------------------------
    def _paused_until(self, now: datetime) -> datetime | None:
        raw = db.get_setting("paused_until")
        if not raw:
            return None
        try:
            until = db.parse_iso(raw)
        except ValueError:
            db.delete_setting("paused_until")
            return None
        if until <= now:
            db.delete_setting("paused_until")
            return None
        return until

    def _tick(self) -> None:
        now = db.utcnow()
        # Sleep / hibernate: do not count the time the PC was off.
        if self._last_tick and (now - self._last_tick).total_seconds() > SUSPEND_GAP:
            self._close_all(self._last_tick)
        self._last_tick = now

        paused_until = self._paused_until(now)
        idle = idle_seconds()
        if self.controller is not None:  # gamepad input also counts as being here
            idle = min(idle, self.controller.seconds_since_activity())
        afk_on = db.get_bool("afk_enabled")
        timeout = db.get_int("afk_timeout_minutes", 10) * 60
        self._afk = bool(afk_on and idle >= timeout)
        trimmed_end = now - timedelta(seconds=idle) if self._afk else now

        procs: dict[str, str | None] = {}
        for p in psutil.process_iter(["name", "exe"]):
            try:
                name = (p.info.get("name") or "").lower()
                if name:
                    procs.setdefault(name, p.info.get("exe"))
            except (psutil.Error, OSError):
                continue

        # -- games --
        wanted: dict[str, tuple[str, str] | None] = {}
        if db.get_bool("track_games") and not paused_until and not self._afk:
            catalog = {r["exe_name"]: r for r in db.rows("SELECT exe_name, is_ignored FROM games")}
            for name, path in procs.items():
                # Exclusions apply to cataloged executables too: junk that slipped into the
                # games table (overlays, updaters, ...) gets marked ignored, never tracked.
                if IGNORED_PATTERNS.search(name) or any(x in (path or "").lower() for x in PATH_EXCLUDES):
                    row = catalog.get(name)
                    if row is not None and not row["is_ignored"]:
                        c = db.conn()
                        c.execute("UPDATE games SET is_ignored = 1 WHERE exe_name = ?", (name,))
                        c.commit()
                    continue
                row = catalog.get(name)
                if row is not None:
                    if not row["is_ignored"]:
                        wanted[name] = None
                    continue
                guess = classify_exe(name, path)
                if guess:
                    wanted[name] = guess
        for name in [k for k in self.games if k not in wanted]:
            end = trimmed_end if self._afk else now
            self._close(self.games.pop(name), end)
        for name, guess in wanted.items():
            if name not in self.games:
                if guess:
                    c = db.conn()
                    cur = c.execute("INSERT OR IGNORE INTO games(exe_name, display_name, platform, "
                                    "first_seen_at, sort_order) VALUES (?,?,?,?, (SELECT MIN(sort_order) - 1 FROM games))",
                                    (name, guess[0], guess[1], db.iso(now)))
                    c.commit()
                    if cur.rowcount:      # brand-new game: fetch its cover art in the background queue
                        try:
                            import integrations
                            integrations.queue_cover(name)
                        except Exception as e:
                            print(f"cover queue error: {e!r}", file=sys.stderr, flush=True)
                self.games[name] = self._open("game_sessions", name, now)

        # -- candidates: likely games that live outside any known library --
        # They don't start being tracked automatically; they wait in pending_games
        # until the user confirms them from the Games tab.
        if db.get_bool("track_games") and not paused_until and not self._afk:
            mono = time.monotonic()
            if mono - self._last_suspect >= SUSPECT_INTERVAL:
                self._last_suspect = mono
                self._suspect_pass(now)

        # -- discord client uptime --
        want_client = (db.get_bool("track_discord_client") and not paused_until and not self._afk
                       and any(n in procs for n in DISCORD_EXES))
        if self.client and not want_client:
            self._close(self.client, trimmed_end if self._afk else now)
            self.client = None
        elif want_client and not self.client:
            self.client = self._open("discord_sessions", "client_open", now)

        # -- discord voice call (ignores AFK on purpose) --
        in_call = False
        if db.get_bool("track_discord_calls") and not paused_until and any(n in procs for n in DISCORD_EXES):
            in_call = self._detect_call()
        if self.call and not in_call:
            self._close(self.call, now)
            self.call = None
        elif in_call and not self.call:
            self.call = self._open("discord_sessions", "voice_call", now)

        # -- checkpoint + status --
        mono = time.monotonic()
        if mono - self._last_checkpoint >= CHECKPOINT_INTERVAL:
            self._checkpoint(now)
            self._last_checkpoint = mono
        self._emit_status(now, paused_until, force=False)

    def _detect_call(self) -> bool:
        active, err = discord_capture_active()
        self._audio_error = err
        return active

    # ---- session persistence ------------------------------------------
    def _open(self, table: str, key: str, now: datetime) -> Active:
        sid = db.new_id()
        c = db.conn()
        device = db.get_setting("device_name", "PC") or "PC"
        if table == "game_sessions":
            c.execute("INSERT INTO game_sessions(session_id, exe_name, device_name, started_at, "
                      "ended_at, duration_seconds, is_manual) VALUES (?,?,?,?,?,0,0)",
                      (sid, key, device, db.iso(now), db.iso(now)))
        else:
            c.execute("INSERT INTO discord_sessions(session_id, session_type, device_name, "
                      "started_at, ended_at, duration_seconds, is_manual) VALUES (?,?,?,?,?,0,0)",
                      (sid, key, device, db.iso(now), db.iso(now)))
        c.commit()
        self._last_sig = None  # force a status line
        return Active(sid, key, now, table)

    def _write(self, s: Active, end: datetime) -> None:
        end = max(end, s.started)
        c = db.conn()
        c.execute(f"UPDATE {s.table} SET ended_at = ?, duration_seconds = ? WHERE session_id = ?",
                  (db.iso(end), int((end - s.started).total_seconds()), s.session_id))
        c.commit()

    def _close(self, s: Active, end: datetime) -> None:
        self._write(s, end)
        self._last_sig = None

    def _all_active(self) -> list[Active]:
        out = list(self.games.values())
        out += [s for s in (self.client, self.call) if s]
        return out

    def _checkpoint(self, now: datetime) -> None:
        for s in self._all_active():
            self._write(s, now)

    def _close_all(self, end: datetime) -> None:
        for s in self._all_active():
            self._write(s, end)
        self.games.clear()
        self.client = None
        self.call = None
        self._last_sig = None

    # ---- status for the tray ------------------------------------------
    def _display_name(self, exe: str) -> str:
        r = db.one("SELECT display_name FROM games WHERE exe_name = ?", (exe,))
        return r["display_name"] if r else exe

    @staticmethod
    def _fmt(mins: int) -> str:
        return f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins}m"

    def _services(self, now: datetime, playing: dict | None) -> list[dict]:
        """Everything Rewind is actively tracking right now (shown in the sidebar)."""
        out: list[dict] = []
        for a in sorted(self.games.values(), key=lambda x: x.started):
            mins = int((now - a.started).total_seconds() // 60)
            name = self._display_name(a.key)
            out.append({"id": f"game:{a.key}", "kind": "game", "label": name, "detail": "Playing",
                        "mins": mins, "summary": f"{name} ({self._fmt(mins)})"})
        if self.call:
            mins = int((now - self.call.started).total_seconds() // 60)
            out.append({"id": "call", "kind": "call", "label": "Discord voice call", "detail": "In a call",
                        "mins": mins, "summary": f"Discord call ({self._fmt(mins)})"})
        if playing:
            artist = playing.get("artist") or "Spotify"
            out.append({"id": "music", "kind": "music", "label": playing["title"], "detail": artist,
                        "mins": None, "summary": f"\u266a {playing['title']} - {artist}"})
        if self.client:
            mins = int((now - self.client.started).total_seconds() // 60)
            out.append({"id": "client", "kind": "client", "label": "Discord", "detail": "App open",
                        "mins": mins, "summary": f"Discord open ({self._fmt(mins)})"})
        return out

    def set_now_playing(self, info: dict | None) -> None:
        """Called from the now-playing watcher thread when the song changes."""
        with self.lock:
            self.now_playing = info
            now = db.utcnow()
            self._emit_status(now, self._paused_until(now), force=True)

    def status(self, now: datetime | None = None, paused_until: datetime | None = None) -> dict:
        now = now or db.utcnow()
        game, game_mins = None, 0
        if self.games:
            first = min(self.games.values(), key=lambda a: a.started)
            game = self._display_name(first.key)
            game_mins = int((now - first.started).total_seconds() // 60)
        call_mins = int((now - self.call.started).total_seconds() // 60) if self.call else 0
        playing = None
        if not paused_until and db.get_bool("track_now_playing"):
            playing = self.now_playing
        services = [] if paused_until else self._services(now, playing)
        return {
            "type": "status",
            "services": services,
            "now_playing": playing,
            "game": game, "game_mins": game_mins,
            "in_call": self.call is not None, "call_mins": call_mins,
            "client_open": self.client is not None,
            "afk": self._afk,
            "paused_until": db.iso(paused_until) if paused_until else None,
            "paused_mins": max(1, int((paused_until - now).total_seconds() // 60) + 1) if paused_until else 0,
            "warning": self._audio_error,
        }

    def _emit_status(self, now: datetime, paused_until: datetime | None, force: bool) -> None:
        st = self.status(now, paused_until)
        sig = (tuple(x["id"] for x in st["services"]), (st["now_playing"] or {}).get("title"),
               st["afk"], st["paused_until"], st["warning"])
        mono = time.monotonic()
        if force or sig != self._last_sig or mono - self._last_status >= STATUS_INTERVAL:
            self._last_sig = sig
            self._last_status = mono
            self.emit(st)

    def current_status(self) -> dict:
        with self.lock:
            now = db.utcnow()
            return self.status(now, self._paused_until(now))
