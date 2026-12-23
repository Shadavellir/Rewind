import { useEffect, useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { TYPE_LABEL } from "../lib/format";
import type { SearchResult, WatchItem, WatchStatus } from "../lib/types";
import { Icon, Modal, Poster, useDebounced } from "./ui";
import WatchDetailsModal from "./WatchDetailsModal";

export default function MediaSearchModal({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const { settings, toast, go } = useApp();
  const tmdbOn = settings.enable_tmdb === "1";
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const [status, setStatus] = useState<WatchStatus>("plan_to_watch");
  const [info, setInfo] = useState<SearchResult | null>(null);
  const dq = useDebounced(q.trim(), 350);

  useEffect(() => {
    if (dq.length < 2) { setResults([]); setErrors([]); return; }
    let alive = true;
    setLoading(true);
    rpc<{ results: SearchResult[]; errors: string[] }>("search_media", { query: dq })
      .then((r) => { if (alive) { setResults(r.results); setErrors(r.errors); } })
      .catch((e) => alive && setErrors([(e as Error).message]))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [dq]);

  const add = async (item: SearchResult) => {
    try {
      await rpc("watchlist_add", { item, status });
      setAdded((s) => new Set(s).add(item.id));
      onAdded();
      toast(`Added ${item.title}`, "success");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const toItem = (r: SearchResult): WatchItem => ({
    id: r.id,
    media_type: r.media_type,
    title: r.title,
    genres: r.genres,
    release_year: r.release_year,
    poster_url: r.poster_url,
    local_poster_path: null,
    status: "plan_to_watch",
    progress: 0,
    total_episodes: r.total_episodes,
    rating: null,
    airing: r.airing ? 1 : null,
    latest_aired: r.latest_aired ?? null,
    next_air_at: r.next_air_at ?? null,
    updated_at: new Date().toISOString(),
  });

  if (info) return <WatchDetailsModal preview item={toItem(info)} onClose={() => setInfo(null)} />;

  return (
    <Modal title="Add to watchlist" onClose={onClose} width="max-w-2xl">
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
          <input autoFocus className="field pl-10" placeholder="Search movies, series or anime" value={q}
            onChange={(e) => setQ(e.target.value)} aria-label="Search titles" />
        </div>
        <select className="field w-auto" aria-label="Add as" value={status} onChange={(e) => setStatus(e.target.value as WatchStatus)}>
          <option value="plan_to_watch">Plan to watch</option>
          <option value="watching">Watching</option>
          <option value="completed">Completed</option>
        </select>
      </div>
      {!tmdbOn && (
        <p className="mt-2 text-[13px] text-mute">
          Showing anime only. To search movies and series,{" "}
          <button className="text-brand underline" onClick={() => { onClose(); go("settings"); }}>turn on TMDB in Settings</button>.
        </p>
      )}
      {errors.map((e) => <p key={e} className="mt-2 rounded-lg bg-bad/10 px-3 py-2 text-[13px] text-bad">{e}</p>)}
      <ul className="mt-4 flex flex-col gap-2">
        {loading && <li className="py-6 text-center text-mute">Searching…</li>}
        {!loading && dq.length >= 2 && results.length === 0 && errors.length === 0 && (
          <li className="py-6 text-center text-mute">No matches for “{dq}”.</li>
        )}
        {results.map((r) => (
          <li key={r.id} className="flex items-center gap-3 rounded-lg border border-line p-2.5">
            <Poster item={{ id: r.id, title: r.title, poster_url: r.poster_url, local_poster_path: null }} className="h-[72px] w-12 shrink-0 rounded-md" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold">{r.title}</div>
              <div className="truncate text-[13px] text-mute">
                {TYPE_LABEL[r.media_type]}{r.release_year ? ` · ${r.release_year}` : ""}
                {r.airing ? ` · Airing${r.latest_aired ? ` (ep ${r.latest_aired})` : ""}` : r.total_episodes && r.media_type !== "movie" ? ` · ${r.total_episodes} ep` : ""}
                {r.genres ? ` · ${r.genres}` : ""}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button className="btn-soft" onClick={() => setInfo(r)}><Icon name="info" size={16} />Info</button>
              {added.has(r.id)
                ? <span className="inline-flex items-center gap-1 text-[13px] font-medium text-good"><Icon name="check" size={16} />Added</span>
                : <button className="btn-soft" onClick={() => add(r)}><Icon name="plus" size={16} />Add</button>}
            </div>
          </li>
        ))}
      </ul>
    </Modal>
  );
}
