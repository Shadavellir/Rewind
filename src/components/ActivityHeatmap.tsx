import { useMemo, useState } from "react";
import type { HeatDay } from "../lib/types";
import { fmtMins, ymd } from "../lib/format";

const SOURCES = [
  { key: "watch", label: "Watching" },
  { key: "games", label: "Games" },
  { key: "discord", label: "Discord" },
  { key: "spotify", label: "Spotify" },
] as const;

const LEVELS = ["--hm-1", "--hm-2", "--hm-3", "--hm-4"];
const level = (mins: number) => (mins < 60 ? 0 : mins < 180 ? 1 : mins < 360 ? 2 : 3);
const CELL = 14;
const GAP = 3;

interface Tip { x: number; y: number; above: boolean; date: Date; day?: HeatDay }

export default function ActivityHeatmap({ data }: { data: HeatDay[] }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const { weeks, months } = useMemo(() => {
    const byDate = new Map(data.map((d) => [d.date, d]));
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const start = new Date(today);
    start.setDate(start.getDate() - 52 * 7 - ((today.getDay() + 6) % 7)); // Monday, 52 weeks back
    const weeks: { date: Date; day?: HeatDay }[][] = [];
    const months: { col: number; label: string }[] = [];
    let lastMonth = -1;
    for (let w = 0; w < 53; w++) {
      const col: { date: Date; day?: HeatDay }[] = [];
      for (let d = 0; d < 7; d++) {
        const date = new Date(start);
        date.setDate(start.getDate() + w * 7 + d);
        if (date > today) break;
        col.push({ date, day: byDate.get(ymd(date)) });
      }
      if (col.length) {
        const m = col[0].date.getMonth();
        if (m !== lastMonth) {
          months.push({ col: w, label: col[0].date.toLocaleDateString(undefined, { month: "short" }) });
          lastMonth = m;
        }
        weeks.push(col);
      }
    }
    return { weeks, months };
  }, [data]);

  const showTip = (e: React.MouseEvent<HTMLDivElement>, date: Date, day?: HeatDay) => {
    const above = e.clientY < window.innerHeight / 2;
    setTip({ x: e.clientX, y: above ? e.clientY - 10 : e.clientY + 10, above, date, day });
  };

  const tipRows = tip?.day ? SOURCES
    .filter((s) => (tip.day![s.key] ?? 0) >= 1)
    .map((s) => ({ label: s.label, mins: tip.day![s.key] }))
    .sort((a, b) => b.mins - a.mins) : [];

  return (
    <div className="relative">
      <div className="overflow-x-auto pb-2">
        <div style={{ width: weeks.length * (CELL + GAP) }}>
          <div className="relative mb-1 h-4 text-xs text-mute">
            {months.map((m) => (
              <span key={m.col} className="absolute" style={{ left: m.col * (CELL + GAP) }}>{m.label}</span>
            ))}
          </div>
          <div className="flex" style={{ gap: GAP }} role="img" aria-label="Activity over the last 52 weeks">
            {weeks.map((col, i) => (
              <div key={i} className="flex flex-col" style={{ gap: GAP }}>
                {col.map(({ date, day }) => {
                  const lvl = day && day.total >= 1 ? level(day.total) : -1;
                  return (
                    <div key={date.toISOString()}
                      className="transition-opacity"
                      style={{ width: CELL, height: CELL, borderRadius: 4, background: lvl >= 0 ? `var(${LEVELS[lvl]})` : "var(--hm-empty)" }}
                      onMouseEnter={(e) => showTip(e, date, day)} onMouseLeave={() => setTip(null)} />
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>

      {tip && (
        <div className="pointer-events-none fixed z-50 min-w-[150px] rounded-xl border border-line bg-surface px-3.5 py-2.5 shadow-2xl"
          style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.above ? "-100%" : "0"})` }}>
          <div className="font-display text-[13px] font-bold text-ink">
            {tip.date.toLocaleDateString(undefined, { month: "short", day: "numeric" })}
          </div>
          {tipRows.length ? (
            <div className="mt-1.5 flex flex-col gap-1">
              {tipRows.map((r) => (
                <div key={r.label} className="flex items-center gap-1.5 text-xs">
                  <span className="h-1 w-1 shrink-0 rounded-full bg-mute" />
                  <span className="text-mute">{fmtMins(r.mins)}</span>
                  <span className="font-semibold text-ink">{r.label}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="mt-1 text-xs text-mute">No activity</div>
          )}
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-mute">
        <span className="inline-flex items-center gap-1.5">Hover a day for its breakdown</span>
        <span className="ml-auto inline-flex items-center gap-1.5">
          Less
          {[0, 1, 2, 3].map((i) => (
            <span key={i} className="h-2.5 w-2.5 rounded-[3px]" style={{ background: `var(${i === 0 ? "--hm-empty" : LEVELS[i - 1]})` }} />
          ))}
          More
        </span>
      </div>
    </div>
  );
}
