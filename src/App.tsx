import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { enable } from "@tauri-apps/plugin-autostart";
import { isTauri, onStatus, onWorkerFailed, rpc } from "./lib/rpc";
import { AppContext, type AppCtx, type TabId } from "./lib/context";
import type { Settings, Status } from "./lib/types";
import Sidebar from "./components/Sidebar";
import MediaSearchModal from "./components/MediaSearchModal";
import HomeTab from "./pages/HomeTab";
import WatchlistTab from "./pages/WatchlistTab";
import GamesTab from "./pages/GamesTab";
import DiscordSpotifyTab from "./pages/DiscordSpotifyTab";
import SessionsLogTab from "./pages/SessionsLogTab";
import SettingsTab from "./pages/SettingsTab";

type Theme = "light" | "dark" | "system";
interface Toast { id: number; message: string; kind: "info" | "error" | "success" }

/* Collapsible sidebar geometry / hysteresis.
   - EDGE_X: cursor has to be this close to the left edge to start the dwell.
   - PEEK_DWELL_MS: ...and stay there this long before the sidebar peeks back,
     so sweeping the cursor across the edge doesn't trigger it.
   - PEEK_CANCEL_X: moving back this far cancels a dwell in progress.
   - PEEK_CLOSE_X: once peeked, the sidebar only auto-hides after the cursor
     moves well past its right edge (with a short debounce), so you can use it.
    While tucked, a hover-peeked sidebar floats as a fixed overlay drawer over
    the content (the grid behind never reflows); only a pinned sidebar pushes. */
const EDGE_X = 8;
const PEEK_DWELL_MS = 350;
const PEEK_CANCEL_X = 32;
const PEEK_CLOSE_X = 248;
const PEEK_CLOSE_MS = 150;
const SIDEBAR_KEY = "rewind-sidebar-collapsed";

function applyTheme(theme: Theme) {
  const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  try { localStorage.setItem("rewind-theme", theme); } catch { /* ignore */ }
  if (isTauri()) getCurrentWindow().setTheme(theme === "system" ? null : theme).catch(() => {});
}

export default function App() {
  const [tab, setTab] = useState<TabId>("home"); // always launches on Home
  const [settings, setSettings] = useState<Settings>({});
  const [ready, setReady] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [addMedia, setAddMedia] = useState(false);
  const [workerDown, setWorkerDown] = useState(false);
  const [collapsed, setCollapsed] = useState(() => { // remembered across restarts / reboots
    try { return localStorage.getItem(SIDEBAR_KEY) === "1"; } catch { return false; }
  });
  const [peeking, setPeeking] = useState(false); // sidebar peeked back on hover
  const timers = useRef<{ open?: number; close?: number }>({});

  const toast = useCallback((message: string, kind: Toast["kind"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 7000 : 3500);
  }, []);

  const loadSettings = useCallback(() => {
    rpc<Settings>("get_settings").then((s) => { setSettings(s); setReady(true); }).catch((e) => { toast(e.message, "error"); setReady(true); });
  }, [toast]);

  useEffect(() => { loadSettings(); }, [loadSettings]);
  useEffect(() => {
    window.addEventListener("rewind:settings-reload", loadSettings);
    return () => window.removeEventListener("rewind:settings-reload", loadSettings);
  }, [loadSettings]);
  useEffect(() => { rpc<Status>("get_status").then(setStatus).catch(() => {}); return onStatus(setStatus); }, []);
  useEffect(() => onWorkerFailed(() => setWorkerDown(true)), []);

  // F11 toggles fullscreen. Not remembered: the window always reopens normally.
  useEffect(() => {
    if (!isTauri()) return;
    const onKey = async (e: KeyboardEvent) => {
      if (e.key !== "F11") return;
      e.preventDefault();
      try {
        const w = getCurrentWindow();
        await w.setFullscreen(!(await w.isFullscreen()));
      } catch { /* ignore */ }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Collapsible sidebar: while it's tucked away, peeking it back requires the
  // cursor to dwell on the far-left edge (EDGE_X for PEEK_DWELL_MS), and a peeked
  // sidebar auto-hides only once the cursor moves well past its right edge.
  useEffect(() => {
    const cancelOpen = () => { window.clearTimeout(timers.current.open); timers.current.open = undefined; };
    const cancelClose = () => { window.clearTimeout(timers.current.close); timers.current.close = undefined; };
    cancelOpen(); cancelClose();
    if (!collapsed) { setPeeking(false); return; }
    const onMove = (e: MouseEvent) => {
      const x = e.clientX;
      if (peeking) {
        if (x > PEEK_CLOSE_X) {
          if (timers.current.close == null) timers.current.close = window.setTimeout(() => { cancelClose(); setPeeking(false); }, PEEK_CLOSE_MS);
        } else cancelClose();
        return;
      }
      if (x <= EDGE_X) {
        if (timers.current.open == null) timers.current.open = window.setTimeout(() => { cancelOpen(); setPeeking(true); }, PEEK_DWELL_MS);
      } else if (x > PEEK_CANCEL_X) cancelOpen();
    };
    const onLeave = () => { cancelOpen(); cancelClose(); setPeeking(false); };
    window.addEventListener("mousemove", onMove);
    document.addEventListener("mouseleave", onLeave);
    return () => { cancelOpen(); cancelClose(); window.removeEventListener("mousemove", onMove); document.removeEventListener("mouseleave", onLeave); };
  }, [collapsed, peeking, timers]);

  // Keep the collapsed state in localStorage so the app reopens the way the user left it.
  useEffect(() => {
    try { localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  // Release builds: no browser-style right-click menu (Back / Refresh / Save as / Print / More tools),
  // and no shortcuts that open the same things. Text boxes keep their Cut / Copy / Paste menu.
  useEffect(() => {
    if (import.meta.env.DEV) return; // keep everything available while developing
    const editable = (t: EventTarget | null) => t instanceof Element && t.closest("input, textarea, [contenteditable='true']") !== null;
    const onContext = (e: MouseEvent) => { if (!editable(e.target)) e.preventDefault(); };
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      const ctrl = e.ctrlKey || e.metaKey;
      if (k === "f12" || k === "f5" || (ctrl && ["r", "p", "s", "u"].includes(k)) || (ctrl && e.shiftKey && ["i", "j", "c"].includes(k))) e.preventDefault();
    };
    document.addEventListener("contextmenu", onContext);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("contextmenu", onContext); document.removeEventListener("keydown", onKey); };
  }, []);

  // Light / Dark / System, kept in sync with the OS and the native title bar.
  const theme = (settings.theme as Theme) || "system";
  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const h = () => applyTheme("system");
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, [theme]);

  const saveSettings = useCallback(async (patch: Record<string, string | number | boolean>) => {
    try { setSettings(await rpc<Settings>("set_settings", patch)); }
    catch (e) { toast((e as Error).message, "error"); }
  }, [toast]);

  // "Launch at startup" is on by default: register it with Windows once (not on every launch, so a
  // later choice in Windows' own Startup settings is respected).
  useEffect(() => {
    if (!ready || !isTauri()) return;
    if (settings.autostart_enabled === "1" && settings.autostart_registered !== "1") {
      enable().then(() => saveSettings({ autostart_registered: "1" })).catch(() => { /* try again next launch */ });
    }
  }, [ready, settings.autostart_enabled, settings.autostart_registered, saveSettings]);

  const ctx: AppCtx = useMemo(() => ({
    settings, saveSettings, status, go: setTab, toast, openAddMedia: () => setAddMedia(true),
  }), [settings, saveSettings, status, toast]);

  if (!ready) return <div className="flex h-full items-center justify-center text-mute">Starting Rewind…</div>;

  return (
    <AppContext.Provider value={ctx}>
      <div className="flex h-full">
        <Sidebar tab={tab} onTab={setTab} status={status}
          pinned={!collapsed} floating={collapsed && peeking}
          onLogo={() => setCollapsed((c) => !c)} />
        {/* The transition stays on in both states, so pinning and unpinning both animate.
            Hover-peeking doesn't change the padding, so it never moves the content. */}
        <main className={`min-w-0 flex-1 overflow-y-auto py-7 pr-8 transition-[padding-left] duration-300 ${collapsed ? "pl-8" : "pl-[260px]"}`}>
          {workerDown && (
            <div role="alert" className="mb-5 rounded-xl border border-bad/40 bg-bad/10 px-4 py-3 text-bad">
              The background tracker stopped and couldn't restart. Close Rewind from the tray and open it again. If this keeps happening, reinstall the app.
            </div>
          )}
          {tab === "home" && <HomeTab />}
          {tab === "watchlist" && <WatchlistTab />}
          {tab === "games" && <GamesTab />}
          {tab === "social" && <DiscordSpotifyTab />}
          {tab === "sessions" && <SessionsLogTab />}
          {tab === "settings" && <SettingsTab />}
        </main>
      </div>
      {addMedia && <MediaSearchModal onClose={() => setAddMedia(false)} onAdded={() => window.dispatchEvent(new Event("rewind:watchlist-changed"))} />}
      <div className="pointer-events-none fixed bottom-5 right-5 z-50 flex flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`pointer-events-auto max-w-sm rounded-lg border px-4 py-2.5 shadow-lg ${
            t.kind === "error" ? "border-bad/40 bg-surface text-bad" : t.kind === "success" ? "border-good/40 bg-surface text-good" : "border-line bg-surface"}`}>
            {t.message}
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
}