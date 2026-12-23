import { useCallback, useEffect, useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { episodeCap, episodeDenominator, episodeTotalLabel, fmtDuration, fmtHours, fmtMins, timeAgo } from "../lib/format";
import type { AdjustResult, HomeData, WatchItem } from "../lib/types";
import ActivityHeatmap from "../components/ActivityHeatmap";
import EpisodeMenu from "../components/EpisodeMenu";
import FirstRunCard from "../components/FirstRunCard";
import RatingModal from "../components/RatingModal";
import WatchDetailsModal from "../components/WatchDetailsModal";
import WrappedModal from "../components/WrappedModal";
import { AiringBadge, EmptyState, Icon, PageHeader, Poster, SectionTitle, useInterval } from "../components/ui";

function Stat({ label, value, unit, sub, color }: { label: string; value: string; unit: string; sub: string; color: string }) {
  return (
    <div className="px-5 py-4">
      <div className="text-[13px] font-medium text-mute">{label}</div>
      <div className="mt-1 flex items-baseline gap-1.5">
        <span className="font-display text-[34px] font-bold leading-none" style={{ color: `rgb(var(${color}))` }}>{value}</span>
        <span className="text-mute">{unit}</span>
      </div>
      <div className="mt-1.5 text-[13px] text-mute">{sub}</div>
    </div>
  );
}

export default function HomeTab() {
  const { toast, status, saveSettings } = useApp();
  const [data, setData] = useState<HomeData | null>(null);
  const [rate, setRate] = useState<WatchItem | null>(null);
  const [firstRun, setFirstRun] = useState(false);
  const [wrapped, setWrapped] = useState(false);
  const [details, setDetails] = useState<WatchItem | null>(null);

  const load = useCallback(() => {
    rpc<HomeData>("get_home").then((d) => { setData(d); setFirstRun(d.first_run); }).catch((e) => toast(e.message, "error"));
  }, [toast]);
  useEffect(load, [load]);
  useInterval(load, 60_000);

  const inc = async (it: WatchItem) => {
    try {
      const r = await rpc<{ item: WatchItem; completed: boolean }>("watchlist_inc", { id: it.id });
      if (r.completed) setRate(r.item);
      load();
    } catch (e) { toast((e as Error).message, "error"); }
  };
  const adjusted = (r: AdjustResult) => { if (r.completed && !r.item.rating) setRate(r.item); load(); };
  const resume = async () => { await rpc("set_pause", { minutes: null }); };

  if (!data) return <div className="text-mute">Loading…</div>;
  const s = data.stats;
  const live = status ?? data.status;
  const paused = !!live?.paused_until;
  const active = !!(live?.game || live?.in_call || live?.now_playing);

  return (
    <div>
      <PageHeader title="Home">
        <button className="btn-soft" onClick={() => setWrapped(true)}><Icon name="spark" size={16} />Rewind Wrapped</button>
      </PageHeader>
      {firstRun && <FirstRunCard onDismiss={() => { setFirstRun(false); void saveSettings({ first_run_dismissed: "1" }); }} />}

      {(paused || active) && (
        <section className="mb-5 flex flex-wrap items-center gap-x-8 gap-y-2 rounded-xl border border-line bg-raised px-5 py-3.5" aria-live="polite">
          {paused ? (
            <>
              <div><div className="text-[13px] text-mute">Tracking paused</div>
                <div className="font-display text-2xl font-bold text-music">{fmtMins(live!.paused_mins)} left</div></div>
              <button className="btn-primary ml-auto" onClick={resume}>Resume now</button>
            </>
          ) : (
            <>
              {live?.game && <div><div className="text-[13px] text-mute">Playing {live.game}</div>
                <div className="font-display text-2xl font-bold text-game">{fmtMins(live.game_mins)}</div></div>}
              {live?.in_call && <div><div className="text-[13px] text-mute">In a Discord call</div>
                <div className="font-display text-2xl font-bold text-call">{fmtMins(live.call_mins)}</div></div>}
              {live?.now_playing && <div className="min-w-0"><div className="text-[13px] text-mute">Listening on Spotify</div>
                <div className="truncate font-display text-2xl font-bold text-music" title={`${live.now_playing.title} - ${live.now_playing.artist}`}>
                  {live.now_playing.title}{live.now_playing.artist ? <span className="ml-2 text-base font-medium text-mute">{live.now_playing.artist}</span> : null}</div></div>}
            </>
          )}
        </section>
      )}

      <section className="panel mb-6 grid grid-cols-4 divide-x divide-line" aria-label="Summary">
        <Stat label="Watched" color="--watch" value={String(s.watch.episodes)} unit="episodes"
          sub={`≈ ${s.watch.hours} h · ${s.watch.week_titles} titles active this week`} />
        <Stat label="Played" color="--game" value={fmtHours(s.games.all.s)} unit="hours"
          sub={`${fmtDuration(s.games.week.s)} this week · ${s.games.all.n} sessions`} />
        <Stat label="On Discord" color="--call" value={fmtHours(s.discord.call_all)} unit="h in calls"
          sub={`${fmtHours(s.discord.client_all)} h open · ${fmtDuration(s.discord.call_week)} calls this week`} />
        <Stat label="Listened" color="--music" value={fmtHours(s.spotify.all_ms / 1000)} unit="hours"
          sub={`${fmtDuration(s.spotify.week_ms / 1000)} this week · ${s.spotify.plays} plays`} />
      </section>

      <section className="panel mb-6 p-5">
        <SectionTitle>Last 52 weeks</SectionTitle>
        <ActivityHeatmap data={data.heatmap} />
      </section>

      <section className="mb-6">
        <SectionTitle>Continue watching</SectionTitle>
        {data.continue_watching.length === 0 ? (
          <EmptyState title="Nothing in progress" hint="Series and anime you mark as Watching show up here with a one-click +1 Ep button." />
        ) : (
          <div className="flex gap-3 overflow-x-auto pb-2">
            {data.continue_watching.map((it) => {
              const denom = episodeDenominator(it);
              const cap = episodeCap(it);
              const pct = denom ? Math.min(100, (it.progress / denom) * 100) : 0;
              return (
                <article key={it.id} className="panel flex w-[300px] shrink-0 cursor-pointer gap-3 p-3 transition duration-200 motion-safe:hover:scale-[1.03] hover:shadow-xl"
                  onClick={(e) => { if (!(e.target as HTMLElement).closest("button, select, input, a")) setDetails(it); }}>
                  <Poster item={it} className="h-[108px] w-[72px] shrink-0 rounded-md" />
                  <div className="flex min-w-0 flex-1 flex-col">
                    <h3 className="truncate text-[15px] font-semibold" title={it.title}><button className="max-w-full truncate text-left transition-colors hover:text-brand" onClick={() => setDetails(it)}>{it.title}</button></h3>
                    <div className="mt-0.5 flex items-center gap-2 text-[13px] text-mute">Episode {it.progress} of {episodeTotalLabel(it)}<AiringBadge item={it} /></div>
                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-raised"><div className="h-full rounded-full bg-watch" style={{ width: `${pct}%` }} /></div>
                    <div className="mt-auto flex items-center gap-2">
                      <button className="btn-soft px-3 py-1.5 text-[13px]" onClick={() => inc(it)} disabled={cap != null && it.progress >= cap}>+1 Ep</button>
                      <EpisodeMenu item={it} onAdjusted={adjusted} />
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="pb-6">
        <SectionTitle>Past sessions</SectionTitle>
        {data.timeline.length === 0 ? (
          <EmptyState title="No sessions yet" hint="Launch a game or join a Discord call and it will appear here within a minute." />
        ) : (
          <ul className="panel divide-y divide-line">
            {data.timeline.map((t, i) => (
              <li key={i} className="flex items-center gap-3 px-4 py-2.5">
                <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${t.kind === "game" ? "bg-game" : t.kind === "call" ? "bg-call" : "bg-watch"}`} />
                <span className="min-w-0 flex-1 truncate font-medium">{t.title}</span>
                <span className="text-mute">{t.kind === "watched" ? "Finished" : fmtDuration(t.seconds ?? 0)}</span>
                <span className="w-24 text-right text-[13px] text-mute">{timeAgo(t.at)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {details && <WatchDetailsModal key={details.id} item={details} onClose={() => setDetails(null)} onChanged={load} />}
      {wrapped && <WrappedModal onClose={() => setWrapped(false)} />}
      {rate && <RatingModal id={rate.id} title={rate.title} onClose={() => setRate(null)} onSaved={load} />}
    </div>
  );
}
