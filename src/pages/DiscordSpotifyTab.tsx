import { useCallback, useEffect, useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { fmtDuration, fmtHours, timeAgo } from "../lib/format";
import type { SpotifyStatus } from "../lib/types";
import { PageHeader, SectionTitle, useInterval } from "../components/ui";

interface DiscordStats {
  call_total: number; client_total: number; call_count: number; avg_daily_call: number; longest_call: number;
  daily: { date: string; call_seconds: number; client_seconds: number }[];
}
interface SpotifyStats {
  total_ms: number; plays: number; enabled: boolean; status: SpotifyStatus;
  top_tracks: { track_name: string; artist_name: string; plays: number; ms: number }[];
  top_artists: { artist: string; plays: number; ms: number }[];
  recent: { played_at: string; track_name: string; artist_name: string; duration_ms: number }[];
}

function Tile({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="panel px-4 py-3 transition duration-200 motion-safe:hover:scale-[1.03] hover:shadow-lg">
      <div className="text-[13px] text-mute">{label}</div>
      <div className="mt-1 font-display text-[26px] font-bold leading-none" style={{ color: `rgb(var(${color}))` }}>{value}</div>
    </div>
  );
}

function DailyBars({ daily }: { daily: DiscordStats["daily"] }) {
  const [tip, setTip] = useState<{ x: number; y: number; above: boolean; day: DiscordStats["daily"][number] } | null>(null);
  const max = Math.max(3600, ...daily.map((d) => Math.max(d.call_seconds, d.client_seconds)));
  const W = 900, H = 160, bw = W / daily.length;
  const showTip = (e: React.MouseEvent<SVGRectElement>, day: DiscordStats["daily"][number]) => {
    const above = e.clientY < window.innerHeight / 2;
    setTip({ x: e.clientX, y: above ? e.clientY - 10 : e.clientY + 10, above, day });
  };
  const tipRows = tip ? [
    { label: "Discord open", secs: tip.day.client_seconds },
    { label: "Voice calls", secs: tip.day.call_seconds },
  ].filter((r) => r.secs >= 1).sort((a, b) => b.secs - a.secs) : [];
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H + 22}`} className="w-full min-w-[640px]" role="img" aria-label="Daily Discord time, last 30 days">
        {daily.map((d, i) => {
          const hc = (d.client_seconds / max) * H, hv = (d.call_seconds / max) * H;
          const x = i * bw;
          return (
            <g key={d.date}>
              <rect x={x + 3} y={H - hc} width={bw / 2 - 4} height={hc} rx={2} fill="rgb(var(--call) / 0.3)" />
              <rect x={x + bw / 2 - 1} y={H - hv} width={bw / 2 - 4} height={hv} rx={2} fill="rgb(var(--call))" />
              {i % 5 === 0 && <text x={x + bw / 2} y={H + 16} textAnchor="middle" fontSize="11" fill="rgb(var(--mute))">{d.date.slice(5)}</text>}
              {/* Full-column hit area so hover works even on low/zero-value days */}
              <rect x={x} y={0} width={bw} height={H} fill="transparent"
                onMouseEnter={(e) => showTip(e, d)} onMouseLeave={() => setTip(null)} />
            </g>
          );
        })}
      </svg>
      {tip && (
        <div className="pointer-events-none fixed z-50 min-w-[150px] rounded-xl border border-line bg-surface px-3.5 py-2.5 shadow-2xl"
          style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.above ? "-100%" : "0"})` }}>
          <div className="font-display text-[13px] font-bold text-ink">
            {new Date(`${tip.day.date}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
          </div>
          {tipRows.length ? (
            <div className="mt-1.5 flex flex-col gap-1">
              {tipRows.map((r) => (
                <div key={r.label} className="flex items-center gap-1.5 text-xs">
                  <span className="h-1 w-1 shrink-0 rounded-full bg-mute" />
                  <span className="text-mute">{fmtDuration(r.secs)}</span>
                  <span className="font-semibold text-ink">{r.label}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="mt-1 text-xs text-mute">No activity</div>
          )}
        </div>
      )}
      <div className="mt-1 flex gap-4 text-xs text-mute">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-call/30" />Discord open</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-call" />Voice calls</span>
      </div>
    </div>
  );
}

export default function DiscordSpotifyTab() {
  const { toast, go } = useApp();
  const [dis, setDis] = useState<DiscordStats | null>(null);
  const [sp, setSp] = useState<SpotifyStats | null>(null);
  const [importMsg, setImportMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    rpc<DiscordStats>("discord_stats").then(setDis).catch((e) => toast(e.message, "error"));
    rpc<SpotifyStats>("spotify_stats").then(setSp).catch((e) => toast(e.message, "error"));
  }, [toast]);
  useEffect(load, [load]);
  useInterval(load, 60_000);

  const importHistory = async () => {
    const picked = isTauri()
      ? await open({ multiple: true, filters: [{ name: "Spotify streaming history", extensions: ["json"] }], title: "Choose Streaming_History_Audio_*.json files" })
      : null;
    const paths = Array.isArray(picked) ? picked : picked ? [picked] : [];
    if (!paths.length) return;
    setBusy(true);
    try {
      const r = await rpc<{ read: number; inserted: number; skipped: number }>("spotify_import_history", { paths });
      setImportMsg(`Imported ${r.inserted.toLocaleString()} plays. ${r.skipped.toLocaleString()} skipped (podcasts, duplicates or empty plays).`);
      load();
    } catch (e) { toast((e as Error).message, "error"); }
    setBusy(false);
  };
  const syncNow = async () => {
    try { const r = await rpc<{ added: number }>("spotify_sync"); toast(`Synced. ${r.added} new plays.`, "success"); load(); }
    catch (e) { toast((e as Error).message, "error"); }
  };

  return (
    <div className="pb-8">
      <PageHeader title="Discord & Spotify" />

      <section className="mb-8">
        <SectionTitle>Discord</SectionTitle>
        {dis && (
          <>
            <div className="mb-4 grid grid-cols-4 gap-3">
              <Tile label="Voice call time" color="--call" value={`${fmtHours(dis.call_total)} h`} />
              <Tile label="Client open time" color="--call" value={`${fmtHours(dis.client_total)} h`} />
              <Tile label="Average call day" color="--call" value={fmtDuration(dis.avg_daily_call)} />
              <Tile label="Longest call" color="--call" value={fmtDuration(dis.longest_call)} />
            </div>
            <div className="panel p-4"><DailyBars daily={dis.daily} /></div>
          </>
        )}
      </section>

      <section>
        <SectionTitle aside={
          <div className="flex gap-2">
            {sp?.status.connected && <button className="btn-soft" onClick={syncNow}>Sync now</button>}
            <button className="btn-soft" disabled={busy} onClick={importHistory}>Import Extended Streaming History (.json)</button>
          </div>}>Spotify</SectionTitle>
        {importMsg && <p className="mb-3 rounded-lg bg-good/10 px-3 py-2 text-[13px] text-good">{importMsg}</p>}
        {sp && !sp.enabled && (
          <p className="mb-3 rounded-lg bg-raised px-3 py-2.5 text-mute">
            Live syncing is off. <button className="text-brand underline" onClick={() => go("settings")}>Turn on Spotify History Sync</button> to track new plays,
            or import your Extended Streaming History to bring in the past.
          </p>
        )}
        {sp && sp.enabled && !sp.status.connected && (
          <p className="mb-3 rounded-lg bg-raised px-3 py-2.5 text-mute">
            Spotify isn't connected yet. <button className="text-brand underline" onClick={() => go("settings")}>Connect it in Settings</button>.
          </p>
        )}
        {sp?.status.last_error && <p className="mb-3 rounded-lg bg-music/10 px-3 py-2 text-[13px] text-music">{sp.status.last_error}</p>}
        {sp && (
          <>
            <div className="mb-4 grid grid-cols-3 gap-3">
              <Tile label="Total listening" color="--music" value={`${fmtHours(sp.total_ms / 1000)} h`} />
              <Tile label="Plays logged" color="--music" value={sp.plays.toLocaleString()} />
              <Tile label="Last sync" color="--music" value={sp.status.last_sync ? timeAgo(sp.status.last_sync) : "Never"} />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="panel p-4">
                <h3 className="mb-2 font-semibold">Top tracks</h3>
                {sp.top_tracks.length === 0 ? <p className="text-mute">No plays yet.</p> : (
                  <ol className="flex flex-col gap-1.5">{sp.top_tracks.map((t, i) => (
                    <li key={i} className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 truncate"><span className="font-medium">{t.track_name}</span> <span className="text-mute">{t.artist_name}</span></span>
                      <span className="shrink-0 text-[13px] text-mute">{t.plays} plays</span>
                    </li>))}</ol>)}
              </div>
              <div className="panel p-4">
                <h3 className="mb-2 font-semibold">Top artists</h3>
                {sp.top_artists.length === 0 ? <p className="text-mute">No plays yet.</p> : (
                  <ol className="flex flex-col gap-1.5">{sp.top_artists.map((t, i) => (
                    <li key={i} className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 truncate font-medium">{t.artist}</span>
                      <span className="shrink-0 text-[13px] text-mute">{fmtHours(t.ms / 1000)} h</span>
                    </li>))}</ol>)}
              </div>
            </div>
            <div className="panel mt-4 p-4">
              <h3 className="mb-2 font-semibold">Recent plays</h3>
              {sp.recent.length === 0 ? <p className="text-mute">Nothing yet.</p> : (
                <ul className="divide-y divide-line">{sp.recent.map((r) => (
                  <li key={r.played_at} className="flex items-baseline justify-between gap-3 py-1.5">
                    <span className="min-w-0 truncate"><span className="font-medium">{r.track_name}</span> <span className="text-mute">{r.artist_name}</span></span>
                    <span className="shrink-0 text-[13px] text-mute">{timeAgo(r.played_at)}</span>
                  </li>))}</ul>)}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
