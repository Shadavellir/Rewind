import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { open } from "@tauri-apps/plugin-dialog";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { useDragReorder } from "../lib/useDragReorder";
import { useRowPagination } from "../lib/useRowPagination";
import { fmtDate, fmtDuration, fmtHours } from "../lib/format";
import type { GameRow, PendingGame } from "../lib/types";
import { EmptyState, GameCover, Icon, Modal, PageHeader, SelectBox, SortMenu, useDebounced, type SortOption } from "../components/ui";

interface ListRes { items: GameRow[]; all_games: { exe_name: string; display_name: string }[]; ignored_count: number; total: number; pageSize?: number; lastPage?: number }
type Sort = "playtime" | "name" | "last" | "added" | "platform" | "manual";


const SORT_OPTIONS: SortOption<Sort>[] = [
  { value: "playtime", label: "Most played", hints: ["Most first", "Least first"] },
  { value: "name", label: "Name", hints: ["A → Z", "Z → A"] },
  { value: "last", label: "Last played", hints: ["Newest first", "Oldest first"] },
  { value: "added", label: "Recently added", hints: ["Newest first", "Oldest first"] },
  { value: "platform", label: "Platform", hints: ["A → Z", "Z → A"] },
  { value: "manual", label: "Custom order" },
];
const SORT_KEY = "rewind-games-sort";
const REVERSE_KEY = "rewind-games-reversed";
const ROWS_PER_PAGE = 5;
const loadSort = (): Sort => {
  try { const v = localStorage.getItem(SORT_KEY); return SORT_OPTIONS.some((o) => o.value === v) ? (v as Sort) : "playtime"; } catch { return "playtime"; }
};
const loadReversed = (): boolean => { try { return localStorage.getItem(REVERSE_KEY) === "1"; } catch { return false; } };

function ManageModal({ game, others, onClose, onSaved, onPickCover, onClearCover }: {
  game: GameRow; others: ListRes["all_games"]; onClose: () => void; onSaved: () => void;
  onPickCover: (g: GameRow) => void; onClearCover: (g: GameRow) => void;
}) {
  const { toast } = useApp();
  const [name, setName] = useState(game.display_name);
  const [platform, setPlatform] = useState(game.platform ?? "PC");
  const [genres, setGenres] = useState(game.genres ?? "");
  const [year, setYear] = useState(game.release_year ? String(game.release_year) : "");
  const [neverAgain, setNeverAgain] = useState(true);
  const [confirmDel, setConfirmDel] = useState(false);
  const [target, setTarget] = useState("");
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    try { await fn(); toast(msg, "success"); onSaved(); onClose(); } catch (e) { toast((e as Error).message, "error"); }
  };
  const save = () => run(() => rpc("game_update", { exe_name: game.exe_name, display_name: name, platform, genres, release_year: year }), "Saved");
  const merge = () => run(() => rpc("game_merge", { from_exe: game.exe_name, into_exe: target }), "Merged");
  const remove = () => run(() => rpc("game_remove", { exe_name: game.exe_name, never_again: neverAgain }),
    neverAgain ? "Removed from your list. Rewind won't track it again." : "Removed from your list. Its play time is kept.");
  const doDelete = () => run(() => rpc("game_delete", { exe_name: game.exe_name }), "Game and all of its data deleted");
  const choices = others.filter((o) => o.exe_name !== game.exe_name);
  return (
    <Modal title="Manage game" onClose={onClose}>
      <p className="mb-4 font-mono text-[13px] text-mute">{game.exe_name}</p>
      <div className="flex flex-col gap-4">
        <div>
          <div className="label">Cover picture</div>
          <div className="flex items-center gap-3">
            <GameCover path={game.cover_path} name={game.display_name} className="aspect-[460/215] w-44 shrink-0 rounded-lg" />
            <div className="flex min-w-0 flex-col items-start gap-1.5">
              <button className="btn-soft" onClick={() => onPickCover(game)}><Icon name="image" size={16} />Choose picture…</button>
              {game.has_custom_cover && <button className="btn-ghost px-2.5 py-1.5 text-[13px]" onClick={() => onClearCover(game)}>Use Steam's artwork again</button>}
              <p className="text-xs text-mute">
                {game.has_custom_cover ? "This is your own picture. Steam will never replace it." : "Steam's artwork is used when it's found. A picture you choose is never replaced."}
              </p>
            </div>
          </div>
        </div>
        <div><label className="label" htmlFor="gn">Display name</label><input id="gn" className="field" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="grid grid-cols-3 gap-3">
          <div><label className="label" htmlFor="gp">Platform</label><input id="gp" className="field" value={platform} onChange={(e) => setPlatform(e.target.value)} /></div>
          <div><label className="label" htmlFor="gg">Genres</label><input id="gg" className="field" placeholder="RPG, Action" value={genres} onChange={(e) => setGenres(e.target.value)} /></div>
          <div><label className="label" htmlFor="gy">Release year</label><input id="gy" inputMode="numeric" className="field" value={year} onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))} /></div>
        </div>
        <div className="flex justify-end"><button className="btn-primary" onClick={save}>Save changes</button></div>
        <div className="border-t border-line pt-4">
          <div className="mb-1 font-medium">Remove from list</div>
          <p className="mb-2 text-[13px] text-mute">
            {neverAgain
              ? "Takes this card off your games and Rewind stops tracking it. You can bring it back from Hidden games in Settings."
              : "Takes this card off your games. Its play time is kept, and the next launch finds the game again."}
          </p>
          <div className="flex items-center justify-between gap-3">
            <label className="flex cursor-pointer items-center gap-2 text-[13px]">
              <SelectBox checked={neverAgain} onChange={setNeverAgain} label="Don't detect it again" />
              <span>Don't detect it again</span>
            </label>
            <button className="btn-soft" onClick={remove}>Remove from list</button>
          </div>
        </div>
        <div className="border-t border-line pt-4">
          <div className="mb-1 font-medium">Delete game data</div>
          <p className="mb-2 text-[13px] text-mute">
            Deletes this game, all of its play time ({game.session_count} {game.session_count === 1 ? "session" : "sessions"}) and its pictures. This can't be undone.
          </p>
          {confirmDel ? (
            <div className="flex gap-2">
              <button className="btn-danger flex-1 px-3 py-1.5 text-[13px]" onClick={doDelete}>Delete everything</button>
              <button className="btn-ghost px-3 py-1.5 text-[13px]" onClick={() => setConfirmDel(false)}>Cancel</button>
            </div>
          ) : (
            <button className="btn-danger" onClick={() => setConfirmDel(true)}><Icon name="trash" size={16} />Delete game data</button>
          )}
        </div>
        {choices.length > 0 && (
          <div className="border-t border-line pt-4">
            <div className="mb-1 font-medium">This is a launcher for another game</div>
            <p className="mb-2 text-[13px] text-mute">Moves all of its sessions into the game you pick, then hides this entry.</p>
            <div className="flex gap-2">
              <select aria-label="Merge into" className="field" value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="">Merge into…</option>{choices.map((o) => <option key={o.exe_name} value={o.exe_name}>{o.display_name} ({o.exe_name})</option>)}
              </select>
              <button className="btn-soft" disabled={!target} onClick={merge}>Merge</button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default function GamesTab() {
  const { toast } = useApp();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>(loadSort);
  const [reversed, setReversed] = useState<boolean>(loadReversed);
  const [res, setRes] = useState<ListRes>({ items: [], all_games: [], ignored_count: 0, total: 0 });
  const [pending, setPending] = useState<PendingGame[] | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [edit, setEdit] = useState<string | null>(null);
  const dq = useDebounced(q, 100);
  const canReorder = sort === "manual" && !dq;

  const load = useCallback(() => {
    return rpc<ListRes>("games_list", { q: dq, status: "active", sort, reverse: reversed })
      .then((r) => {
        setRes(r);
        setLoaded(true);

      })
      .catch((e) => toast(e.message, "error"));
  }, [dq, sort, reversed, toast]);
  const loadPending = useCallback(() => {
    return rpc<{ items: PendingGame[] }>("pending_games_list", {})
      .then((r) => setPending(r.items))
      .catch(() => { /* candidates are optional; never block the games grid */ });
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { void loadPending(); }, [loadPending]);

  useEffect(() => {
    const h = () => void load();
    window.addEventListener("rewind:settings-reload", h);
    return () => window.removeEventListener("rewind:settings-reload", h);
  }, [load]);

  const changeSort = (next: Sort) => {
    setSort(next);
    setReversed(false);
    try { localStorage.setItem(SORT_KEY, next); localStorage.setItem(REVERSE_KEY, "0"); } catch { /* ignore */ }
  };
  const toggleReverse = () => {
    setReversed((r) => {
      try { localStorage.setItem(REVERSE_KEY, r ? "0" : "1"); } catch { /* ignore */ }
      return !r;
    });
  };

  const pickCover = async (g: GameRow) => {
    if (!isTauri()) return toast("Choosing a picture works in the desktop app.", "info");
    const path = await open({ multiple: false, filters: [{ name: "Pictures", extensions: ["png", "jpg", "jpeg", "webp", "gif", "bmp"] }], title: `Choose a picture for ${g.display_name}` });
    if (!path || Array.isArray(path)) return;
    try {
      await rpc("game_set_cover", { exe_name: g.exe_name, path });
      toast("Picture updated. Steam won't replace it.", "success");
      await load();
    } catch (e) { toast((e as Error).message, "error"); }
  };
  const clearCover = async (g: GameRow) => {
    try {
      await rpc("game_clear_cover", { exe_name: g.exe_name });
      toast("Using Steam's artwork again", "success");
      await load();
    } catch (e) { toast((e as Error).message, "error"); }
  };

  const refreshGame = async (g: GameRow) => {
    try {
      await rpc("game_refresh", { exe_name: g.exe_name });
      toast("Cover refreshed", "success");
      await load();
    } catch (e) { toast((e as Error).message, "error"); }
  };

  const decide = async (g: PendingGame, decision: "track" | "ignore") => {
    try {
      await rpc("pending_game_decide", { exe_name: g.exe_name, decision });
      toast(
        decision === "track"
          ? `Now tracking ${g.display_name}. If it's running, its session starts right away.`
          : `Marked ${g.display_name} as not a game. It won't be proposed again.`,
        "success");
      setPending((cur) => (cur ?? []).filter((x) => x.exe_name !== g.exe_name));
      if (decision === "track") void load();
    } catch (e) { toast((e as Error).message, "error"); }
  };

  const drag = useDragReorder({
    enabled: canReorder,
    items: res.items,
    idOf: (g) => g.exe_name,
    onCommit: async (ids) => {
      try { await rpc("games_reorder", { ids }); await load(); }
      catch (e) { toast((e as Error).message, "error"); }
    },
  });
  const ghostGame = drag.dragId ? res.items.find((g) => g.exe_name === drag.dragId) : null;

  const pager = useRowPagination({
    count: drag.shown.length,
    rows: ROWS_PER_PAGE,
    resetKey: JSON.stringify([q, sort, reversed]),
    filtered: !!q,
    storeKey: "games",
  });

  return (
    <div ref={pager.rootRef}>
      <PageHeader title="Games" />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="field w-60" placeholder="Search games" aria-label="Search games" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="ml-auto flex items-center gap-2">
          <SortMenu value={sort} options={SORT_OPTIONS} onChange={changeSort} reversed={reversed} onReverse={toggleReverse} />
        </div>
      </div>



      {sort === "manual" && (
        <p className="mb-3 text-[13px] text-mute" role="status">
          {dq ? "Clear the search to drag games into your own order." : "Drag cards to arrange your games. Your order is saved automatically, and newly found games join at the top."}
        </p>
      )}

      {pending && pending.length > 0 && (
        <section className="mb-5">
          <div className="mb-2 flex items-baseline justify-between gap-3">
            <h2 className="text-[15px] font-semibold">Possible games detected</h2>
            <span className="text-xs text-mute">You only get asked about each one once</span>
          </div>
          <p className="mb-2 text-[13px] text-mute">
            These look like games but aren't in a game library, so Rewind won't track them on its own. Say track or forget each one.
          </p>
          <ul className="panel flex flex-col overflow-hidden">
            {pending.map((g) => (
              <li key={g.exe_name} className="flex items-center justify-between gap-3 border-b border-line px-3 py-2.5 last:border-b-0">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-medium">{g.display_name}</span>
                    {g.running && (
                      <span className="shrink-0 rounded-full bg-raised px-2 py-0.5 text-[11px] font-medium text-game">Running</span>
                    )}
                  </div>
                  <div className="truncate font-mono text-xs text-mute">
                    {g.exe_name}{g.hint ? ` · ${g.hint}` : ""}
                  </div>
                </div>
                <div className="flex shrink-0 gap-2">
                  <button className="btn-primary px-3 py-1.5 text-[13px]" onClick={() => decide(g, "track")}>
                    <Icon name="check" size={14} />Track
                  </button>
                  <button className="btn-ghost px-3 py-1.5 text-[13px]" onClick={() => decide(g, "ignore")}>
                    <Icon name="eyeOff" size={14} />Not a game
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {loaded && res.items.length === 0 ? (
        <EmptyState title="No games here yet" hint="Rewind finds games on its own. Launch one and it will show up within about 15 seconds. Games installed under Steam, Epic, GOG and similar folders are recognised automatically; for any other game, Rewind will ask you to track it once." />
      ) : (
        <div ref={pager.setGridEl} className={`grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-4 pb-6 ${canReorder ? "select-none" : ""}`}>
          {drag.shown.slice(pager.start, pager.end).map((g) => (
            <article key={g.exe_name} {...drag.cardProps(g.exe_name)}
              style={canReorder ? { touchAction: "none" } : undefined}
              className={`group panel relative flex flex-col overflow-hidden transition duration-200 ${g.is_ignored ? "opacity-60" : ""} ${
                drag.dragging ? "" : "motion-safe:hover:z-10 motion-safe:hover:scale-[1.03] hover:shadow-xl"} ${
                canReorder ? (drag.dragging ? "cursor-grabbing" : "cursor-grab") : ""} ${drag.dragId === g.exe_name ? "opacity-40 ring-2 ring-brand" : ""}`}>
              <div className="relative overflow-hidden">
                <GameCover path={g.cover_path} name={g.display_name} className={`aspect-[460/215] w-full transition-transform duration-300 ${drag.dragging ? "" : "motion-safe:group-hover:scale-105"}`} />
                {g.has_custom_cover && (
                  <span className="absolute bottom-2 left-2 rounded-full bg-black/70 px-2 py-0.5 text-xs font-medium text-white">Your picture</span>
                )}
                <div className="absolute top-2 right-2 flex gap-2">
                  <button aria-label={`Refresh cover for ${g.display_name}`} title="Refresh cover"
                    onClick={(e) => { if (e.detail > 0) e.currentTarget.blur(); void refreshGame(g); }}
                    className="flex h-7 w-7 items-center justify-center rounded-full bg-black/70 text-white opacity-0 transition motion-safe:hover:scale-110 hover:bg-black/85 focus-visible:opacity-100 group-hover:opacity-100">
                    <Icon name="refresh" size={14} strokeWidth={2} />
                  </button>
                  <button aria-label={`Change picture for ${g.display_name}`} title="Change picture"
                    onClick={(e) => { if (e.detail > 0) e.currentTarget.blur(); void pickCover(g); }}
                    className="flex h-7 w-7 items-center justify-center rounded-full bg-black/70 text-white opacity-0 transition motion-safe:hover:scale-110 hover:bg-black/85 focus-visible:opacity-100 group-hover:opacity-100">
                    <Icon name="image" size={14} />
                  </button>
                </div>
              </div>
              <div className="flex flex-1 flex-col gap-3 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-[17px] font-semibold" title={g.display_name}>{g.display_name}</h3>
                    <div className="truncate font-mono text-xs text-mute">{g.exe_name}</div>
                  </div>
                  {g.platform && <span className="shrink-0 rounded-full bg-raised px-2.5 py-0.5 text-xs font-medium">{g.platform}</span>}
                </div>
                <div className="flex items-baseline gap-1.5">
                  <span className="font-display text-[32px] font-bold leading-none text-game">{fmtHours(g.total_seconds)}</span>
                  <span className="text-mute">hours</span>
                </div>
                <div className="flex items-center justify-between text-[13px] text-mute">
                  <span>{g.session_count} sessions · last {fmtDate(g.last_played)}</span>
                  <span>{g.total_seconds ? fmtDuration(g.total_seconds / Math.max(1, g.session_count)) + " avg" : ""}</span>
                </div>
                <button className="btn-soft mt-auto self-start" onClick={() => setEdit(g.exe_name)}>Manage</button>
              </div>
            </article>
          ))}
        </div>
      )}

      {pager.bar}

      {drag.ghost && ghostGame && createPortal(
        <div className="pointer-events-none fixed z-50 w-[190px] -rotate-2 overflow-hidden rounded-xl border-2 border-brand bg-surface shadow-2xl"
          style={{ left: drag.ghost.x - 95, top: drag.ghost.y - 50 }}>
          <GameCover path={ghostGame.cover_path} name={ghostGame.display_name} className="aspect-[460/215] w-full" />
          <div className="truncate px-2.5 py-1.5 text-sm font-semibold">{ghostGame.display_name}</div>
        </div>, document.body)}

      {edit && <ManageModal game={res.items.find((g) => g.exe_name === edit)!} others={res.all_games} onClose={() => setEdit(null)} onSaved={() => void load()} onPickCover={pickCover} onClearCover={clearCover} />}
    </div>
  );
}