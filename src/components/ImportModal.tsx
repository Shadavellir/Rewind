import { useEffect, useRef, useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { isTauri, rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { Icon, Modal } from "./ui";

type Picked = { path: string; kind: "db" | "json" };

const baseName = (p: string) => p.split(/[\\/]/).pop() ?? p;

export default function ImportModal({ onClose, onImported }: { onClose: () => void; onImported: (message: string) => void }) {
  const { toast } = useApp();
  const [picked, setPicked] = useState<Picked | null>(null);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmReplace, setConfirmReplace] = useState(false);

  const check = async (path: string) => {
    setError("");
    if (!/\.(db|json)$/i.test(path)) {
      setError(`“${baseName(path)}” isn't a Rewind file. Choose a .db backup or a .json export.`);
      return;
    }
    try {
      const info = await rpc<{ ok: boolean; kind: "db" | "json"; error?: string }>("inspect_import", { path });
      if (!info.ok) setError(info.error ?? "That file can't be imported.");
      else setPicked({ path, kind: info.kind });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  // Native drag & drop gives us real file paths (the browser's own drop event does not).
  const latest = useRef(check);
  latest.current = check;
  useEffect(() => {
    if (!isTauri() || picked) return;
    let un: (() => void) | undefined;
    let cancelled = false;
    getCurrentWebview()
      .onDragDropEvent((e) => {
        const p = e.payload;
        if (p.type === "enter" || p.type === "over") setDragging(true);
        else if (p.type === "leave") setDragging(false);
        else if (p.type === "drop") {
          setDragging(false);
          if (p.paths.length !== 1) setError("Drop one file at a time.");
          else void latest.current(p.paths[0]);
        }
      })
      .then((f) => { if (cancelled) f(); else un = f; });
    return () => { cancelled = true; un?.(); };
  }, [picked]);

  const browse = async () => {
    if (!isTauri()) return toast("Imports work in the desktop app.", "info");
    const path = await open({ multiple: false, filters: [{ name: "Rewind data", extensions: ["db", "json"] }] });
    if (path && !Array.isArray(path)) await check(path);
  };

  const run = async (mode: "merge" | "replace") => {
    if (!picked) return;
    setBusy(true);
    try {
      const r = await rpc<Record<string, number | string>>("import_file", { path: picked.path, mode });
      if (mode === "replace") {
        onImported(picked.kind === "db"
          ? "Database replaced. A safety copy of your previous data is in the backups folder."
          : "Your data was replaced with this file. Settings were kept, and a safety copy of your previous data is in the backups folder.");
      } else {
        const titles = Number(r.watchlist ?? 0) + Number(r.watchlist_updated ?? 0);
        onImported(`Merged ${r.game_sessions ?? 0} game sessions, ${r.discord_sessions ?? 0} Discord sessions, ${r.spotify_plays ?? 0} plays and ${titles} titles. Duplicates were ignored.`);
      }
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Import data" onClose={onClose} width="max-w-xl">
      {!picked ? (
        <>
          <div className={`flex flex-col items-center gap-3 rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-colors ${
            dragging ? "border-brand bg-brand/10" : "border-line bg-raised/30"}`}>
            <Icon name="upload" size={44} className={dragging ? "text-brand" : "text-mute"} />
            <div className="font-display text-xl font-semibold">{dragging ? "Drop to import" : "Drag a file here"}</div>
            <p className="text-mute">A <strong>.db</strong> full backup or a <strong>.json</strong> portable export</p>
            <div className="flex items-center gap-3 text-[13px] text-mute"><span className="h-px w-10 bg-line" />or<span className="h-px w-10 bg-line" /></div>
            <button className="btn-primary" onClick={browse}>Browse files</button>
          </div>
          {error && <p role="alert" className="mt-3 rounded-lg bg-bad/10 px-3 py-2 text-[13px] text-bad">{error}</p>}
        </>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex items-center gap-3 rounded-xl border border-line bg-raised/40 p-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-brand/15 text-brand"><Icon name="folder" /></span>
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold" title={picked.path}>{baseName(picked.path)}</div>
              <div className="text-[13px] text-mute">{picked.kind === "db" ? "Full backup (.db)" : "Portable data (.json)"}</div>
            </div>
            <button className="btn-ghost" disabled={busy} onClick={() => { setPicked(null); setConfirmReplace(false); setError(""); }}>Change</button>
          </div>

          {confirmReplace ? (
            <>
              <p className="rounded-lg bg-bad/10 px-3 py-2.5 text-bad">
                {picked.kind === "db"
                  ? "This swaps everything in Rewind for the contents of this backup, settings included."
                  : "This deletes your current watchlist, games and history, then loads this file. Your settings and API keys stay."}{" "}
                Rewind saves a copy of your current data first.
              </p>
              <div className="flex justify-end gap-2">
                <button className="btn-ghost" disabled={busy} onClick={() => setConfirmReplace(false)}>Back</button>
                <button className="btn-danger" disabled={busy} onClick={() => run("replace")}>Yes, replace everything</button>
              </div>
            </>
          ) : (
            <div className="flex flex-col gap-3">
              <button className="panel p-4 text-left hover:border-brand" disabled={busy} onClick={() => run("merge")}>
                <div className="font-semibold">Merge into current data</div>
                <div className="text-[13px] text-mute">Keeps what you have and adds anything new from this file. Anything already there is skipped, so running it twice is safe.</div>
              </button>
              <button className="panel p-4 text-left hover:border-bad" disabled={busy} onClick={() => setConfirmReplace(true)}>
                <div className="font-semibold text-bad">Replace current data</div>
                <div className="text-[13px] text-mute">
                  {picked.kind === "db" ? "Swaps everything for this backup, settings included." : "Swaps your watchlist, games and history for this file. Settings and API keys stay."}
                </div>
              </button>
            </div>
          )}
          {error && <p role="alert" className="rounded-lg bg-bad/10 px-3 py-2 text-[13px] text-bad">{error}</p>}
        </div>
      )}
    </Modal>
  );
}
