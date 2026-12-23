import { useEffect, useState, type Ref } from "react";

type PagerProps = {
  /** 1-based current page. */
  page: number;
  /** Rows per page (the effective number, even when the user picked "fit"). */
  pageSize: number;
  /** Total rows under the current filters. */
  total: number;
  /** Noun for the range line: "titles", "games", "sessions". */
  countLabel: string;
  onPage: (page: number) => void;
  /** "Rows per page" choices, rendered in the select in order. */
  sizes?: { value: string; label: string }[];
  /** The choice the user has picked (e.g. "4" or "fit"). Omit to hide the select. */
  size?: string;
  onSize?: (value: string) => void;
  /** "top" renders the same controls above a list; default "bottom". */
  variant?: "top" | "bottom";
  /** Lets the owner focus the jump-to-page input (Ctrl+G). */
  goToRef?: Ref<HTMLInputElement>;
};

export default function Pager({
  page,
  pageSize,
  total,
  countLabel,
  onPage,
  sizes,
  size,
  onSize,
  variant = "bottom",
  goToRef,
}: PagerProps) {
  const last = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));
  const cur = Math.min(Math.max(1, page), last);
  const from = total === 0 ? 0 : (cur - 1) * pageSize + 1;
  const to = Math.min(total, cur * pageSize);

  const [goto, setGoto] = useState("");
  useEffect(() => { setGoto(""); }, [cur, last]);

  const strip = (() => {
    if (last <= 7) return Array.from({ length: last }, (_, i) => i + 1);
    const out: (number | "…")[] = [1];
    const lo = Math.max(2, cur - 2);
    const hi = Math.min(last - 1, cur + 2);
    if (lo > 2) out.push("…");
    for (let i = lo; i <= hi; i++) out.push(i);
    if (hi < last - 1) out.push("…");
    out.push(last);
    return out;
  })();

  const renderArrow = (
    title: string,
    glyph: React.ReactNode,
    disabled: boolean,
    onClick: () => void,
    key: string,
  ) => (
    <button key={key} type="button" aria-label={title} title={title} disabled={disabled} onClick={onClick}
      className={`flex h-8 w-8 items-center justify-center rounded-lg text-mute transition motion-safe:hover:scale-105 hover:bg-raised/70 hover:text-ink disabled:cursor-not-allowed disabled:opacity-35 disabled:hover:bg-transparent disabled:hover:text-mute`}>
      {glyph}
    </button>
  );

  const renderChevron = (d: string, key: string) => (
    <svg key={key} width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
  );

  const submitGoto = () => {
    const n = Math.round(Number(goto));
    if (!Number.isFinite(n) || n < 1) return;
    onPage(Math.min(last, n));
    setGoto("");
  };

  return (
    <div className={`flex flex-wrap items-center gap-x-4 gap-y-2 px-1 ${variant === "top" ? "mb-3" : "mt-4"}`} aria-label="Pagination">
      {last > 1 && (
        <nav className="flex items-center gap-1" aria-label="Pages">
          {renderArrow("First page",
            <span className="flex text-mute">{renderChevron("M15 18l-6-6 6-6", "a")}{renderChevron("M7 18l-6-6 6-6", "b")}</span>,
            cur === 1, () => onPage(1), "first")}          {renderArrow("Previous page", renderChevron("M15 18l-6-6 6-6", "p"), cur === 1, () => onPage(cur - 1), "prev")}
          {strip.map((n, i) =>
            n === "…" ? (
              <span key={`e${i}`} className="w-5 text-center text-[13px] text-mute">…</span>
            ) : (
              <button key={n} type="button" aria-label={`Page ${n}`} aria-current={n === cur ? "page" : undefined} disabled={n === cur}
                onClick={() => onPage(n)}
                className={`h-8 min-w-8 px-1.5 text-center text-[13px] font-medium tabular-nums transition motion-safe:hover:scale-105 ${n === cur ? "bg-brand text-white dark:text-[#111113]" : "text-mute hover:bg-raised/70 hover:text-ink"}`}>
                {n}
              </button>
            )
          )}
          {renderArrow("Next page", renderChevron("M9 6l6 6-6 6", "n"), cur === last, () => onPage(cur + 1), "next")}
          {renderArrow("Last page",
            <span className="flex text-mute">{renderChevron("M9 6l6 6-6 6", "a")}{renderChevron("M17 6l6 6-6 6", "b")}</span>,
            cur === last, () => onPage(last), "last")}
        </nav>
      )}

      <span className="text-[13px] tabular-nums text-mute" role="status">
        {total === 0 ? "0" : `${from}–${to} of ${total.toLocaleString()} ${countLabel}`}
      </span>

      {sizes && onSize && (
        <label className="flex items-center gap-1.5 text-[13px] text-mute">
          <span>Per page</span>
          <select aria-label="Rows per page" className="field !w-24" value={size ?? ""} onChange={(e) => onSize(e.target.value)}>
            {sizes.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
      )}

      {last > 1 && (
        <label className="ml-auto flex items-center gap-1.5 text-[13px] text-mute">
          <span>Go to</span>
          <input ref={goToRef} type="number" min={1} max={last} value={goto} inputMode="numeric" aria-label="Go to page"
            onChange={(e) => setGoto(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") submitGoto(); }}
            onBlur={submitGoto}
            className="field !w-16 !w-16 text-center tabular-nums" />
        </label>
      )}
    </div>
  );
}