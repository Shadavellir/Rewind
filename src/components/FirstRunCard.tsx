import { useState } from "react";
import { useApp } from "../lib/context";

export default function FirstRunCard({ onDismiss }: { onDismiss: () => void }) {
  const { settings, saveSettings, go, openAddMedia } = useApp();
  const [name, setName] = useState(settings.device_name ?? "");

  const commitName = async () => {
    if (name.trim() && name.trim() !== settings.device_name) await saveSettings({ device_name: name.trim() });
  };
  const finish = async (after: () => void) => {
    await commitName();
    await saveSettings({ first_run_dismissed: "1" });
    onDismiss();
    after();
  };

  return (
    <section className="panel mb-6 border-brand/40 p-6">
      <h2 className="font-display text-2xl font-bold">Welcome to Rewind</h2>
      <p className="mt-1 max-w-xl text-mute">
        Rewind quietly logs the games you play, your Discord calls and what you watch or listen to. Everything stays on
        this PC. Nothing is tracked until you play something, so start by confirming this device's name.
      </p>
      <div className="mt-4 max-w-sm">
        <label htmlFor="device" className="label">Device name</label>
        <input id="device" className="field" value={name} onChange={(e) => setName(e.target.value)} onBlur={commitName} />
        <p className="mt-1 text-xs text-mute">Used to tell your PCs apart when you merge data between them.</p>
      </div>
      <div className="mt-5 flex flex-wrap gap-2">
        <button className="btn-primary" onClick={() => finish(openAddMedia)}>Add your first title</button>
        <button className="btn-soft" onClick={() => finish(() => go("settings"))}>Open settings</button>
        <button className="btn-ghost" onClick={() => finish(() => {})}>Dismiss</button>
      </div>
    </section>
  );
}
