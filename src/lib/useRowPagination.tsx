import { useEffect, useLayoutEffect, useRef, useState } from "react";

const savedPages: Record<string, number> = {}; // survives switching tabs

interface Options {
  count: number;      // total matching items
  rows: number;       // rows per page
  resetKey: string;   // go back to page 1 when this changes
  filtered: boolean;  // a filtered page isn't worth remembering
  storeKey: string;   // one remembered page per tab; also the noun in the summary
}

export function useRowPagination({ count, rows, resetKey, filtered, storeKey }: Options) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [gridEl, setGridEl] = useState<HTMLDivElement | null>(null);
  const [page, setPage] = useState(savedPages[storeKey] ?? 1);
  const [columns, setColumns] = useState(0);
  const [jump, setJump] = useState(String(page));

  const perPage = columns * rows;
  const totalPages = perPage ? Math.max(1, Math.ceil(count / perPage)) : 1;
  const safePage = perPage ? Math.min(page, totalPages) : page;
  const start = (safePage - 1) * perPage;
  const end = start + perPage;

  const layout = useRef({ page: safePage, columns });
  layout.current = { page: safePage, columns };
  const anchorRef = useRef<number | null>(null);

  // Count grid columns, and keep the first visible card on screen when the count changes
  useLayoutEffect(() => {
    if (!gridEl) return;
    let timer: number | undefined;
    const measure = () => {
      const next = getComputedStyle(gridEl).gridTemplateColumns.split(" ").filter(Boolean).length;
      const { page: current, columns: prev } = layout.current;
      if (!next || next === prev) return;
      if (prev) {
        const visible = Math.max(0, Array.from(gridEl.children).findIndex((c) => c.getBoundingClientRect().bottom > 150));
        const anchor = (current - 1) * prev * rows + visible;
        anchorRef.current = visible > 0 ? anchor % (next * rows) : null;
        setPage(Math.floor(anchor / (next * rows)) + 1);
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
  }, [gridEl, rows]);

  useLayoutEffect(() => {
    if (anchorRef.current == null) return;
    gridEl?.children[anchorRef.current]?.scrollIntoView({ block: "nearest" });
    anchorRef.current = null;
  }, [columns, gridEl]);

  const prevKey = useRef(resetKey);
  useEffect(() => {
    if (prevKey.current === resetKey) return;
    prevKey.current = resetKey;
    setPage(1);
  }, [resetKey]);

  // Step back if the last page empties (count is 0 while still loading)
  useEffect(() => {
    if (perPage && count && page > totalPages) setPage(totalPages);
  }, [count, perPage, page, totalPages]);

  useEffect(() => { savedPages[storeKey] = filtered ? 1 : page; }, [page, filtered, storeKey]);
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

  const btn = "btn-ghost px-3 py-1.5 disabled:opacity-40";
  const bar = perPage > 0 && count > 0 && (
    <nav className="flex flex-col items-center gap-2 pb-4" aria-label={`${storeKey} pages`}>
      {totalPages > 1 && (
        <div className="flex items-center gap-1">
          <button className={btn} aria-label="First page" disabled={safePage === 1} onClick={() => goTo(1)}>«</button>
          <button className={btn} aria-label="Previous page" disabled={safePage === 1} onClick={() => goTo(safePage - 1)}>‹</button>
          <input className="field w-14 px-2 py-1.5 text-center text-[13px]" aria-label="Go to page" inputMode="numeric" value={jump}
            onChange={(e) => setJump(e.target.value.replace(/\D/g, ""))}
            onKeyDown={(e) => { if (e.key === "Enter") submitJump(); }}
            onBlur={submitJump} />
          <span className="mr-1 text-[13px] text-mute">/ {totalPages}</span>
          <button className={btn} aria-label="Next page" disabled={safePage === totalPages} onClick={() => goTo(safePage + 1)}>›</button>
          <button className={btn} aria-label="Last page" disabled={safePage === totalPages} onClick={() => goTo(totalPages)}>»</button>
        </div>
      )}
      <div className="text-[13px] text-mute">
        {totalPages > 1 ? `${start + 1}–${Math.min(end, count)} of ${count} ${storeKey}` : `${count} ${count === 1 ? storeKey.replace(/s$/, "") : storeKey}`}
      </div>
    </nav>
  );

  return { rootRef, setGridEl, start, end, bar };
}
