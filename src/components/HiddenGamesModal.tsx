import { useState, type ReactNode } from "react";
import { rpc } from "../lib/rpc";
import { useApp } from "../lib/context";
import { fmtHours } from "../lib/format";
import type { GameRow } from "../lib/types";
import { EmptyState, Icon, Modal } from "./ui";

export default function HiddenGamesModal({ items, onClose, onChanged }: {
  items: GameRow[]; onClose: () => void; onChanged: () => void;
}) {
  const { toast } = useApp();
  const [forgetting, setForgetting] = useState<string | null>(null);
  const real = items.filter((g) => g.hide_reason !== "not_a_game");
  const notGames = items.filter((g) => g.hide_reason === "not_a_game");

  const retrack = async (g: GameRow) => {
    try {
      await rpc("game_update", { exe_name: g.exe_name, is_ignored: false });
      toast(`Now tracking ${g.display_name} again`, "success");
      onChanged();
    } catch (e) { toast((e as Error).message, "error"); }
  };
  const forget = async (g: GameRow) => {
    setForgetting(null);
    try {
      await rpc("game_delete", { exe_name: g.exe_name });
      toast(`${g.display_name} forgotten. It won't come back.`, "success");
      onChanged();
    } catch (e) { toast((e as Error).message, "error"); }
  };

  const row = (g: GameRow, actions: ReactNode) => (
    <li key={g.exe_name} className="panel flex items-center justify-between gap-3 px-3 py-2.5">
      <div className="min-w-0">
        <div className="truncate font-medium">{g.display_name}</div>
        <div className="truncate font-mono text-xs text-mute">
          {g.exe_name}{g.total_seconds ? ` · ${fmtHours(g.total_seconds)} hours played` : ""}
        </div>
      </div>
      <div className="flex shrink-0 gap-2">{actions}</div>
    </li>
  );

  const forgetActions = (g: GameRow): ReactNode => forgetting === g.exe_name ? (
    <div className="flex gap-2">
      <button className="btn-danger px-3 py-1.5 text-[13px]" onClick={() => void forget(g)}>Yes, forget it</button>
      <button className="btn-ghost px-3 py-1.5 text-[13px]" onClick={() => setForgetting(null)}>Cancel</button>
    </div>
  ) : (
    <div className="flex gap-2">
      <button className="btn-soft" onClick={() => void retrack(g)}>Track it anyway</button>
      <button className="btn-ghost px-3 py-1.5 text-[13px]" onClick={() => setForgetting(g.exe_name)}>
        <Icon name="trash" size={14} />Forget it
      </button>
    </div>
  );

  return (
    <Modal title={`Hidden games (${items.length})`} onClose={onClose} width="max-w-2xl">
      {items.length === 0 ? (
        <EmptyState title="No hidden games"
          hint="Games you un-track, and things you tell Rewind aren't games, show up here." />
      ) : (
        <div className="flex flex-col gap-6">
          <section>
            <h3 className="font-semibold">Games you chose not to track</h3>
            <p className="mb-2 mt-0.5 text-[13px] text-mute">
              Real games you took off your list. Rewind won't find them on its own.
            </p>
            {real.length === 0
              ? <p className="text-[13px] text-mute">Nothing here.</p>
              : <ul className="flex flex-col gap-2">{real.map((g) =>
                  row(g, <button className="btn-soft" onClick={() => void retrack(g)}>Track it again</button>))}</ul>}
          </section>
          <section>
            <h3 className="font-semibold">Things you told Rewind aren't games</h3>
            <p className="mb-2 mt-0.5 text-[13px] text-mute">
              False positives from the detected-games list. Rewind won't propose them again.
            </p>
            {notGames.length === 0
              ? <p className="text-[13px] text-mute">Nothing here.</p>
              : <ul className="flex flex-col gap-2">{notGames.map((g) => row(g, forgetActions(g)))}</ul>}
          </section>
        </div>
      )}
    </Modal>
  );
}
