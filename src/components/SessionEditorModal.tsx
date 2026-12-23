import { useState } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { fmtDuration, fromLocalInput, toLocalInput } from "../lib/format";
import type { SessionRow } from "../lib/types";
import { Modal, Segmented } from "./ui";

interface Props {
  session?: SessionRow;                 // present = edit/trim, absent = add
  knownGames: { exe_name: string; display_name: string }[];
  onClose: () => void;
  onSaved: () => void;
}

export default function SessionEditorModal({ session, knownGames, onClose, onSaved }: Props) {
  const { toast } = useApp();
  const editing = !!session;
  const [kind, setKind] = useState<"game" | "discord">(session?.kind ?? "game");
  const [exe, setExe] = useState(session?.sub ?? "");
  const [name, setName] = useState(session?.title ?? "");
  const [dtype, setDtype] = useState(session?.kind === "discord" ? session.sub : "voice_call");
  const [start, setStart] = useState(toLocalInput(session?.started_at ?? new Date(Date.now() - 3600_000).toISOString()));
  const [end, setEnd] = useState(toLocalInput(session?.ended_at ?? new Date().toISOString()));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const seconds = (Date.parse(end) - Date.parse(start)) / 1000;
  const valid = Number.isFinite(seconds) && seconds > 0;

  const pickGame = (value: string) => {
    setExe(value);
    const hit = knownGames.find((g) => g.exe_name === value.toLowerCase());
    if (hit) setName(hit.display_name);
  };

  const save = async () => {
    setError("");
    setBusy(true);
    try {
      const times = { started_at: fromLocalInput(start), ended_at: fromLocalInput(end) };
      if (editing) await rpc("session_update", { kind: session!.kind, session_id: session!.session_id, ...times });
      else if (kind === "game") await rpc("session_add", { kind, exe_name: exe, display_name: name, ...times });
      else await rpc("session_add", { kind, session_type: dtype, ...times });
      toast(editing ? "Session updated" : "Session added", "success");
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal title={editing ? "Edit session" : "Add a missing session"} onClose={onClose}>
      <div className="flex flex-col gap-4">
        {!editing && (
          <Segmented label="Session type" value={kind} onChange={setKind}
            options={[{ value: "game", label: "Game" }, { value: "discord", label: "Discord" }]} />
        )}
        {editing && <p className="text-mute">{session!.title} · {session!.device_name}. Adjust the times to trim it.</p>}

        {!editing && kind === "game" && (
          <>
            <div>
              <label className="label" htmlFor="exe">Executable</label>
              <input id="exe" className="field" list="known-games" placeholder="eldenring.exe" value={exe} onChange={(e) => pickGame(e.target.value)} />
              <datalist id="known-games">{knownGames.map((g) => <option key={g.exe_name} value={g.exe_name}>{g.display_name}</option>)}</datalist>
            </div>
            <div>
              <label className="label" htmlFor="gname">Game name</label>
              <input id="gname" className="field" placeholder="Elden Ring" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
          </>
        )}
        {!editing && kind === "discord" && (
          <div>
            <label className="label" htmlFor="dtype">What was it?</label>
            <select id="dtype" className="field" value={dtype} onChange={(e) => setDtype(e.target.value)}>
              <option value="voice_call">Voice call</option>
              <option value="client_open">Discord open</option>
            </select>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label" htmlFor="start">Started</label>
            <input id="start" type="datetime-local" className="field" value={start} onChange={(e) => setStart(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="end">Ended</label>
            <input id="end" type="datetime-local" className="field" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
        </div>
        <p className={`text-[13px] ${valid ? "text-mute" : "text-bad"}`}>
          {valid ? `Duration: ${fmtDuration(seconds)}` : "The end must be after the start."}
        </p>
        {error && <p className="rounded-lg bg-bad/10 px-3 py-2 text-[13px] text-bad">{error}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || !valid || (!editing && kind === "game" && !exe.trim())} onClick={save}>
            {editing ? "Save changes" : "Add session"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
