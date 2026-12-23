import { useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { Modal } from "./ui";

interface Props {
  items: { kind: "game" | "discord"; session_id: string }[];
  games: { exe_name: string; display_name: string }[];
  onClose: () => void;
  onDone: () => void;
}

const SHIFTS = [-60, -30, -15, -10, -5, 5, 10, 15, 30, 60];

/** Edit several sessions at once: move them to another game, change the device, or shorten/extend them. */
export default function SessionBulkModal({ items, games, onClose, onDone }: Props) {
  const { toast } = useApp();
  const [move, setMove] = useState("");
  const [device, setDevice] = useState("");
  const [shift, setShift] = useState("0");
  const [busy, setBusy] = useState(false);
  const gameCount = items.filter((i) => i.kind === "game").length;
  const nothing = !move && !device.trim() && shift === "0";

  const apply = async () => {
    setBusy(true);
    try {
      const params: Record<string, unknown> = { items, action: "update" };
      if (move) params.move_to_exe = move;
      if (device.trim()) params.device_name = device.trim();
      if (shift !== "0") params.shift_minutes = Number(shift);
      const r = await rpc<{ done: number; skipped: number }>("sessions_bulk", params);
      toast(`Updated ${r.done} session${r.done === 1 ? "" : "s"}${r.skipped ? `, skipped ${r.skipped}` : ""}`, r.done ? "success" : "info");
      onDone();
      onClose();
    } catch (e) {
      toast((e as Error).message, "error");
      setBusy(false);
    }
  };

  return (
    <Modal title={`Edit ${items.length} session${items.length === 1 ? "" : "s"}`} onClose={onClose} width="max-w-md">
      <div className="flex flex-col gap-4">
        <div>
          <label className="label" htmlFor="bs-move">Move to another game</label>
          <select id="bs-move" className="field" value={move} onChange={(e) => setMove(e.target.value)} disabled={gameCount === 0}>
            <option value="">Leave as it is</option>
            {games.map((g) => <option key={g.exe_name} value={g.exe_name}>{g.display_name} ({g.exe_name})</option>)}
          </select>
          <p className="mt-1 text-xs text-mute">{gameCount === 0 ? "No game sessions are selected." : `Applies to the ${gameCount} game session${gameCount === 1 ? "" : "s"}. Handy for sessions logged under a launcher.`}</p>
        </div>
        <div>
          <label className="label" htmlFor="bs-dev">Device name</label>
          <input id="bs-dev" className="field" placeholder="Leave empty to keep each one's device" value={device} onChange={(e) => setDevice(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="bs-shift">Change each session's length</label>
          <select id="bs-shift" className="field" value={shift} onChange={(e) => setShift(e.target.value)}>
            <option value="0">Leave as it is</option>
            {SHIFTS.map((m) => <option key={m} value={m}>{m < 0 ? `Shorten by ${-m} min` : `Extend by ${m} min`}</option>)}
          </select>
          <p className="mt-1 text-xs text-mute">Moves the end time. A session that would end before it starts, or in the future, is skipped.</p>
        </div>
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || nothing} onClick={apply}>Apply to {items.length}</button>
        </div>
      </div>
    </Modal>
  );
}
