import { useEffect, useRef, useState } from "react";
import type { TabId } from "../lib/context";
import type { ServiceInfo, Status } from "../lib/types";
import { fmtMins } from "../lib/format";
import { Icon } from "./ui";

const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: "home", label: "Home", icon: "home" },
  { id: "watchlist", label: "Watchlist", icon: "film" },
  { id: "games", label: "Games", icon: "gamepad" },
  { id: "social", label: "Discord & Spotify", icon: "wave" },
  { id: "sessions", label: "Sessions Log", icon: "list" },
  { id: "settings", label: "Settings", icon: "gear" },
];

const DOT: Record<ServiceInfo["kind"], string> = {
  game: "bg-game", call: "bg-call", music: "bg-music", client: "bg-call/50",
};

const serviceSub = (s: ServiceInfo) => (s.mins != null ? `${s.detail} · ${fmtMins(s.mins)}` : s.detail);

interface Line { title: string; sub?: string; dot: string }

function liveLine(s: Status | null): Line {
  if (!s) return { title: "Starting…", dot: "bg-mute" };
  if (s.paused_until) return { title: "Paused", sub: `${fmtMins(s.paused_mins)} left`, dot: "bg-music" };
  const n = s.services?.length ?? 0;
  if (n === 0) return s.afk ? { title: "Away from keyboard", dot: "bg-music" } : { title: "Waiting for activity", dot: "bg-mute" };
  if (n === 1) return { title: s.services[0].label, sub: serviceSub(s.services[0]), dot: "bg-good" };
  return { title: "Tracking Active", sub: `${n} background services`, dot: "bg-good" };
}

export default function Sidebar({ tab, onTab, status, pinned, floating, onLogo }: {
  tab: TabId; onTab: (t: TabId) => void; status: Status | null;
  pinned: boolean; floating: boolean; onLogo: () => void;
}) {
  const expanded = pinned || floating;
  const live = liveLine(status);
  const services = status?.paused_until ? [] : status?.services ?? [];
  const clickable = services.length > 0;
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  // Close the list when nothing is tracked any more, on outside click, or on Esc.
  useEffect(() => { if (!clickable) setOpen(false); }, [clickable]);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);

  const body = (
    <>
      <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${live.dot}`} />
      <span className="min-w-0 flex-1 text-left">
        <span className="block truncate text-[13px] font-semibold" title={live.title}>{live.title}</span>
        {live.sub && <span className="block truncate text-xs text-mute">{live.sub}</span>}
      </span>
      {clickable && (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
          className={`mt-1 shrink-0 text-mute transition-transform ${open ? "" : "rotate-180"}`} aria-hidden="true"><path d="M6 15l6-6 6 6" /></svg>
      )}
    </>
  );

  return (
    <aside data-expanded={expanded ? "" : undefined} data-collapsed={expanded ? undefined : ""}
      data-floating={floating ? "" : undefined}
      className={`sidebar-panel h-full shrink-0 overflow-hidden fixed inset-y-0 z-40 w-[228px] ${
        expanded ? "translate-x-0" : "-translate-x-full"
      }`}>
      <div className="flex h-full w-[228px] flex-col border-r border-line bg-surface px-3 py-4">
      <button type="button" onClick={onLogo}
        title={floating ? "Pin the sidebar" : "Hide the sidebar"}
        aria-label={floating ? "Pin the sidebar" : "Hide the sidebar"}
        className="mb-6 flex items-center gap-2.5 rounded-lg px-2 transition-opacity motion-safe:hover:opacity-70">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-ink text-surface">
          <Icon name="rewind" size={20} strokeWidth={2.4} className={floating ? "-scale-x-100" : undefined} />
        </span>
        <span className="font-display text-[22px] font-bold tracking-tight">Rewind</span>
      </button>
      <nav className="flex flex-1 flex-col gap-0.5" aria-label="Main">
        {TABS.map((t) => (
          <button key={t.id} onClick={() => onTab(t.id)} aria-current={tab === t.id ? "page" : undefined}
            className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-left font-medium transition motion-safe:hover:scale-[1.03] ${
              tab === t.id ? "bg-raised text-ink" : "text-mute hover:bg-raised/60 hover:text-ink"}`}>
            <Icon name={t.icon} className={tab === t.id ? "text-brand" : ""} />
            {t.label}
          </button>
        ))}
      </nav>

      <div ref={box} className="relative mt-3">
        {open && clickable && (
          <div role="dialog" aria-label="Active services"
            className="absolute bottom-full left-0 z-30 mb-2 w-full rounded-xl border border-line bg-surface p-3 shadow-2xl">
            <div className="mb-2 flex items-baseline justify-between px-1">
              <span className="font-display text-[15px] font-semibold">Active services</span>
              <span className="text-xs text-mute">{services.length} running</span>
            </div>
            <ul className="flex flex-col gap-1">
              {services.map((s) => (
                <li key={s.id} className="flex items-start gap-2.5 rounded-lg bg-raised/60 px-2.5 py-2">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${DOT[s.kind]}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-semibold" title={s.label}>{s.kind === "music" ? `♪ ${s.label}` : s.label}</span>
                    <span className="block truncate text-xs text-mute" title={serviceSub(s)}>{serviceSub(s)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {clickable ? (
          <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog"
            className="flex w-full items-start gap-2 rounded-lg bg-raised px-3 py-2.5 transition-colors hover:bg-line/70">{body}</button>
        ) : (
          <div className="flex items-start gap-2 rounded-lg bg-raised px-3 py-2.5" role="status" aria-live="polite">{body}</div>
        )}
        {status?.warning && <p className="mt-1.5 px-1 text-xs text-music">{status.warning}</p>}
      </div>
      </div>
    </aside>
  );
}