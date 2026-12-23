import { useEffect, useRef, useState, type ReactNode } from "react";
import { invoke } from "@tauri-apps/api/core";
import { isTauri } from "../lib/rpc";
import type { WatchItem } from "../lib/types";

/* ---------- Icons (24px stroke set) ---------- */
const PATHS: Record<string, string> = {
  home: "M3 11.5 12 4l9 7.5M5.5 10v9.5h13V10",
  film: "M4 5h16v14H4zM8 5v14M16 5v14M4 9.5h4M16 9.5h4M4 14.5h4M16 14.5h4",
  gamepad: "M7 8h10a4 4 0 0 1 4 4.2l-.6 4.2a2.2 2.2 0 0 1-3.9 1L15 15H9l-1.5 2.4a2.2 2.2 0 0 1-3.9-1L3 12.2A4 4 0 0 1 7 8zM8.5 10.5v3M7 12h3M16 11.5h.01M18 13h.01",
  wave: "M3 12h2M7 8v8M11 5v14M15 8.5v7M19 10.5v3M21.5 12H21",
  list: "M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01",
  gear: "M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM19.4 13.5a7.7 7.7 0 0 0 0-3l2-1.5-2-3.4-2.4 1a7.4 7.4 0 0 0-2.6-1.5L14 3.5h-4l-.4 2.6A7.4 7.4 0 0 0 7 7.6l-2.4-1-2 3.4 2 1.5a7.7 7.7 0 0 0 0 3l-2 1.5 2 3.4 2.4-1a7.4 7.4 0 0 0 2.6 1.5l.4 2.6h4l.4-2.6a7.4 7.4 0 0 0 2.6-1.5l2.4 1 2-3.4z",
  plus: "M12 5v14M5 12h14",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  x: "M6 6l12 12M18 6 6 18",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 12h10l1-12M9 7V4.5h6V7",
  edit: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
  check: "M5 12.5l4.5 4.5L19 7.5",
  rewind: "M11 6 4 12l7 6zM20 6l-7 6 7 6z",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  download: "M12 4v11M7.5 11 12 15.5 16.5 11M5 20h14",
  upload: "M12 16V5M7.5 9 12 4.5 16.5 9M5 20h14",
  star: "M12 4l2.4 5 5.4.7-4 3.8 1 5.4L12 16.3 7.2 18.9l1-5.4-4-3.8 5.4-.7z",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6",
  spark: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z",
  select: "M4 4h16v16H4zM8 12.5l3 3 5-6",
  sort: "M4 6h16M4 12h11M4 18h6",
  wifiOff: "M12 20h.01M8.5 16.429a5 5 0 0 1 7 0M5 12.859a10 10 0 0 1 5.17-2.69M19 12.859a10 10 0 0 0-2.007-1.523M2 8.82a15 15 0 0 1 4.177-2.643M22 8.82a15 15 0 0 0-11.288-3.764M2 2l20 20",
  external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  play: "M7 5v14l12-7z",
  arrowUp: "M12 19V5M6 11l6-6 6 6",
  arrowDown: "M12 5v14M6 13l6 6 6-6",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M9 9.5h.01",
  eyeOff: "M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24M2 2l20 20",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8h.01M12 11.5V16",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8v4l2.5 1.5",
};

export function Icon({ name, size = 18, className = "", strokeWidth = 1.8 }: { name: keyof typeof PATHS | string; size?: number; className?: string; strokeWidth?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth}
      strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <path d={PATHS[name] ?? ""} />
    </svg>
  );
}

/* ---------- Toggle ---------- */
export function Toggle({ checked, onChange, disabled, label }: {
  checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string;
}) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full transition motion-safe:hover:scale-105 disabled:cursor-not-allowed disabled:opacity-40 ${
        checked ? "bg-brand" : "bg-line"}`}>
      <span className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white dark:bg-surface shadow transition-transform ${
        checked ? "translate-x-5" : ""}`} />
    </button>
  );
}

/* ---------- Segmented control ---------- */
export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg bg-raised p-0.5">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors ${
            value === o.value ? "bg-surface text-ink shadow-sm" : "text-mute hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------- Modal ---------- */
export function Modal({ title, onClose, children, width = "max-w-lg" }: {
  title: string; onClose: () => void; children: ReactNode; width?: string;
}) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/55 p-6" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.stopPropagation()}
        className={`flex max-h-full w-full ${width} flex-col rounded-2xl border border-line bg-surface shadow-2xl`}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button className="btn-ghost -mr-2 px-2 py-1.5" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
        </div>
        <div className="overflow-auto p-5">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmModal({ title, message, confirmText = "Delete", isDanger = true, onConfirm, onClose }: {
  title: string; message: string; confirmText?: string; isDanger?: boolean; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Modal title={title} onClose={onClose} width="max-w-md">
      <div className="flex flex-col gap-5">
        <p className="text-[15px] text-ink">{message}</p>
        <div className="flex justify-end gap-2.5">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className={isDanger ? "btn-danger" : "btn-primary"} onClick={() => { onConfirm(); onClose(); }}>
            {confirmText}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/* ---------- Poster (loads the locally cached file through the Rust host) ---------- */
const posterCache = new Map<string, string>();

export function Poster({ item, className = "" }: { item: Pick<WatchItem, "id" | "title" | "poster_url" | "local_poster_path">; className?: string }) {
  const key = item.local_poster_path || item.poster_url || item.id;
  const [src, setSrc] = useState<string | null>(posterCache.get(key) ?? null);
  useEffect(() => {
    let alive = true;
    const cached = posterCache.get(key);
    if (cached) { setSrc(cached); return; }
    const fallback = () => alive && setSrc(item.poster_url);
    if (item.local_poster_path && isTauri()) {
      invoke<string>("read_poster", { path: item.local_poster_path })
        .then((uri) => { posterCache.set(key, uri); if (alive) setSrc(uri); })
        .catch(fallback);
    } else fallback();
    return () => { alive = false; };
  }, [key, item.local_poster_path, item.poster_url]);

  if (!src) {
    const initials = item.title.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
    return (
      <div className={`flex items-center justify-center bg-raised font-display text-2xl font-semibold text-mute ${className}`}>
        {initials}
      </div>
    );
  }
  return <img src={src} alt={`${item.title} poster`} loading="lazy" draggable={false} className={`object-cover ${className}`} />;
}

/* ---------- Game cover (cached Steam header, loaded through the Rust host) ---------- */
export function GameCover({ path, name, className = "" }: { path: string | null; name: string; className?: string }) {
  const [src, setSrc] = useState<string | null>(path && path.startsWith("data:") ? path : path ? posterCache.get(path) ?? null : null);
  useEffect(() => {
    let alive = true;
    if (!path) { setSrc(null); return; }
    if (path.startsWith("data:")) { setSrc(path); return; }
    const cached = posterCache.get(path);
    if (cached) { setSrc(cached); return; }
    if (!isTauri()) { setSrc(null); return; }
    invoke<string>("read_poster", { path })
      .then((uri) => { posterCache.set(path, uri); if (alive) setSrc(uri); })
      .catch(() => alive && setSrc(null));
    return () => { alive = false; };
  }, [path]);
  if (!src) {
    const initials = name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
    return (
      <div className={`flex items-center justify-center bg-gradient-to-br from-raised to-line/60 font-display text-3xl font-semibold text-mute/80 ${className}`}>
        {initials}
      </div>
    );
  }
  return <img src={src} alt={`${name} cover`} loading="lazy" draggable={false} className={`object-cover ${className}`} />;
}

/* ---------- Selection checkbox ---------- */
export function SelectBox({ checked, onChange, label, overlay = false, disabled = false }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; overlay?: boolean; disabled?: boolean;
}) {
  return (
    <button type="button" role="checkbox" aria-checked={checked} aria-label={label} disabled={disabled}
      onClick={(e) => { e.stopPropagation(); onChange(!checked); }}
      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 transition motion-safe:hover:scale-110 disabled:opacity-30 ${
        checked ? "border-brand bg-brand text-white dark:text-[#111113]"
          : overlay ? "border-white/90 bg-black/45 text-transparent" : "border-mute/60 bg-surface text-transparent hover:border-brand"}`}>
      <Icon name="check" size={14} />
    </button>
  );
}

/* ---------- Airing badge ---------- */
export function AiringBadge({ item, className = "" }: { item: Pick<WatchItem, "airing" | "latest_aired">; className?: string }) {
  if (!item.airing) return null;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full bg-good px-2 py-0.5 text-xs font-semibold text-white dark:text-[#111113] ${className}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-white dark:bg-[#111113]" />
      <span className="leading-none">{item.latest_aired === 0 ? "Upcoming" : "Airing"}</span>
    </span>
  );
}

/* ---------- Small helpers ---------- */
export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-line px-6 py-14 text-center">
      <div className="font-display text-lg font-semibold">{title}</div>
      {hint && <p className="max-w-sm text-mute">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-lg font-semibold">{children}</h2>
      {aside}
    </div>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-[28px] font-bold leading-none">{title}</h1>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function useInterval(fn: () => void, ms: number | null) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    if (ms == null) return;
    const id = setInterval(() => saved.current(), ms);
    return () => clearInterval(id);
  }, [ms]);
}

export function Select({ value, onChange, children, label, className = "" }: {
  value: string; onChange: (v: string) => void; children: ReactNode; label: string; className?: string;
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={`field w-auto ${className}`}>
      {children}
    </select>
  );
}

/* ---------- Sort menu (like Spotify's: pick a sort, plus a reverse toggle) ---------- */
export interface SortOption<T extends string> {
  value: T;
  label: string;
  /** [normal, reversed] wording for the direction button, e.g. ["A → Z", "Z → A"]. Omit for custom order. */
  hints?: [string, string];
}

export function SortMenu<T extends string>({ value, options, onChange, reversed, onReverse }: {
  value: T; options: SortOption<T>[]; onChange: (v: T) => void; reversed: boolean; onReverse: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);
  const current = options.find((o) => o.value === value) ?? options[0];
  return (
    <div ref={box} className="relative flex items-center gap-1.5">
      {current.hints && (
        <button className="btn-soft rounded-full px-3 py-2 text-[13px]" onClick={onReverse} aria-label={`Order: ${current.hints[reversed ? 1 : 0]}. Click to reverse.`} title="Reverse the order">
          <Icon name={reversed ? "arrowUp" : "arrowDown"} size={15} />{current.hints[reversed ? 1 : 0]}
        </button>
      )}
      <button className="btn-soft rounded-full px-3.5 py-2 font-semibold" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Icon name="sort" size={16} />{current.label}
      </button>
      {open && (
        <div role="menu" aria-label="Sort by" className="absolute right-0 top-full z-30 mt-2 w-60 rounded-xl border border-line bg-surface p-1.5 shadow-2xl">
          <div className="px-3 pb-1 pt-2 text-xs font-semibold text-mute">Sort by</div>
          {options.map((o) => {
            const active = o.value === value;
            return (
              <button key={o.value} role="menuitemradio" aria-checked={active} onClick={() => { onChange(o.value); setOpen(false); }}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left font-medium transition-colors hover:bg-raised ${active ? "text-brand" : ""}`}>
                {o.label}{active && <Icon name="check" size={16} />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
