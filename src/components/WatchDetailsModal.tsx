import { useCallback, useEffect, useState, type ReactNode } from "react";
import { open as openUrl } from "@tauri-apps/plugin-shell";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { STATUS_LABEL, TYPE_LABEL, airingTitle, episodeCap, episodeDenominator, episodeTotalLabel, nextAirCountdown } from "../lib/format";
import type { AdjustResult, DetailsResponse, WatchDetails, WatchItem, WatchStatus } from "../lib/types";
import { AiringBadge, Icon, Modal, Poster } from "./ui";

type Load = { kind: "loading" } | { kind: "ok"; details: WatchDetails } | { kind: "offline" } | { kind: "needs_tmdb"; message: string } | { kind: "error"; message: string };

/* ---------------- formatting (all display-only) ---------------- */
function fmtDate(s: string | null): string | null {
  if (!s) return null;
  const [y, m, d] = s.slice(0, 10).split("-").map(Number);
  if (!y) return null;
  if (!m) return String(y);
  const opts: Intl.DateTimeFormatOptions = d ? { day: "numeric", month: "long", year: "numeric" } : { month: "long", year: "numeric" };
  return new Date(y, m - 1, d || 1).toLocaleDateString(undefined, opts);
}

function fmtNext(air: string): string {
  if (!air.includes("T")) return fmtDate(air) ?? air;
  const d = new Date(air);
  return `${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} · ${d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
}

function fmtRuntime(min: number, movie: boolean): string {
  if (!movie) return `${min} min per episode`;
  return min >= 60 ? `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m` : `${min} min`;
}

function countryName(code: string): string {
  try { return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code; } catch { return code; }
}

function episodesText(e: NonNullable<WatchDetails["episodes"]>): string | null {
  if (e.total && (e.aired == null || e.aired >= e.total)) return `${e.total} episodes`;
  if (e.aired != null) return `${e.aired} aired${e.total ? ` of ${e.total}` : ""}`;
  return e.total ? `${e.total} episodes` : null;
}

const STATUS_TEXT: Record<string, string> = { airing: "Airing", upcoming: "Upcoming", cancelled: "Cancelled", hiatus: "On hiatus" };

function Chips({ items }: { items: string[] }) {
  return <div className="flex flex-wrap gap-1.5">{items.map((g) => <span key={g} className="rounded-full bg-raised px-2.5 py-1 text-[13px] font-medium">{g}</span>)}</div>;
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-3.5 sm:grid-cols-3">
      {rows.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs font-medium text-mute">{k}</dt>
          <dd className="mt-0.5 font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ---------------- the live-details section ---------------- */
function DetailsBody({ load, item, onRetry, goSettings }: { load: Load; item: WatchItem; onRetry: () => void; goSettings: () => void }) {
  const provider = item.id.startsWith("anilist:") ? "AniList" : "TMDB";

  if (load.kind === "loading") {
    return (
      <div className="flex animate-pulse flex-col gap-3" aria-busy="true" aria-label="Loading details">
        <div className="h-4 w-1/3 rounded bg-raised" /><div className="h-16 rounded bg-raised" /><div className="h-24 rounded bg-raised" />
      </div>
    );
  }
  if (load.kind === "offline") {
    return (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-line px-6 py-10 text-center">
        <Icon name="wifiOff" size={46} className="text-mute" />
        <div className="font-display text-lg font-semibold">No internet connection</div>
        <p className="max-w-sm text-mute">Details are loaded live from {provider} and aren't saved on this PC, so you need to be online to see them.</p>
        <button className="btn-soft" onClick={onRetry}><Icon name="refresh" size={16} />Try again</button>
      </div>
    );
  }
  if (load.kind === "needs_tmdb") {
    return (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-line px-6 py-10 text-center">
        <div className="font-display text-lg font-semibold">TMDB isn't set up</div>
        <p className="max-w-sm text-mute">{load.message}</p>
        <button className="btn-primary" onClick={goSettings}>Open Settings</button>
      </div>
    );
  }
  if (load.kind === "error") {
    return (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-line px-6 py-10 text-center">
        <div className="font-display text-lg font-semibold">Couldn't load the details</div>
        <p className="max-w-sm text-mute">{load.message}</p>
        <button className="btn-soft" onClick={onRetry}>Try again</button>
      </div>
    );
  }

  const d = load.details;
  const movie = item.media_type === "movie";
  const facts: [string, ReactNode][] = [];
  if (d.score != null) facts.push(["Score", <span key="s" className="inline-flex items-center gap-1"><Icon name="star" size={14} className="text-music" />{d.score} / 10</span>]);
  if (d.status) facts.push(["Status", d.status === "finished" ? (movie ? "Released" : "Finished") : STATUS_TEXT[d.status]]);
  const released = fmtDate(d.release_date);
  if (released) facts.push(["Released", released]);
  if (d.runtime_minutes) facts.push(["Runtime", fmtRuntime(d.runtime_minutes, movie)]);
  const eps = d.episodes ? episodesText(d.episodes) : null;
  if (eps) facts.push(["Episodes", eps]);
  if (d.next_episode) facts.push(["Next episode", `${d.next_episode.number ? `Episode ${d.next_episode.number} · ` : ""}${fmtNext(d.next_episode.air_date)}`]);
  if (d.studios.length) facts.push(["Studio", d.studios.join(", ")]);
  if (d.countries.length) facts.push(["Country", d.countries.map(countryName).join(", ")]);
  if (d.original_title) facts.push(["Original title", d.original_title]);

  const a = d.anime;
  const animeRows: [string, ReactNode][] = [];
  if (a?.format) animeRows.push(["Format", a.format]);
  if (a?.source) animeRows.push(["Source", a.source]);
  if (a?.season) animeRows.push(["Season", a.season]);
  if (a?.romaji) animeRows.push(["Romaji title", a.romaji]);

  const link = (url: string) => (isTauri() ? openUrl(url) : Promise.resolve(window.open(url, "_blank")));

  return (
    <div className="flex flex-col gap-6">
      {facts.length > 0 && <Facts rows={facts} />}
      {d.genres.length > 0 && <div><h3 className="mb-2 text-sm font-semibold">Genres</h3><Chips items={d.genres} /></div>}
      {d.synopsis && <div><h3 className="mb-1.5 text-sm font-semibold">Synopsis</h3><p className="whitespace-pre-line leading-relaxed text-ink/90">{d.synopsis}</p></div>}
      {d.cast.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Top cast</h3>
          <ul className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
            {d.cast.map((c, i) => (
              <li key={`${c.person}-${i}`} className="min-w-0 truncate">
                <span className="font-medium">{c.person}</span>{c.role && <span className="text-mute"> · {c.role}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {a && (animeRows.length > 0 || a.tags.length > 0) && (
        <section className="rounded-xl border border-line bg-raised/40 p-4" aria-label="Anime details">
          <h3 className="mb-3 text-sm font-semibold">Anime details</h3>
          {animeRows.length > 0 && <Facts rows={animeRows} />}
          {a.tags.length > 0 && <div className={animeRows.length ? "mt-3.5" : ""}><div className="mb-1.5 text-xs font-medium text-mute">Tags</div><Chips items={a.tags} /></div>}
        </section>
      )}
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {d.trailer_url && <button className="btn-soft" onClick={() => link(d.trailer_url!)}><Icon name="play" size={14} />Watch trailer</button>}
        <button className="btn-ghost" onClick={() => link(d.link.url)}><Icon name="external" size={15} />Open on {d.link.label}</button>
        <p className="ml-auto max-w-xs text-right text-xs text-mute">
          {d.source === "tmdb" ? "This product uses the TMDB API but is not endorsed or certified by TMDB." : "Anime data from AniList."}
        </p>
      </div>
    </div>
  );
}

/* ---------------- the popup ---------------- */
export default function WatchDetailsModal({ item, onClose, onChanged, preview }: { item: WatchItem; onClose: () => void; onChanged?: () => void; preview?: boolean }) {
  const { toast, go } = useApp();
  const [it, setIt] = useState<WatchItem>(item);
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const movie = it.media_type === "movie";

  // Live lookup each time the popup opens. The result lives only in this component.
  const fetchDetails = useCallback(() => {
    return rpc<DetailsResponse>(preview ? "media_details" : "watchlist_details", { id: item.id })
      .then((r) => setLoad(r.state === "ok" ? { kind: "ok", details: r.details } : r.state === "offline" ? { kind: "offline" } : r.state === "needs_tmdb" ? { kind: "needs_tmdb", message: r.message } : { kind: "error", message: r.message }))
      .catch((e) => setLoad({ kind: "error", message: (e as Error).message }));
  }, [item.id, preview]);
  useEffect(() => { void fetchDetails(); }, [fetchDetails, reload]);
  const retry = () => { setLoad({ kind: "loading" }); setReload((n) => n + 1); };

  const run = async (fn: () => Promise<WatchItem | undefined>) => {
    setBusy(true);
    try {
      const next = await fn();
      if (next) setIt(next);
      onChanged?.();
    } catch (e) { toast((e as Error).message, "error"); }
    setBusy(false);
  };
  const setStatus = (status: WatchStatus) => run(() => rpc<WatchItem>("watchlist_update", { id: it.id, status }));
  const rate = (rating: number | null) => run(() => rpc<WatchItem>("watchlist_update", { id: it.id, rating }));
  const adjust = (delta: number) => run(async () => {
    const r = await rpc<AdjustResult>("watchlist_adjust", { id: it.id, delta });
    if (r.completed) toast(`Marked ${r.item.title} as completed`, "success");
    return r.item;
  });
  const refresh = async () => {
    setRefreshing(true);
    try {
      const r = await rpc<{ item: WatchItem; result: string; completed: boolean }>("watchlist_refresh_one", { id: it.id });
      setIt(r.item);
      onChanged?.();
      toast(r.result === "unchanged" ? `${it.title} is already up to date` : r.item.airing && r.item.latest_aired ? `Episode ${r.item.latest_aired} has aired` : `${it.title} updated`, "success");
      setReload((n) => n + 1);       // the live details may have changed too
    } catch (e) { toast((e as Error).message, "error"); }
    setRefreshing(false);
  };

  const denom = episodeDenominator(it);
  const pct = denom ? Math.min(100, (it.progress / denom) * 100) : 0;
  const cap = episodeCap(it);
  const canSub = it.progress > 0;
  const canAdd = cap == null || it.progress < cap;
  const nextUp = it.airing ? nextAirCountdown(it.next_air_at) : null;

  return (
    <Modal title={it.title} onClose={onClose} width="max-w-3xl">
      <div className="flex flex-col gap-6">
        <div className="flex gap-5">
          <Poster item={it} className="aspect-[2/3] w-36 shrink-0 rounded-xl" />
          <div className="flex min-w-0 flex-1 flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2 text-[13px] text-mute">
              <span className="rounded-full bg-raised px-2.5 py-0.5 font-medium text-ink">{TYPE_LABEL[it.media_type]}</span>
              <AiringBadge item={it} />
              {nextUp && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-raised px-2.5 py-0.5 text-xs font-medium"
                  title={it.next_air_at ? (fmtDate(it.next_air_at) ?? it.next_air_at) : undefined}>
                  <Icon name="clock" size={12} />{nextUp === "soon" ? "Airing soon" : `in ${nextUp}`}
                </span>
              )}
              <span>{[it.release_year, it.genres].filter(Boolean).join(" · ")}</span>
            </div>

            {!preview && (
              <section className="flex flex-col gap-3.5 rounded-xl border border-line bg-raised/40 p-4" aria-label="Your progress">
              <div className="flex flex-wrap items-center gap-2">
                <select aria-label="Status" className="field w-auto" value={it.status} disabled={busy} onChange={(e) => setStatus(e.target.value as WatchStatus)}>
                  {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                {!movie && (
                  <button className="btn-soft" disabled={refreshing} onClick={refresh}>
                    <Icon name="refresh" size={16} className={refreshing ? "animate-spin" : ""} />Check for new episodes
                  </button>
                )}
              </div>

              {!movie && (
                <div>
                  <div className="mb-1.5 flex items-baseline justify-between gap-2 text-[13px]" title={airingTitle(it)}>
                    <span className="text-mute">Episode <strong className="text-ink">{it.progress}</strong> of {episodeTotalLabel(it)}</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-raised"><div className="h-full rounded-full bg-watch transition-all" style={{ width: `${pct}%` }} /></div>
                  <div className="mt-2.5 grid grid-cols-6 gap-1.5" role="group" aria-label="Change episode count">
                    {[-100, -10, -1, 1, 10, 100].map((d) => (
                      <button key={d} disabled={busy || (d < 0 ? !canSub : !canAdd)} onClick={() => adjust(d)}
                        aria-label={`${d > 0 ? "Add" : "Subtract"} ${Math.abs(d)} episode${Math.abs(d) === 1 ? "" : "s"}`}
                        className={`${d === 1 ? "btn-primary" : "btn-soft"} px-0 py-1.5 font-display text-[15px] font-semibold`}>
                        {d > 0 ? `+${d}` : `−${Math.abs(d)}`}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <div className="mb-1.5 text-[13px] text-mute">Your rating</div>
                <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Your rating">
                  {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
                    <button key={n} disabled={busy} onClick={() => rate(n)} aria-pressed={it.rating === n} aria-label={`Rate ${n} out of 10`}
                      className={`btn-soft h-8 w-8 px-0 py-0 font-display text-sm font-semibold ${it.rating === n ? "!bg-brand !text-white dark:!text-[#111113]" : ""}`}>{n}</button>
                  ))}
                  {it.rating != null && <button className="btn-ghost ml-1 px-2 py-1 text-[13px]" disabled={busy} onClick={() => rate(null)}>Clear</button>}
                </div>
              </div>
            </section>
            )}
          </div>
        </div>

        <DetailsBody load={load} item={it} onRetry={retry} goSettings={() => { onClose(); go("settings"); }} />
      </div>
    </Modal>
  );
}
