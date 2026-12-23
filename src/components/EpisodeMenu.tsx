import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { episodeCap } from "../lib/format";
import type { AdjustResult, WatchItem } from "../lib/types";

const W = 236;

/** "⋯" button that opens a small popup with -100 / -10 / -1 and +1 / +10 / +100. */
export default function EpisodeMenu({ item, onAdjusted }: { item: WatchItem; onAdjusted: (r: AdjustResult) => void }) {
  const { toast } = useApp();
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const total = item.total_episodes;

  // Portal + fixed position so the popup is never clipped by the card.
  useLayoutEffect(() => {
    if (!open || !btn.current) { setPos(null); return; }
    const r = btn.current.getBoundingClientRect();
    const h = menu.current?.offsetHeight ?? 170;
    let top = r.bottom + 6;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
    const left = Math.min(Math.max(8, r.right - W), window.innerWidth - W - 8);
    setPos({ left, top });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const down = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!menu.current?.contains(t) && !btn.current?.contains(t)) close();
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && (close(), btn.current?.focus());
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [open]);

  const adjust = async (delta: number) => {
    setBusy(true);
    try {
      const r = await rpc<AdjustResult>("watchlist_adjust", { id: item.id, delta });
      onAdjusted(r);
      if (r.completed) setOpen(false);
    } catch (e) {
      toast((e as Error).message, "error");
    }
    setBusy(false);
  };

  const cap = episodeCap(item);
  const canSub = item.progress > 0;
  const canAdd = cap == null || item.progress < cap;
  const Btn = ({ d }: { d: number }) => (
    <button
      disabled={busy || (d < 0 ? !canSub : !canAdd)}
      onClick={() => adjust(d)}
      className="btn-soft flex-1 px-0 py-1.5 font-display text-[15px] font-semibold"
      aria-label={`${d > 0 ? "Add" : "Subtract"} ${Math.abs(d)} episode${Math.abs(d) === 1 ? "" : "s"}`}
    >
      {d > 0 ? `+${d}` : `−${Math.abs(d)}`}
    </button>
  );

  return (
    <>
      <button ref={btn} className="btn-soft shrink-0 px-2 py-1.5" aria-haspopup="dialog" aria-expanded={open}
        aria-label={`More episode options for ${item.title}`} onClick={() => setOpen((o) => !o)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
        </svg>
      </button>
      {open && createPortal(
        <div ref={menu} role="dialog" aria-label="Change episode count"
          style={{ position: "fixed", left: pos?.left ?? 0, top: pos?.top ?? 0, width: W, visibility: pos ? "visible" : "hidden" }}
          className="z-50 rounded-xl border border-line bg-surface p-3 shadow-2xl">
          <div className="mb-2.5 text-[13px] text-mute">
            Episode <span className="font-semibold text-ink">{item.progress}</span>{total ? ` of ${total}` : ""}{item.airing && item.latest_aired ? ` · ${item.latest_aired} aired` : ""}
          </div>
          <div className="mb-1 text-xs font-medium text-mute">Subtract</div>
          <div className="mb-2.5 flex gap-1.5"><Btn d={-1} /><Btn d={-10} /><Btn d={-100} /></div>
          <div className="mb-1 text-xs font-medium text-mute">Add</div>
          <div className="flex gap-1.5"><Btn d={1} /><Btn d={10} /><Btn d={100} /></div>
        </div>,
        document.body,
      )}
    </>
  );
}
