import { useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { STATUS_LABEL } from "../lib/format";
import { Modal } from "./ui";

/** Change status and/or rating on every selected title at once. */
export default function BulkEditModal({ ids, onClose, onDone }: { ids: string[]; onClose: () => void; onDone: () => void }) {
  const { toast } = useApp();
  const [status, setStatus] = useState("keep");
  const [rating, setRating] = useState("keep"); // keep | clear | 1..10
  const [busy, setBusy] = useState(false);
  const nothing = status === "keep" && rating === "keep";

  const apply = async () => {
    setBusy(true);
    try {
      const params: Record<string, unknown> = { ids, action: "update" };
      if (status !== "keep") params.status = status;
      if (rating === "clear") params.rating = null;
      else if (rating !== "keep") params.rating = Number(rating);
      const r = await rpc<{ updated: number }>("watchlist_bulk", params);
      toast(`Updated ${r.updated} title${r.updated === 1 ? "" : "s"}`, "success");
      onDone();
      onClose();
    } catch (e) {
      toast((e as Error).message, "error");
      setBusy(false);
    }
  };

  return (
    <Modal title={`Edit ${ids.length} title${ids.length === 1 ? "" : "s"}`} onClose={onClose} width="max-w-md">
      <div className="flex flex-col gap-4">
        <div>
          <label className="label" htmlFor="bulk-status">Status</label>
          <select id="bulk-status" className="field" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="keep">Keep as it is</option>
            {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="bulk-rating">Rating</label>
          <select id="bulk-rating" className="field" value={rating} onChange={(e) => setRating(e.target.value)}>
            <option value="keep">Keep as it is</option>
            {Array.from({ length: 10 }, (_, i) => 10 - i).map((n) => <option key={n} value={n}>Set to {n}</option>)}
            <option value="clear">Remove the rating</option>
          </select>
        </div>
        <p className="text-[13px] text-mute">Changes apply to all {ids.length} selected. Marking an anime or series Completed fills in its episode count.</p>
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || nothing} onClick={apply}>Apply to {ids.length}</button>
        </div>
      </div>
    </Modal>
  );
}
