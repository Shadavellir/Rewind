# Memory Log

## Active Changes (0.1.21 → reverted back to 0.1.20 state)

### Reverted (this session)
- Version numbers in all 5 version files bumped back **0.1.21 → 0.1.20**: `package.json`, `package-lock.json`, `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml`, `sidecar/main.py`
- 0.1.21 installers deleted from `src-tauri\target\release\bundle\{nsis,msi}` (`Rewind_0.1.21_x64-setup.exe`, `Rewind_0.1.21_x64_en-US.msi`)
- `scripts\build-all.ps1` NOT re-run (user requested no new setup build until source is verified back to original state)

### NOT reverted (no git/backups available)
- Source edits made this session to `src/components/Pager.tsx`, `src/pages/GamesTab.tsx`, `src/pages/SessionsLogTab.tsx`, `src/pages/WatchlistTab.tsx` cannot be restored to their exact pre-session text (no git repo, no `.bak` files). These files remain in their edited state.
- `memory_log.md` previous 0.1.21 history entries retained for reference.

### Blocked
- Cannot perfectly restore source files without git history or backups.

### Next Move
- None — release reverted to 0.1.20; no new build started.