import { useCallback, useEffect, useState, type ReactNode } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { disable, enable, isEnabled } from "@tauri-apps/plugin-autostart";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { todayStamp } from "../lib/format";
import type { GameRow, SpotifyStatus } from "../lib/types";
import DeleteDataModal from "../components/DeleteDataModal";
import HiddenGamesModal from "../components/HiddenGamesModal";
import ImportModal from "../components/ImportModal";
import { Icon, PageHeader, Segmented, Toggle, useInterval } from "../components/ui";

const EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="panel mb-5">
      <div className="border-b border-line px-5 py-3.5">
        <h2 className="text-lg font-semibold">{title}</h2>
        {hint && <p className="text-[13px] text-mute">{hint}</p>}
      </div>
      <div className="divide-y divide-line">{children}</div>
    </section>
  );
}

function Row({ title, desc, children, indent, dim }: { title: string; desc?: string; children: ReactNode; indent?: boolean; dim?: boolean }) {
  return (
    <div className={`flex items-center justify-between gap-6 px-5 py-3.5 ${indent ? "pl-12" : ""} ${dim ? "opacity-50" : ""}`}>
      <div className="min-w-0"><div className="font-medium">{title}</div>{desc && <div className="text-[13px] text-mute">{desc}</div>}</div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

/** Height + opacity reveal. Hidden content also leaves the tab order. */
function Reveal({ open, children }: { open: boolean; children: ReactNode }) {
  return (
    <div className="grid motion-reduce:!transition-none"
      style={{ gridTemplateRows: open ? "1fr" : "0fr", transition: `grid-template-rows 320ms ${EASE}` }}>
      <div className="min-h-0 overflow-hidden motion-reduce:!transition-none"
        style={{
          opacity: open ? 1 : 0,
          visibility: open ? "visible" : "hidden",
          transition: open
            ? "opacity 200ms linear 120ms, visibility 0s"
            : "opacity 200ms linear, visibility 0s linear 320ms",
        }}>
        <div className="flex flex-col gap-3 py-4 pl-12 pr-5">{children}</div>
      </div>
    </div>
  );
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const { toast } = useApp();
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(t);
  }, [copied]);

  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setCopied(true); }
    catch { toast("Couldn't copy to the clipboard", "error"); }
  };

  const layer = "col-start-1 row-start-1 transition-all duration-300 motion-reduce:transition-none";
  return (
    <button type="button" className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-mute hover:bg-raised disabled:opacity-40" onClick={copy} disabled={!value}
      aria-label={copied ? `${label} copied` : `Copy ${label}`} title={copied ? "Copied" : "Copy"}>
      <span className="grid">
        <svg className={`${layer} ${copied ? "scale-50 opacity-0" : "scale-100 opacity-100"}`} width="16" height="16" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="9" width="12" height="12" rx="2" />
          <path d="M5 15a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2" />
        </svg>
        <svg className={`${layer} ${copied ? "scale-100 opacity-100" : "scale-50 opacity-0"}`} width="16" height="16" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M20 6 9 17l-5-5" />
        </svg>
      </span>
    </button>
  );
}

const CODE = "rounded bg-raised px-1.5 py-0.5 font-mono";

function CodeLink({ href, children }: { href: string; children: ReactNode }) {
  return <a href={href} target="_blank" rel="noopener" className="hover:underline"><code className={CODE}>{children}</code></a>;
}

// Copy-icon cursor: a dark outline under a white stroke, so it shows on both themes.
const COPY_SHAPE = "<rect x='9' y='9' width='12' height='12' rx='2'/><path d='M5 15a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2'/>";
const COPY_CURSOR = `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke-linecap='round' stroke-linejoin='round'><g stroke='black' stroke-width='4'>${COPY_SHAPE}</g><g stroke='white' stroke-width='2'>${COPY_SHAPE}</g></svg>`,
)}") 11 11, copy`;

function CopyText({ value }: { value: string }) {
  const { toast } = useApp();
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); toast("Copied", "success"); }
    catch { toast("Couldn't copy to the clipboard", "error"); }
  };
  return (
    <button type="button" onClick={copy} aria-label={`Copy ${value}`} style={{ cursor: COPY_CURSOR }}>
      <code className={CODE}>{value}</code>
    </button>
  );
}

function SecretField({ label, initial, onSave, extra, placeholder }: {
  label: string; initial: string; onSave: (v: string) => Promise<void>; placeholder?: string; extra?: (value: string) => ReactNode;
}) {
  const [v, setV] = useState(initial);
  const [show, setShow] = useState(false);
  useEffect(() => setV(initial), [initial]);
  return (
    <div>
      <label className="label">{label}</label>
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <input type={show ? "text" : "password"} className="field w-full !pr-11" autoComplete="off" spellCheck={false} placeholder={placeholder}
          value={v} onChange={(e) => setV(e.target.value)} aria-label={label} />
          <CopyButton value={v.trim()} label={label} />
        </div>
        <button className="btn-ghost" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
        <button className="btn-soft" disabled={v.trim() === initial} onClick={() => onSave(v.trim())}>Save</button>
        {extra?.(v.trim())}
      </div>
    </div>
  );
}

export default function SettingsTab() {
  const { settings: s, saveSettings, toast } = useApp();
  const on = (k: string) => s[k] === "1";
  const set = (k: string) => (v: boolean) => saveSettings({ [k]: v ? "1" : "0" });
  // On unless explicitly turned off, so existing users keep their covers.
  const steamGridOn = s.enable_steamgriddb !== "0";

  const [autostart, setAutostart] = useState(on("autostart_enabled"));
  const [device, setDevice] = useState(s.device_name ?? "");
  const [tmdbMsg, setTmdbMsg] = useState<{ ok: boolean; message: string } | null>(null);
  const [spot, setSpot] = useState<SpotifyStatus | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [hiddenOpen, setHiddenOpen] = useState(false);
  const [hiddenItems, setHiddenItems] = useState<GameRow[] | null>(null);
  const [result, setResult] = useState("");

  const loadHidden = useCallback(() => rpc<{ items: GameRow[]; ignored_count: number }>("games_list", { status: "ignored", sort: "name" })
    .then((r) => setHiddenItems(r.items))
    .catch(() => {}), []);

  useEffect(() => { if (isTauri()) isEnabled().then(setAutostart).catch(() => {}); }, []);
  useEffect(() => setDevice(s.device_name ?? ""), [s.device_name]);
  useEffect(() => { void loadHidden(); }, [loadHidden]);

  const refreshSpotify = () => { if (on("track_spotify")) rpc<SpotifyStatus>("spotify_status").then(setSpot).catch(() => {}); };
  useEffect(refreshSpotify, [s.track_spotify]); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(refreshSpotify, spot?.connect_phase === "waiting" ? 1500 : null);

  const toggleAutostart = async (v: boolean) => {
    try {
      if (isTauri()) { if (v) await enable(); else await disable(); }
      setAutostart(v);
      await saveSettings(v ? { autostart_enabled: "1", autostart_registered: "1" } : { autostart_enabled: "0" });
    } catch (e) { toast(`Couldn't change startup setting: ${(e as Error).message}`, "error"); }
  };

  const exportAs = async (kind: "db" | "json") => {
    if (!isTauri()) return toast("Exports work in the desktop app.", "info");
    const path = await save({
      defaultPath: kind === "db" ? `rewind-backup-${todayStamp()}.db` : `rewind-export-${todayStamp()}.json`,
      filters: [kind === "db" ? { name: "Rewind backup", extensions: ["db"] } : { name: "Rewind portable data", extensions: ["json"] }],
    });
    if (!path) return;
    try { await rpc(kind === "db" ? "export_db" : "export_json", { path }); toast("Export saved", "success"); setResult(`Saved ${path}`); }
    catch (e) { toast((e as Error).message, "error"); }
  };

  const afterChange = (message: string) => {
    setResult(message);
    toast("Done", "success");
    window.dispatchEvent(new Event("rewind:settings-reload"));
    window.dispatchEvent(new Event("rewind:watchlist-changed"));
  };

  const connectSpotify = async () => {
    try { await rpc("spotify_connect"); refreshSpotify(); setSpot((p) => (p ? { ...p, connect_phase: "waiting", connect_message: "Waiting for you to approve in the browser…" } : p)); }
    catch (e) { toast((e as Error).message, "error"); }
  };

  return (
    <div className="max-w-3xl pb-10">
      <PageHeader title="Settings" />

      <Section title="Tracking modules" hint="Turn off anything you don't want Rewind to watch.">
        <Row title="Device name" desc="Labels your sessions so data from several PCs can be merged.">
          <div className="flex gap-2">
            <input className="field w-56" aria-label="Device name" value={device} onChange={(e) => setDevice(e.target.value)} onKeyDown={(e) => e.key === "Enter" && device.trim() && saveSettings({ device_name: device.trim() })} />
            <button className="btn-soft" disabled={!device.trim() || device.trim() === s.device_name} onClick={() => saveSettings({ device_name: device.trim() })}>Save</button>
          </div></Row>
        <Row title="Game detection" desc="Spots game .exe files while they run."><Toggle label="Game detection" checked={on("track_games")} onChange={set("track_games")} /></Row>
        <Row title="Discord client uptime" desc="How long Discord stays open."><Toggle label="Discord client uptime" checked={on("track_discord_client")} onChange={set("track_discord_client")} /></Row>
        <Row title="Discord voice calls" desc="Server voice channels and DM or group calls."><Toggle label="Discord voice calls" checked={on("track_discord_calls")} onChange={set("track_discord_calls")} /></Row>
        <Row title="Live now playing" desc="Shows the song Spotify is playing on this PC in the sidebar."><Toggle label="Live now playing" checked={on("track_now_playing")} onChange={set("track_now_playing")} /></Row>
        <Row title="Away detection" desc="Stops games and Discord uptime when you're idle. Keyboard, mouse and Xbox-style controller input all count as activity. Calls and music keep counting.">
          <Toggle label="Away detection" checked={on("afk_enabled")} onChange={set("afk_enabled")} /></Row>
        {on("afk_enabled") && (
          <Row indent title="Idle after">
            <select aria-label="Idle timeout" className="field w-auto" value={s.afk_timeout_minutes} onChange={(e) => saveSettings({ afk_timeout_minutes: e.target.value })}>
              <option value="5">5 minutes</option><option value="10">10 minutes</option><option value="15">15 minutes</option></select></Row>
        )}

        <div>
          <Row title="TMDB movies and series" desc="Posters and details for movies and series. Anime works without it."><Toggle label="TMDB metadata" checked={on("enable_tmdb")} onChange={set("enable_tmdb")} /></Row>
          <Reveal open={on("enable_tmdb")}>
            <SecretField label="TMDB API key or read access token" initial={s.tmdb_api_key ?? ""} placeholder="Paste your free TMDB key"
              onSave={(v) => saveSettings({ tmdb_api_key: v })}
              extra={(v) => <button className="btn-soft whitespace-nowrap" onClick={async () => setTmdbMsg(await rpc("test_tmdb", { key: v }))}>Test connection</button>} />
            {tmdbMsg && <p className={`text-[13px] ${tmdbMsg.ok ? "text-good" : "text-bad"}`}>{tmdbMsg.message}</p>}
            <p className="text-[13px] text-mute">Get a free key at <CodeLink href="https://www.themoviedb.org">themoviedb.org</CodeLink> → Settings → API.</p>
          </Reveal>
        </div>

        <div>
          <Row title="SteamGridDB cover art" desc="Fetches cover art for your games. (A fallback if steam's game cover fails)"><Toggle label="SteamGridDB cover art" checked={steamGridOn} onChange={set("enable_steamgriddb")} /></Row>
          <Reveal open={steamGridOn}>
            <SecretField label="SteamGridDB API key" initial={s.steamgriddb_api_key ?? ""} placeholder="Paste your free SteamGridDB key"
              onSave={(v) => saveSettings({ steamgriddb_api_key: v })} />
            <p className="text-[13px] text-mute">Get a free key at <CodeLink href="https://steamgriddb.com">steamgriddb.com</CodeLink> → Register/Login → Preferences → API → Create API Key.</p>
          </Reveal>
        </div>

        <div>
          <Row title="Spotify history (Needs premium)" desc="Checks your recently played tracks every 30 minutes."><Toggle label="Spotify history" checked={on("track_spotify")} onChange={set("track_spotify")} /></Row>
          <Reveal open={on("track_spotify")}>
            <SecretField label="Spotify Client ID" initial={s.spotify_client_id ?? ""} onSave={(v) => saveSettings({ spotify_client_id: v })} />
            <div className="flex flex-wrap items-center gap-3">
              <button className="btn-primary" disabled={!s.spotify_client_id || spot?.connect_phase === "waiting"} onClick={connectSpotify}>
                {spot?.connected ? "Reconnect Spotify" : "Connect Spotify account"}</button>
              {spot?.connected && <button className="btn-ghost" onClick={async () => { await rpc("spotify_disconnect"); refreshSpotify(); }}>Disconnect</button>}
              <span className={`inline-flex items-center gap-1.5 text-[13px] ${spot?.connected ? "text-good" : "text-mute"}`}>
                <span className={`h-2 w-2 rounded-full ${spot?.connected ? "bg-good" : "bg-mute"}`} />
                {spot?.connected ? "Connected" : "Not connected"}</span>
            </div>
            {spot?.connect_message && spot.connect_phase !== "connected" && <p className={`text-[13px] ${spot.connect_phase === "error" ? "text-bad" : "text-mute"}`}>{spot.connect_message}</p>}
            <p className="text-[13px] text-mute">Get a client ID at <CodeLink href="https://developer.spotify.com/dashboard">https://developer.spotify.com/dashboard</CodeLink> → Create App, set the name and description to anything, then set the redirect URI to <CopyText value={spot?.redirect_uri ?? "http://127.0.0.1:8898/callback"} /></p>
          </Reveal>
        </div>
      </Section>

      <Section title="Startup, tray and appearance">
        <Row title="Theme">
          <Segmented label="Theme" value={(s.theme ?? "system") as "light" | "dark" | "system"} onChange={(v) => saveSettings({ theme: v })}
            options={[{ value: "light", label: "Light" }, { value: "dark", label: "Dark" }, { value: "system", label: "System" }]} /></Row>
        <Row title="Launch at Windows startup" desc="Rewind starts with Windows and keeps tracking from the tray."><Toggle label="Launch at Windows startup" checked={autostart} onChange={toggleAutostart} /></Row>
        <Row indent dim={!autostart} title="Start minimized to system tray" desc={autostart ? "Clicking X minimizes Rewind instead of closing it completely. (Keeps tracking active)" : "Turn on Launch at Windows startup first."}>
          <Toggle label="Start minimized to system tray" disabled={!autostart} checked={on("start_minimized_tray")} onChange={set("start_minimized_tray")} /></Row>
      </Section>

      <Section title="Hidden games" hint="Everything Rewind has been told to ignore, kept out of the way.">
        <Row title="Hidden games list" desc="Real games you chose not to track, and things you told Rewind aren't games.">
          <button className="btn-soft" onClick={() => setHiddenOpen(true)}>
            <Icon name="eyeOff" size={16} />Open{hiddenItems ? ` (${hiddenItems.length})` : ""}
          </button>
        </Row>
      </Section>

      <Section title="Data, backups and portability">
        <Row title="Automatic daily backups" desc="One compressed snapshot per day, kept for 7 days.">
          <div className="flex items-center gap-3">
            <button className="btn-soft" onClick={() => rpc("open_backups").catch((e) => toast(e.message, "error"))}><Icon name="folder" size={16} />Open backups folder</button>
            <Toggle label="Automatic daily backups" checked={on("auto_daily_backup")} onChange={set("auto_daily_backup")} />
          </div></Row>
        <Row title="Export" desc="The full backup restores everything, including settings. The portable file holds activity and watchlist only, ready to merge on another PC.">
          <div className="flex gap-2">
            <button className="btn-soft" onClick={() => exportAs("db")}><Icon name="download" size={16} />Full backup (.db)</button>
            <button className="btn-soft" onClick={() => exportAs("json")}><Icon name="download" size={16} />Portable file (.json)</button>
          </div></Row>
        <Row title="Import" desc="Pick a .db or .json file, then merge it into your data or replace your data with it."><button className="btn-soft" onClick={() => setImportOpen(true)}><Icon name="upload" size={16} />Import data…</button></Row>
        <Row title="Delete all data" desc="Permanently removes your watchlist, games, sessions and Spotify history from this PC."><button className="btn-danger" onClick={() => setDeleteOpen(true)}><Icon name="trash" size={16} />Delete data…</button></Row>
        <Row title="Games covers cache" desc="Clears the cached cover art; SteamGridDB re-fetches on next lookup">
          <button className="btn-soft" onClick={() => rpc("reset_covers_cache").then(() => afterChange(""))}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M3 12a9 9 0 0 1 15.5-6.2L21 8" /><path d="M21 3v5h-5" />
              <path d="M21 12a9 9 0 0 1-15.5 6.2L3 16" /><path d="M3 21v-5h5" />
            </svg>
            Reset covers
          </button>
        </Row>
        {result && <p className="px-5 py-3 text-[13px] text-good" role="status">{result}</p>}
      </Section>

      {importOpen && <ImportModal onClose={() => setImportOpen(false)} onImported={afterChange} />}
      {deleteOpen && <DeleteDataModal onClose={() => setDeleteOpen(false)} onDeleted={afterChange} />}
      {hiddenOpen && hiddenItems && (
        <HiddenGamesModal items={hiddenItems} onClose={() => setHiddenOpen(false)} onChanged={() => void loadHidden()} />
      )}
    </div>
  );
}