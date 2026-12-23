import { useCallback, useEffect, useState } from "react";
import { useApp } from "../lib/context";
import { SessionRow } from "../lib/types";
import { EmptyState, Icon, PageHeader, Select, SelectBox, useDebounced, ConfirmModal } from "../components/ui";
import { rpc } from "../lib/rpc";
import { fmtDuration, fmtDateTime } from "../lib/format";
import SessionEditorModal from "../components/SessionEditorModal";
import SessionBulkModal from "../components/SessionBulkModal";

export default function SessionsLogTab() {
  const { toast } = useApp();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [items, setItems] = useState<SessionRow[]>([]);
  const [month, setMonth] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [editSession, setEditSession] = useState<SessionRow | null>(null);
  const [addModal, setAddModal] = useState(false);
  const [bulkModal, setBulkModal] = useState(false);
  const [confirm, setConfirm] = useState<{ title: string; message: string; onConfirm: () => void } | null>(null);
  const [knownGames, setKnownGames] = useState<{ exe_name: string; display_name: string }[]>([]);
  const dq = useDebounced(q, 120);

  const load = useCallback(() => {
    return Promise.all([
      rpc<{ items: SessionRow[] }>("sessions_list", { q: dq, kind, month }),
      rpc<{ all_games: { exe_name: string; display_name: string }[] }>("games_list", { status: "active", sort: "name" }).catch(() => ({ all_games: [] }))
    ])
      .then(([res, gRes]) => {
        setItems(res.items);
        setKnownGames(gRes.all_games || []);
        setLoaded(true);
      })
      .catch((e) => toast(e.message, "error"));
  }, [dq, kind, month, toast]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const h = () => void load();
    window.addEventListener("rewind:settings-reload", h);
    window.addEventListener("rewind:session-changed", h);
    return () => {
      window.removeEventListener("rewind:settings-reload", h);
      window.removeEventListener("rewind:session-changed", h);
    };
  }, [load]);

  useEffect(() => { setSelected(new Set()); }, [dq, kind, month]);

  // Running sessions can't be modified, so they're excluded from selection entirely.
  const selectable = items.filter((i) => !i.active);

  const toggle = (id: string) => {
    const s = items.find((i) => i.session_id === id);
    if (s?.active) {
      toast(`"${s.title}" is still running and can't be modified.`, "error");
      return;
    }
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  const selectAll = () => {
    if (selectable.length > 0 && selected.size === selectable.length) setSelected(new Set());
    else setSelected(new Set(selectable.map((i) => i.session_id)));
  };

  const exitSelect = () => {
    setSelectMode(false);
    setSelected(new Set());
  };

  const deleteOne = (s: SessionRow) => {
    setConfirm({
      title: "Delete session",
      message: `Delete session "${s.title}"?`,
      onConfirm: async () => {
        try {
          await rpc("session_delete", { session_id: s.session_id, kind: s.kind });
          toast("Session deleted", "success");
          void load();
        } catch (e) {
          toast((e as Error).message, "error");
        }
      }
    });
  };

  const bulkDelete = () => {
    const count = selected.size;
    setConfirm({
      title: count === 1 ? "Delete session" : "Delete sessions",
      message: count === 1 ? "Delete 1 selected session?" : `Delete ${count} selected sessions?`,
      onConfirm: async () => {
        try {
          const targets = items.filter((i) => selected.has(i.session_id)).map((i) => ({ kind: i.kind, session_id: i.session_id }));
          await rpc("sessions_bulk", { items: targets, action: "delete" });
          toast(`Deleted ${count} session${count === 1 ? "" : "s"}`, "success");
          setSelected(new Set());
          setSelectMode(false);
          void load();
        } catch (e) {
          toast((e as Error).message, "error");
        }
      }
    });
  };

  return (
    <div>
      <PageHeader title="Sessions Log">
        <button className={selectMode ? "btn-soft !bg-brand/15 !text-brand" : "btn-soft"} aria-pressed={selectMode}
          onClick={() => (selectMode ? exitSelect() : setSelectMode(true))}>
          <Icon name="select" size={16} />{selectMode ? "Cancel selecting" : "Select"}
        </button>
        <button className="btn-primary" onClick={() => setAddModal(true)}>
          <Icon name="plus" size={16} />Add missing session
        </button>
      </PageHeader>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-64">
          <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
          <input className="field pl-10" placeholder="Search by game, call or device" aria-label="Search sessions" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select label="Type" value={kind} onChange={setKind}>
          <option value="all">Games and Discord</option>
          <option value="game">Games only</option>
          <option value="discord">Discord only</option>
        </Select>
        <Select label="Month" value={month} onChange={setMonth}>
          <option value="">Any month</option>
          {[...Array(12).keys()].map((i) => {
            const m = String(i + 1).padStart(2, "0");
            const y = new Date().getFullYear();
            const label = `${y}-${m}`;
            return <option key={m} value={m}>{label}</option>;
          })}
        </Select>
        <div className="ml-auto text-sm text-mute">{items.length} session{items.length === 1 ? "" : "s"}</div>
      </div>

      {items.length === 0 && loaded ? (
        <EmptyState title="No sessions yet" hint="Your session tracker is running. Play a game or start a call and sessions will appear here." />
      ) : (
        <div className="space-y-3">
          <div className="panel overflow-x-auto">
            <table className="w-full text-sm text-mute">
              <thead className="border-b border-line">
                <tr>
                  {selectMode && (
                    <th className="w-10 px-2 py-2">
                      <SelectBox checked={selectable.length > 0 && selected.size === selectable.length} onChange={selectAll} label="Select all sessions" />
                    </th>
                  )}
                  <th className="text-left py-2 pl-3 font-medium" title="Started">Started</th>
                  <th className="text-left py-2 font-medium" title="What">What</th>
                  <th className="text-left py-2 font-medium" title="Device">Device</th>
                  <th className="text-left py-2 font-medium" title="Duration">Duration</th>
                  <th className="w-20 py-2 pr-3"></th>
                </tr>
              </thead>
              <tbody>
                {items.map((s) => {
                  const isSel = selected.has(s.session_id);
                  return (
                    <tr key={s.session_id} onClick={() => selectMode && toggle(s.session_id)} className={`border-b border-line transition-colors last:border-b-0 hover:bg-raised/40 ${selectMode ? "cursor-pointer" : ""} ${isSel ? "bg-brand/10" : ""}`}>
                      {selectMode && (
                        <td className="px-2 py-2">
                          <SelectBox checked={isSel} onChange={() => toggle(s.session_id)} disabled={s.active} label={s.active ? `${s.title} is running and can't be selected` : `Select session ${s.title}`} />
                        </td>
                      )}
                      <td className="pl-3 py-2 text-[13px] text-mute whitespace-nowrap">{fmtDateTime(s.started_at)}</td>
                      <td className="py-2 font-medium text-ink">
                        <div className="flex items-center gap-2">
                          <span className={`inline-block h-2 w-2 rounded-full ${s.active ? "bg-emerald-500 animate-pulse" : "bg-mute/60"}`} />
                          <span className="truncate">{s.title}</span>
                          {s.active && <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-400">Running</span>}
                        </div>
                      </td>
                      <td className="py-2 text-[13px] text-mute">{s.device_name || "—"}</td>
                      <td className="py-2 text-[13px] text-mute whitespace-nowrap">{s.active ? "Running" : fmtDuration(s.duration_seconds)}</td>
                      <td className="pr-3 py-2 text-right whitespace-nowrap">
                        {!s.active && (
                          <div className="inline-flex items-center gap-1">
                            <button aria-label={`Edit session ${s.title}`} onClick={() => setEditSession(s)} className="rounded p-1.5 hover:bg-raised text-mute hover:text-ink">
                              <Icon name="edit" size={14} />
                            </button>
                            <button aria-label={`Delete session ${s.title}`} onClick={() => deleteOne(s)} className="rounded p-1.5 hover:bg-raised text-mute hover:text-danger">
                              <Icon name="trash" size={14} />
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectMode && (
        <div className="sticky bottom-4 z-20 mx-auto mt-4 flex w-fit max-w-full flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface px-4 py-2.5 shadow-2xl" role="toolbar" aria-label="Selection actions">
          <span className="min-w-[84px] font-medium">{selected.size} selected</span>
          <button className="btn-ghost px-2.5 py-1.5" onClick={selectAll}>Select all ({selectable.length})</button>
          <button className="btn-ghost px-2.5 py-1.5" disabled={!selected.size} onClick={() => setSelected(new Set())}>Clear</button>
          <span className="mx-1 h-5 w-px bg-line" />
          <button className="btn-soft px-3 py-1.5" disabled={!selected.size} onClick={() => setBulkModal(true)}><Icon name="edit" size={16} />Edit</button>
          <button className="btn-danger px-3 py-1.5" disabled={!selected.size} onClick={bulkDelete}><Icon name="trash" size={16} />Delete</button>
        </div>
      )}

      {addModal && <SessionEditorModal knownGames={knownGames} onClose={() => setAddModal(false)} onSaved={() => void load()} />}
      {editSession && <SessionEditorModal session={editSession} knownGames={knownGames} onClose={() => setEditSession(null)} onSaved={() => void load()} />}
      {bulkModal && <SessionBulkModal items={Array.from(selected).map((id) => { const it = items.find((i) => i.session_id === id)!; return { kind: it.kind, session_id: it.session_id }; })} games={knownGames} onClose={() => setBulkModal(false)} onDone={() => { setSelected(new Set()); setSelectMode(false); void load(); }} />}
      {confirm && <ConfirmModal title={confirm.title} message={confirm.message} onConfirm={confirm.onConfirm} onClose={() => setConfirm(null)} />}
    </div>
  );
}
