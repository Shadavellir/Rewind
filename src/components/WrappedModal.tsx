import { useEffect, useRef, useState } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import type { WrappedStats } from "../lib/types";
import { canvasToBase64, drawWrapped, type CardTheme } from "../lib/wrapped";
import { Icon, Modal, Segmented } from "./ui";

/** Monthly / yearly recap as a shareable PNG. */
export default function WrappedModal({ onClose }: { onClose: () => void }) {
  const { toast } = useApp();
  const now = new Date();
  const [mode, setMode] = useState<"month" | "year">("month");
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [stats, setStats] = useState<WrappedStats | null>(null);
  const [saving, setSaving] = useState(false);
  // Starts on the app's current theme (App.tsx puts "dark" on <html>). Only affects the card.
  const [cardTheme, setCardTheme] = useState<CardTheme>(() =>
    document.documentElement.classList.contains("dark") ? "dark" : "light");
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    let alive = true;
    rpc<WrappedStats>("wrapped_stats", { period: mode, year, month })
      .then((s) => { if (alive) setStats(s); })
      .catch((e) => toast((e as Error).message, "error"));
    return () => { alive = false; };
  }, [mode, year, month, toast]);

  useEffect(() => {
    if (stats && canvas.current) void drawWrapped(canvas.current, stats, cardTheme);
  }, [stats, cardTheme]);

  const atPresent = mode === "year" ? year >= now.getFullYear() : year > now.getFullYear() || (year === now.getFullYear() && month >= now.getMonth() + 1);
  const step = (d: -1 | 1) => {
    if (mode === "year") return setYear((y) => y + d);
    const idx = year * 12 + (month - 1) + d;
    setYear(Math.floor(idx / 12));
    setMonth((idx % 12) + 1);
  };

  const saveImage = async () => {
    if (!canvas.current || !stats) return;
    setSaving(true);
    try {
      const name = `rewind-wrapped-${stats.label.toLowerCase().replace(/\s+/g, "-")}-${cardTheme}.png`;
      const data = await canvasToBase64(canvas.current);
      if (isTauri()) {
        const path = await save({ defaultPath: name, filters: [{ name: "PNG image", extensions: ["png"] }] });
        if (!path) { setSaving(false); return; }
        await rpc("save_image", { path, data });
        toast("Image saved", "success");
      } else {                                   // browser preview
        const a = document.createElement("a");
        a.href = `data:image/png;base64,${data}`;
        a.download = name;
        a.click();
      }
    } catch (e) {
      toast((e as Error).message, "error");
    }
    setSaving(false);
  };

  return (
    <Modal title="Rewind Wrapped" onClose={onClose} width="max-w-lg">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented label="Period" value={mode} onChange={setMode}
            options={[{ value: "month", label: "Monthly" }, { value: "year", label: "Yearly" }]} />
          <div className="flex items-center gap-1">
            <button className="btn-soft px-2.5 py-1.5" aria-label="Previous period" onClick={() => step(-1)}>‹</button>
            <span className="min-w-[132px] text-center font-display font-semibold">{stats?.label ?? "…"}</span>
            <button className="btn-soft px-2.5 py-1.5" aria-label="Next period" disabled={atPresent} onClick={() => step(1)}>›</button>
          </div>
        </div>
        <canvas ref={canvas} aria-label="Your Rewind Wrapped card" className="mx-auto w-full max-w-[400px] rounded-xl border border-line" style={{ aspectRatio: "4 / 5" }} />
        <div className="flex items-center justify-center gap-2">
          <span className="text-[13px] text-mute">Card theme</span>
          <Segmented label="Card theme" value={cardTheme} onChange={setCardTheme}
            options={[{ value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
        </div>
        <p className="text-center text-[13px] text-mute">
          Finished titles are counted by when you last changed them, so they're approximate. Games, calls and music come straight from your logs.
        </p>
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary" disabled={!stats || saving} onClick={saveImage}><Icon name="download" size={16} />Save as PNG</button>
        </div>
      </div>
    </Modal>
  );
}