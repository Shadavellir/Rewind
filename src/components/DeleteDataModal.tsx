import { useState } from "react";
import { rpc } from "../lib/rpc";
import { Modal } from "./ui";

const WORD = "DELETE";

export default function DeleteDataModal({ onClose, onDeleted }: { onClose: () => void; onDeleted: (message: string) => void }) {
  const [text, setText] = useState("");
  const [resetSettings, setResetSettings] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = text === WORD && !busy;

  const run = async () => {
    setBusy(true);
    setError("");
    try {
      await rpc("delete_all_data", { confirm: text, reset_settings: resetSettings });
      onDeleted(resetSettings
        ? "All data, settings and the Spotify login were deleted. A safety backup was saved first."
        : "All activity data was deleted. A safety backup was saved first.");
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Delete all data" onClose={onClose} width="max-w-md">
      <div className="flex flex-col gap-4">
        <div>
          <p className="mb-2">This permanently removes from this PC:</p>
          <ul className="list-disc space-y-0.5 pl-5 text-mute">
            <li>Your watchlist and cached posters</li>
            <li>All games and game sessions</li>
            <li>All Discord sessions</li>
            <li>All Spotify listening history</li>
          </ul>
        </div>
        <label className="flex items-start gap-2.5 rounded-lg bg-raised px-3 py-2.5">
          <input type="checkbox" className="mt-1 h-4 w-4 accent-[rgb(var(--brand))]" checked={resetSettings} onChange={(e) => setResetSettings(e.target.checked)} />
          <span>
            <span className="block font-medium">Also reset settings</span>
            <span className="text-[13px] text-mute">Clears your TMDB key, Spotify Client ID and login, and device name.</span>
          </span>
        </label>
        <p className="text-[13px] text-mute">
          Rewind saves a backup first, so you can undo this from <strong>Import data</strong>. That backup stays in the backups folder until you delete it there.
        </p>
        <div>
          <label className="label" htmlFor="confirm-delete">Type <strong className="text-ink">{WORD}</strong> to confirm</label>
          <input id="confirm-delete" className="field" autoComplete="off" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ready && run()} />
        </div>
        {error && <p role="alert" className="rounded-lg bg-bad/10 px-3 py-2 text-[13px] text-bad">{error}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" disabled={busy} onClick={onClose}>Cancel</button>
          <button className="btn-danger" disabled={!ready} onClick={run}>Delete everything</button>
        </div>
      </div>
    </Modal>
  );
}
