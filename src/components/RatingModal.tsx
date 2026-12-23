import { useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { Modal } from "./ui";

/** Rate a title. `mode="finished"` is the prompt after completing something; `mode="edit"` changes it any time. */
export default function RatingModal({ id, title, current = null, mode = "finished", onClose, onSaved }: {
  id: string; title: string; current?: number | null; mode?: "finished" | "edit"; onClose: () => void; onSaved: () => void;
}) {
  const { toast } = useApp();
  const [busy, setBusy] = useState(false);
  const save = async (rating: number | null) => {
    setBusy(true);
    try {
      await rpc("watchlist_update", { id, rating });
      onSaved();
      onClose();
    } catch (e) {
      toast((e as Error).message, "error");
      setBusy(false);
    }
  };
  return (
    <Modal title={mode === "edit" ? "Edit rating" : "You finished it"} onClose={onClose} width="max-w-md">
      <p className="mb-4">{mode === "edit" ? <>Your rating for <strong>{title}</strong></> : <>How would you rate <strong>{title}</strong>?</>}</p>
      <div className="grid grid-cols-5 gap-2">
        {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
          <button key={n} disabled={busy} onClick={() => save(n)} aria-pressed={current === n}
            className={`btn-soft font-display text-lg hover:!bg-brand hover:!text-white dark:hover:!text-[#111113] ${current === n ? "!bg-brand !text-white dark:!text-[#111113]" : ""}`}>
            {n}
          </button>
        ))}
      </div>
      <div className="mt-4 flex items-center justify-between">
        {mode === "edit" && current != null
          ? <button className="btn-ghost text-bad" disabled={busy} onClick={() => save(null)}>Remove rating</button>
          : <span />}
        <button className="btn-ghost" onClick={onClose}>{mode === "edit" ? "Cancel" : "Skip for now"}</button>
      </div>
    </Modal>
  );
}
