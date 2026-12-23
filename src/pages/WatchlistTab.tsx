import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useDragReorder } from "../lib/useDragReorder";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { STATUS_LABEL, TYPE_LABEL, airingTitle, episodeCap, episodeDenominator, episodeTotalLabel } from "../lib/format";
import type { AdjustResult, WatchItem, WatchStatus } from "../lib/types";
import BulkEditModal from "../components/BulkEditModal";
import EpisodeMenu from "../components/EpisodeMenu";
import RatingModal from "../components/RatingModal";
import WatchDetailsModal from "../components/WatchDetailsModal";
import { AiringBadge, EmptyState, Icon, PageHeader, Poster, Select, SortMenu, useDebounced, type SortOption } from "../components/ui";

interface ListRes { items: WatchItem[]; genres: string[]; years: number[]; total: number }
type Sort = "title" | "status" | "year" | "type" | "added" | "modified" | "manual";

const SORT_OPTIONS: SortOption<Sort>[] = [
  { value: "title", label: "Title", hints: ["A → Z", "Z → A"] },
  { value: "status", label: "Status", hints: ["Watching first", "Dropped first"] },
  { value: "year", label: "Year", hints: ["Newest first", "Oldest first"] },
  { value: "type", label: "Type", hints: ["Movies first", "Anime first"] },
  { value: "added", label: "Recently added", hints: ["Newest first", "Oldest first"] },
  { value: "modified", label: "Recently modified", hints: ["Newest first", "Oldest first"] },
  { value: "manual", label: "Custom order" },
];
const SORT_KEY = "rewind-watch-sort";
const REVERSE_KEY = "rewind-watch-reversed";
const ROWS_PER_PAGE = 5;
let savedPage = 1; // survives switching tabs

function loadSort(): Sort {
  try {
    const v = localStorage.getItem(SORT_KEY);
    if (v === "recent") return "modified";
    return SORT_OPTIONS.some((o) => o.value === v) ? (v as Sort) : "modified";
  } catch { return "modified"; }
}
function loadReversed(): boolean {
  try { return localStorage.getItem(REVERSE_KEY) === "1"; } catch { return false; }
}

function itemClasses(
  selectMode: boolean,
  dragId: string | null,
  isSel: boolean,
  dragMatch: boolean,
  canReorder: boolean
): string {
  const parts: string[] = [
    "group panel relative flex cursor-pointer flex-col overflow-hidden transition duration-200"
  ];
  if (!selectMode && !dragId) {
    parts.push("motion-safe:hover:z-10 motion-safe:hover:scale-[1.03] hover:shadow-xl");
  }
  if (canReorder && dragId) {
    parts.push("cursor-grabbing");
  }
  if (isSel) {
    parts.push("ring-2 ring-brand");
  }
  if (dragMatch) {
    parts.push("opacity-40 ring-2 ring-brand");
  }
  return parts.join(" ");
}

export default function WatchlistTab() {
  const { toast, openAddMedia } = useApp();
  const [q, setQ] = useState("");
  const [type, setType] = useState("all");
  const [status, setStatus] = useState("all");
  const [genre, setGenre] = useState("all");
  const [year, setYear] = useState("all");
  const [sort, setSort] = useState<Sort>(loadSort);
  const [reversed, setReversed] = useState<boolean>(loadReversed);
  const [res, setRes] = useState<ListRes>({ items: [], genres: [], years: [], total: 0 });
  const [loaded, setLoaded] = useState(false);
  const [rate, setRate] = useState<WatchItem | null>(null);
  const [rateEdit, setRateEdit] = useState<WatchItem | null>(null);
  const [confirmDel, setConfirmDel] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState<Set<string>>(new Set());
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [details, setDetails] = useState<WatchItem | null>(null);
  const [bulkEdit, setBulkEdit] = useState(false);
  const [bulkConfirm, setBulkConfirm] = useState(false);
  const dq = useDebounced(q, 80);

  const rootRef = useRef<HTMLDivElement>(null);
  const [gridEl, setGridEl] = useState<HTMLDivElement | null>(null);
  const [page, setPage] = useState(savedPage);
  const [columns, setColumns] = useState(0);
  const [jump, setJump] = useState(String(savedPage));

  // Filters‑active flag
  const filtersActive = !!q || type !== "all" || status !== "all" || genre !== "all" || year !== "all";
  const canReorder = sort === "manual" && !filtersActive && !selectMode;

  // ── Pagination ───────────────────────────────────────────────────
  const perPage = columns * ROWS_PER_PAGE;
  const totalPages = perPage ? Math.max(1, Math.ceil(res.items.length / perPage)) : 1;
  const safePage = perPage ? Math.min(page, totalPages) : page;
  const start = (safePage - 1) * perPage;
  const pageItems = res.items.slice(start, start + perPage);

  const layout = useRef({ page: safePage, columns });
  layout.current = { page: safePage, columns };
  const anchorRef = useRef<number | null>(null);

  // Count grid columns, and keep the first visible title on screen when the count changes
  useLayoutEffect(() => {
    if (!gridEl) return;
    let timer: number | undefined;
    const measure = () => {
      const next = getComputedStyle(gridEl).gridTemplateColumns.split(" ").filter(Boolean).length;
      const { page: current, columns: prev } = layout.current;
      if (!next || next === prev) return;
      if (prev) {
        const visible = Math.max(0, Array.from(gridEl.children).findIndex((c) => c.getBoundingClientRect().bottom > 150));
        const anchor = (current - 1) * prev * ROWS_PER_PAGE + visible;
        anchorRef.current = visible > 0 ? anchor % (next * ROWS_PER_PAGE) : null;
        setPage(Math.floor(anchor / (next * ROWS_PER_PAGE)) + 1);
      }
      setColumns(next);
    };
    measure();
    const observer = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(measure, 200);
    });
    observer.observe(gridEl);
    return () => { window.clearTimeout(timer); observer.disconnect(); };
  }, [gridEl]);

  useLayoutEffect(() => {
    if (anchorRef.current == null) return;
    gridEl?.children[anchorRef.current]?.scrollIntoView({ block: "nearest" });
    anchorRef.current = null;
  }, [columns, gridEl]);

  // Back to page 1 when search, filters or sort change
  const filterKey = JSON.stringify([q, type, status, genre, year, sort, reversed]);
  const prevFilterKey = useRef(filterKey);
  useEffect(() => {
    if (prevFilterKey.current === filterKey) return;
    prevFilterKey.current = filterKey;
    setPage(1);
  }, [filterKey]);

  // Step back if the last page empties
  useEffect(() => {
    if (loaded && perPage && page > totalPages) setPage(totalPages);
  }, [loaded, perPage, page, totalPages]);

  // Filters reset when the tab is left, so only an unfiltered page is worth keeping
  useEffect(() => { savedPage = filtersActive ? 1 : page; }, [page, filtersActive]);
  useEffect(() => { setJump(String(safePage)); }, [safePage]);

  const goTo = (n: number) => {
    const next = Math.min(totalPages, Math.max(1, n));
    setJump(String(next));
    if (next === safePage) return;
    setPage(next);
    rootRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const submitJump = () => {
    const n = parseInt(jump, 10);
    if (Number.isNaN(n)) setJump(String(safePage));
    else goTo(n);
  };

  // ── Load watchlist data ──────────────────────────────────────────
  const load = useCallback(() => {
    return rpc<ListRes>("watchlist_list", { q: dq, media_type: type, status, genre, year, sort, reverse: reversed })
      .then((r) => {
        setRes(r);
        setLoaded(true);
      })
      .catch((e) => toast(e.message, "error"));
  }, [dq, type, status, genre, year, sort, reversed, toast]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const h = () => void load();
    window.addEventListener("rewind:watchlist-changed", h);
    return () => window.removeEventListener("rewind:watchlist-changed", h);
  }, [load]);

  // Reset selection when filters change
  useEffect(() => { setSelected(new Set()); setBulkConfirm(false); }, [dq, type, status, genre, year]);

  // Select every title matching the search and filters, on all pages
  const selectAllMatching = () => setSelected(new Set(res.items.map((i) => i.id)));

  const changeSort = (next: Sort) => {
    setSort(next);
    setReversed(false);
    try { localStorage.setItem(SORT_KEY, next); localStorage.setItem(REVERSE_KEY, "0"); } catch { /* ignore */ }
  };
  const toggleReverse = () => {
    setReversed((r) => { try { localStorage.setItem(REVERSE_KEY, r ? "0" : "1"); } catch { /* ignore */ }; return !r; });
  };

  /* ---------------- single-title actions ---------------- */
  const act = async (fn: () => Promise<void>) => { try { await fn(); await load(); } catch (e) { toast((e as Error).message, "error"); } };
  const inc = (it: WatchItem) => act(async () => { const r = await rpc<AdjustResult>("watchlist_inc", { id: it.id }); if (r.completed) setRate(r.item); });
  const adjusted = (r: AdjustResult) => { if (r.completed && !r.item.rating) setRate(r.item); void load(); };
  const setSt = (it: WatchItem, st: WatchStatus) => act(async () => { const r = await rpc<WatchItem>("watchlist_update", { id: it.id, status: st }); if (st === "completed" && !it.rating) setRate(r); });
  const del = (it: WatchItem) => act(async () => { await rpc("watchlist_delete", { id: it.id }); setConfirmDel(null); });
  const refreshOne = async (it: WatchItem) => {
    setRefreshing((s) => new Set(s).add(it.id));
    try {
      const r = await rpc<{ item: WatchItem; result: string; completed: boolean }>("watchlist_refresh_one", { id: it.id });
      const n = r.item.latest_aired;
      toast(
        r.result === "unchanged" ? `${it.title} is already up to date`
          : r.item.airing && n ? `${it.title}: episode ${n} has aired`
          : `${it.title} updated`,
        "success");
      if (r.completed && !r.item.rating) setRate(r.item);
      await load();
    } catch (e) { toast((e as Error).message, "error"); } finally {
      setRefreshing((s) => { const n = new Set(s); n.delete(it.id); return n; });
    }
  };

  /* ---------------- selection ---------------- */
  const toggle = (id: string) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const exitSelect = () => { setSelectMode(false); setSelected(new Set()); setBulkConfirm(false); };
  const bulkDelete = async () => {
    try {
      const r = await rpc<{ deleted: number }>("watchlist_bulk", { ids: [...selected], action: "delete" });
      toast(`Removed ${r.deleted} title${r.deleted === 1 ? "" : "s"}`, "success");
      setSelected(new Set());
      setBulkConfirm(false);
      await load();
    } catch (e) { toast((e as Error).message, "error"); }
  };

  /* ---------------- drag to reorder (custom order only) ---------------- */
  const drag = useDragReorder({
    enabled: canReorder,
    items: res.items,
    idOf: (i) => i.id,
    onCommit: async (ids) => {
      try { await rpc("watchlist_reorder", { ids }); await load(); }
      catch (e) { toast((e as Error).message, "error"); }
    },
  });
  const dragId = drag.dragId;
  const ghostItem = dragId ? res.items.find((i) => i.id === dragId) : null;

  const pills = [["all", "All"], ["movie", "Movies"], ["series", "Series"], ["anime", "Anime"]];

  // ── Render ────────────────────────────────────────────────────────
  return (
    <div ref={rootRef}>
      <PageHeader title="Watchlist">
        <button className={selectMode ? "btn-soft !bg-brand/15 !text-brand" : "btn-soft"} aria-pressed={selectMode}
          onClick={() => (selectMode ? exitSelect() : setSelectMode(true))}>
          <Icon name="select" size={16} />{selectMode ? "Cancel selecting" : "Select"}
        </button>
        <button className="btn-primary" onClick={openAddMedia}><Icon name="plus" size={16} />Add title</button>
      </PageHeader>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-64">
          <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
          <input className="field pl-10" placeholder="Search your list" aria-label="Search watchlist" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="inline-flex rounded-lg bg-raised p-0.5" role="radiogroup" aria-label="Type">
          {pills.map(([v, l]) => (
            <button key={v} role="radio" aria-checked={type === v} onClick={() => setType(v)}
              className={[ "rounded-md", "px-3", "py-1.5", "text-[13px]", "font-medium", type === v ? "bg-surface shadow-sm" : "text-mute hover:text-ink" ].join(" ")}>{l}</button>
          ))}
        </div>
        <Select label="Status" value={status} onChange={setStatus}>
          <option value="all">Any status</option>
          {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </Select>
        <Select label="Genre" value={genre} onChange={setGenre}>
          <option value="all">Any genre</option>{res.genres.map((g) => <option key={g}>{g}</option>)}
        </Select>
        <Select label="Release year" value={year} onChange={setYear}>
          <option value="all">Any year</option>{res.years.map((y) => <option key={y}>{y}</option>)}
        </Select>
        <div className="ml-auto"><SortMenu value={sort} options={SORT_OPTIONS} onChange={changeSort} reversed={reversed} onReverse={toggleReverse} /></div>
      </div>

      {res.items.length === 0 && loaded ? (
        <EmptyState title={filtersActive ? "No titles match these filters" : "Your watchlist is empty"}
          hint="Search TMDB for movies and series, or AniList for anime, and add them in one click."
          action={<button className="btn-primary" onClick={openAddMedia}>Add a title</button>}
        />
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-6 pb-6" ref={setGridEl}>
          {pageItems.map((it) => {
            const denom = episodeDenominator(it);
            const cap = episodeCap(it);
            const pct = denom ? Math.min(100, (it.progress / denom) * 100) : 0;
            const isSel = selected.has(it.id);
            const busy = refreshing.has(it.id);
            return (
              <article key={it.id} {...drag.cardProps(it.id)}
                onClick={(e) => {
                  if (selectMode) return toggle(it.id);
                  if ((e.target as HTMLElement).closest("button, select, input, a")) return;
                  setDetails(it);
                }}
                className={itemClasses(selectMode, dragId, isSel, dragId === it.id, canReorder)}>
                {/* ── Poster and its overlays ── */}
                <div className="relative overflow-hidden">
                  <Poster item={it} className="aspect-[2/3] w-full transition-transform duration-300" />

                  {!selectMode && (
                    <button onClick={() => setRateEdit(it)}
                      aria-label={it.rating != null ? `Change rating for ${it.title} (now ${it.rating})` : `Rate ${it.title}`}
                      className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-full bg-black/70 px-2 py-0.5 text-xs font-semibold text-white opacity-0 transition motion-safe:hover:scale-105 hover:bg-black/85 focus:opacity-100 group-hover:opacity-100">
                      <Icon name="star" size={12} />{it.rating ?? "Rate"}
                    </button>
                  )}

                  {selectMode && (
                    <span aria-hidden="true"
                      className={`absolute left-2 top-2 z-10 flex h-6 w-6 items-center justify-center rounded-full border-2 ${isSel ? "border-brand bg-brand text-surface" : "border-white bg-black/20 ring-2 ring-black/50"}`}>
                      {isSel && (
                        <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M5 13l4 4L19 7" />
                        </svg>
                      )}
                    </span>
                  )}

                  <div className="absolute bottom-2 left-2 z-10 flex items-center gap-1">
                    <span className="rounded-full bg-black/70 px-2 py-0.5 text-xs font-medium text-white">{TYPE_LABEL[it.media_type]}</span>
                    <AiringBadge item={it} />
                  </div>

                  {!selectMode && (
                    <div className="absolute right-2 top-2 z-10 flex gap-1">
                      {it.media_type !== "movie" && (
                        <button aria-label={`Check for new episodes of ${it.title}`} title="Check for new episodes" disabled={busy}
                          onClick={() => refreshOne(it)}
                          className={`rounded-full bg-black/70 p-1.5 text-white transition motion-safe:hover:scale-110 hover:bg-black/85 focus:opacity-100 ${busy ? "opacity-100" : "opacity-0 group-hover:opacity-100"}`}>
                          <Icon name="refresh" size={14} className={busy ? "animate-spin" : ""} />
                        </button>
                      )}
                      <button aria-label={`Remove ${it.title}`} onClick={() => setConfirmDel(it.id)}
                        className="rounded-full bg-black/70 p-1.5 text-white opacity-0 transition motion-safe:hover:scale-110 hover:bg-black/85 focus:opacity-100 group-hover:opacity-100">
                        <Icon name="trash" size={14} />
                      </button>
                    </div>
                  )}
                </div>

                {/* ── Card body ── */}
                <div className="flex flex-1 flex-col gap-2 p-3">
                  <div>
                    <h3 className="line-clamp-2 text-[15px] font-semibold leading-snug" title={it.title}>
                      <button className="text-left transition-colors hover:text-brand" onClick={() => { if (!selectMode) setDetails(it); }}>{it.title}</button>
                    </h3>
                    <div className="mt-0.5 truncate text-[13px] text-mute">{[it.release_year, it.genres].filter(Boolean).join(" · ")}</div>
                  </div>
                  {it.media_type !== "movie" && (
                    <div>
                      <div className="mb-1 text-[13px] text-mute" title={airingTitle(it)}>{it.progress} / {episodeTotalLabel(it)}</div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-raised"><div className="h-full rounded-full bg-watch" style={{ width: `${pct}%` }} /></div>
                    </div>
                  )}
                  {confirmDel === it.id ? (
                    <div className="mt-auto flex gap-2">
                      <button className="btn-danger flex-1 px-2 py-1.5 text-[13px]" onClick={() => del(it)}>Remove</button>
                      <button className="btn-ghost px-2 py-1.5 text-[13px]" onClick={() => setConfirmDel(null)}>Keep</button>
                    </div>
                  ) : (
                    <div className="mt-auto flex flex-col gap-2">
                      <div className="flex items-center gap-2">
                        <select aria-label={`Status of ${it.title}`} className="field min-w-0 flex-1 px-2 py-1.5 text-[13px]" value={it.status}
                          onChange={(e) => setSt(it, e.target.value as WatchStatus)}>
                          {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                        </select>
                        {it.media_type === "movie" && it.status !== "completed" && (
                          <button className="btn-soft shrink-0 px-2.5 py-1.5 text-[13px]" onClick={() => setSt(it, "completed")}>Watched</button>
                        )}
                        {it.media_type !== "movie" && it.status !== "watching" && <EpisodeMenu item={it} onAdjusted={adjusted} />}
                      </div>
                      {it.media_type !== "movie" && it.status === "watching" && (
                        <div className="flex items-center gap-2">
                          <button className="btn-primary flex-1 px-2.5 py-1.5 text-[13px]" onClick={() => inc(it)} disabled={cap != null && it.progress >= cap}>+1 Ep</button>
                          <EpisodeMenu item={it} onAdjusted={adjusted} />
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* ── Pagination bar ───────────────────────────────────────── */}
      {perPage > 0 && res.items.length > 0 && (
        <nav className="flex flex-col items-center gap-2 pb-4" aria-label="Watchlist pages">
          {totalPages > 1 && (
            <div className="flex items-center gap-1">
              <button className="btn-ghost px-3 py-1.5 disabled:opacity-40" aria-label="First page" disabled={safePage === 1} onClick={() => goTo(1)}>«</button>
              <button className="btn-ghost px-3 py-1.5 disabled:opacity-40" aria-label="Previous page" disabled={safePage === 1} onClick={() => goTo(safePage - 1)}>‹</button>
              <input className="field w-14 px-2 py-1.5 text-center text-[13px]" aria-label="Go to page" inputMode="numeric" value={jump}
                onChange={(e) => setJump(e.target.value.replace(/\D/g, ""))}
                onKeyDown={(e) => { if (e.key === "Enter") submitJump(); }}
                onBlur={submitJump} />
              <span className="mr-1 text-[13px] text-mute">/ {totalPages}</span>
              <button className="btn-ghost px-3 py-1.5 disabled:opacity-40" aria-label="Next page" disabled={safePage === totalPages} onClick={() => goTo(safePage + 1)}>›</button>
              <button className="btn-ghost px-3 py-1.5 disabled:opacity-40" aria-label="Last page" disabled={safePage === totalPages} onClick={() => goTo(totalPages)}>»</button>
            </div>
          )}
          <div className="text-[13px] text-mute">
            {totalPages > 1
              ? `${start + 1}–${start + pageItems.length} of ${res.items.length} titles`
              : `${res.items.length} title${res.items.length === 1 ? "" : "s"}`}
          </div>
        </nav>
      )}

      {/* ── Selection toolbar (bottom) ───────────────────────────── */}
      {selectMode && (
        <div className="sticky bottom-4 z-20 mx-auto mt-2 flex w-fit max-w-full flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface px-4 py-2.5 shadow-2xl" role="toolbar" aria-label="Selection actions">
          <span className="min-w-[84px] font-medium">{selected.size} selected</span>
          <button className="btn-ghost px-2.5 py-1.5" onClick={selectAllMatching}>Select all ({res.items.length})</button>
          <button className="btn-ghost px-2.5 py-1.5" disabled={!selected.size} onClick={() => setSelected(new Set())}>Clear</button>
          <span className="mx-1 h-5 w-px bg-line" />
          <button className="btn-soft px-3 py-1.5" disabled={!selected.size} onClick={() => setBulkEdit(true)}><Icon name="edit" size={16} />Edit</button>
          {bulkConfirm ? (
            <>
              <span className="text-bad">Remove {selected.size} title{selected.size === 1 ? "" : "s"}?</span>
              <button className="btn-danger px-3 py-1.5" onClick={bulkDelete}>Remove</button>
              <button className="btn-ghost px-3 py-1.5" onClick={() => setBulkConfirm(false)}>Keep</button>
            </>
          ) : (
            <button className="btn-danger px-3 py-1.5" disabled={!selected.size} onClick={() => setBulkConfirm(true)}><Icon name="trash" size={16} />Remove</button>
          )}
          <button className="btn-primary px-3 py-1.5" onClick={exitSelect}>Done</button>
        </div>
      )}

      {drag.ghost && ghostItem && createPortal(
        <div className="pointer-events-none fixed z-50 w-[110px] -rotate-3 overflow-hidden rounded-xl border-2 border-brand bg-surface shadow-2xl"
          style={{ left: drag.ghost.x - 55, top: drag.ghost.y - 80 }}>
          <Poster item={ghostItem} className="aspect-[2/3] w-full" />
          <div className="truncate px-2 py-1 text-xs font-semibold">{ghostItem.title}</div>
        </div>, document.body)
      }

      {details && <WatchDetailsModal key={details.id} item={details} onClose={() => setDetails(null)} onChanged={() => void load()} />}
      {rate && <RatingModal id={rate.id} title={rate.title} onClose={() => setRate(null)} onSaved={() => void load()} />}
      {rateEdit && <RatingModal mode="edit" id={rateEdit.id} title={rateEdit.title} current={rateEdit.rating} onClose={() => setRateEdit(null)} onSaved={() => void load()} />}
      {bulkEdit && <BulkEditModal ids={[...selected]} onClose={() => setBulkEdit(false)} onDone={() => void load()} />}
    </div>
  );
}