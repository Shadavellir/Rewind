import { useEffect, useRef, useState } from "react";

/**
 * Drag-to-reorder for a grid of cards, using pointer events.
 * (The window has native drag-and-drop switched on for file imports, and a browser's own
 *  "drag this image" action would cancel a pointer drag, so images are made non-draggable too.)
 */
export function useDragReorder<T>(opts: {
  enabled: boolean;
  items: T[];
  idOf: (item: T) => string;
  onCommit: (ids: string[]) => Promise<void>;
}) {
  const { enabled, items, idOf, onCommit } = opts;
  const [armed, setArmed] = useState<{ id: string; x: number; y: number } | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const [ghost, setGhost] = useState<{ x: number; y: number } | null>(null);
  const [order, setOrder] = useState<string[] | null>(null);
  const orderRef = useRef<string[] | null>(null);
  const suppressClickUntil = useRef(0);
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const idOfRef = useRef(idOf);
  idOfRef.current = idOf;
  const commitRef = useRef(onCommit);
  commitRef.current = onCommit;
  const setOrderBoth = (o: string[] | null) => { orderRef.current = o; setOrder(o); };

  const onPointerDown = (e: React.PointerEvent, id: string) => {
    if (!enabled || e.button !== 0) return;
    if ((e.target as HTMLElement).closest("button, select, input, a, textarea")) return;
    setArmed({ id, x: e.clientX, y: e.clientY });
  };

  useEffect(() => {
    if (!armed) return;
    let active = false;
    let lastY = armed.y;
    let scroller: ReturnType<typeof setInterval> | undefined;

    const move = (e: PointerEvent) => {
      lastY = e.clientY;
      if (!active) {
        if (Math.hypot(e.clientX - armed.x, e.clientY - armed.y) < 8) return;   // a click, not a drag
        active = true;
        setDragId(armed.id);
        setOrderBoth(itemsRef.current.map((i) => idOfRef.current(i)));
        scroller = setInterval(() => {      // scroll while a card is held near the top or bottom edge
          const main = document.querySelector("main");
          if (!main) return;
          const r = main.getBoundingClientRect();
          if (lastY < r.top + 90) main.scrollBy(0, -14);
          else if (lastY > r.bottom - 90) main.scrollBy(0, 14);
        }, 16);
      }
      setGhost({ x: e.clientX, y: e.clientY });
      const over = (document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-card-id]") as HTMLElement | null)?.dataset.cardId;
      const cur = orderRef.current;
      if (over && over !== armed.id && cur) {
        const from = cur.indexOf(armed.id);
        const to = cur.indexOf(over);
        if (from >= 0 && to >= 0 && from !== to) {
          const next = cur.slice();
          next.splice(from, 1);
          next.splice(to, 0, armed.id);
          setOrderBoth(next);
        }
      }
    };

    const up = async () => {
      if (scroller) clearInterval(scroller);
      if (active) suppressClickUntil.current = Date.now() + 350;   // the click that ends a drag is not a click
      const finalOrder = orderRef.current;
      setArmed(null);
      setDragId(null);
      setGhost(null);
      if (active && finalOrder) {
        try { await commitRef.current(finalOrder); } catch { /* the caller reports errors */ }
      }
      setOrderBoth(null);
    };

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      if (scroller) clearInterval(scroller);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
  }, [armed]);

  const shown = order
    ? order.map((id) => items.find((i) => idOf(i) === id)).filter((i): i is T => i !== undefined)
    : items;

  /** Spread these onto each card: `{...drag.cardProps(id)}` */
  const cardProps = (id: string) => ({
    "data-card-id": id,
    onPointerDown: (e: React.PointerEvent) => onPointerDown(e, id),
    onDragStart: (e: React.DragEvent) => e.preventDefault(),
    onClickCapture: (e: React.MouseEvent) => {
      if (Date.now() < suppressClickUntil.current) { e.stopPropagation(); e.preventDefault(); }
    },
  });

  return { shown, dragId, ghost, cardProps, dragging: dragId !== null };
}
