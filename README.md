# Rewind

A local-first Windows tray app that logs the games you play, your Discord calls, Spotify listening and your
movie / series / anime watchlist. Everything lives in `%AppData%\Rewind\tracker.db` on your own PC.

**Stack:** Tauri v2 (Rust) host and tray, React + TypeScript + Tailwind UI, Python 3.12 worker (PyInstaller `--onedir`) as a sidecar, SQLite (WAL + FTS5).

## Requirements.txt (venv)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt     # psutil, requests, pycaw, comtypes, pyinstaller
```

## Get the .exe installer

You need once: **Python 3.12**, **Node.js 20+**, **Rust** (https://rustup.rs, MSVC toolchain, stable ≥ 1.92) and the
Visual Studio C++ Build Tools. WebView2 is already on Windows 10/11.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-all.ps1
```

This builds the worker, bundles it, and writes the installers to
`src-tauri\target\release\bundle\nsis\Rewind_0.1.8_x64-setup.exe` and `...\msi\Rewind_0.1.8_x64_en-US.msi`.
End users need no Python, Node or Rust.

**No toolchain? Let GitHub build it:** push this folder to a repo, open *Actions → Build Windows installers → Run workflow*
(or push a `v0.1.0` tag to also create a Release). Download the installer from the run's artifacts.

## Develop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-sidecar.ps1   # once, creates the sidecar Tauri needs
npm install
npm run tauri dev
```

* `npm run dev` alone opens the UI in a normal browser with demo data (no worker needed).
* Run the worker by itself: `python sidecar\main.py daemon` (JSON lines on stdin/stdout).
* Tests (any OS): `python sidecar\tests\smoke_test.py`

## First-time setup in the app

* **Anime** search works immediately (AniList, no key).
* **Movies/series:** Settings → TMDB → paste a free key from themoviedb.org.
* **Spotify:** create an app at developer.spotify.com, add the redirect URI shown in Settings
  (`http://127.0.0.1:8898/callback`), paste the Client ID, click *Connect*.
  Past history: request "Extended streaming history" from Spotify and import the `Streaming_History_Audio_*.json` files.

## Layout

```
sidecar/      db.py · tracker.py · integrations.py · portability.py · api.py · main.py
src/          React UI (components/, pages/, lib/)
src-tauri/    Rust host: lib.rs (single-instance, tray, watchdog, rpc), tauri.conf.json, capabilities
scripts/      build-sidecar.ps1 · build-all.ps1
```
