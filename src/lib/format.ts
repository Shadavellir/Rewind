export function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  const r = m % 60;
  return r ? `${h}h ${String(r).padStart(2, "0")}m` : `${h}h`;
}

export function fmtHours(seconds: number): string {
  const h = seconds / 3600;
  return h >= 100 ? `${Math.round(h)}` : h >= 10 ? h.toFixed(1) : h.toFixed(1);
}

export function fmtMins(m: number): string {
  const t = Math.round(m);
  if (t >= 60) return `${Math.floor(t / 60)}h ${String(t % 60).padStart(2, "0")}m`;
  return `${t}m`;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function fmtDateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.toLocaleDateString(undefined, { day: "numeric", month: "short" })}, ${d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  })}`;
}

export function timeAgo(iso: string): string {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 90) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`;
  if (diff < 86400 * 7) return `${Math.round(diff / 86400)} d ago`;
  return fmtDate(iso);
}

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO UTC -> value for <input type="datetime-local"> (local time). */
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** <input type="datetime-local"> value -> ISO UTC. */
export function fromLocalInput(value: string): string {
  return new Date(value).toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function ymd(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function todayStamp(): string {
  return ymd(new Date());
}

export const STATUS_LABEL: Record<string, string> = {
  plan_to_watch: "Plan to watch",
  watching: "Watching",
  completed: "Completed",
  dropped: "Dropped",
};

export const TYPE_LABEL: Record<string, string> = { movie: "Movie", series: "Series", anime: "Anime" };

type EpisodeInfo = { total_episodes: number | null; airing: number | null; latest_aired: number | null };

/** The highest episode the user can log: the confirmed total, or for a show still airing, the latest episode released so far. */
export function episodeCap(it: EpisodeInfo): number | null {
  if (it.airing && it.latest_aired && it.latest_aired > 0) {
    const total = it.total_episodes;
    return total ? Math.min(total, it.latest_aired) : it.latest_aired;
  }
  return it.total_episodes ?? null;
}

/** What progress is measured against: the confirmed total, or for a show still airing, the latest aired episode. */
export function episodeDenominator(it: EpisodeInfo): number | null {
  if (it.total_episodes) return it.total_episodes;
  if (it.airing && it.latest_aired && it.latest_aired > 0) return it.latest_aired;
  return null;
}

export function episodeTotalLabel(it: EpisodeInfo): string {
  const d = episodeDenominator(it);
  return d != null ? String(d) : "?";
}

export function airingTitle(it: EpisodeInfo): string | undefined {
  if (!it.airing) return undefined;
  if (it.latest_aired === 0) return "Hasn't started airing yet.";
  const latest = it.latest_aired ? `Still airing. Latest aired episode: ${it.latest_aired}.` : "Still airing.";
  return `${latest} ${it.total_episodes ? `Announced total: ${it.total_episodes}.` : "The final episode count isn't announced yet."}`;
}

/** "Xd Yh Zm" until the next episode airs, or null when it already aired / unknown. */
export function nextAirCountdown(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const target = new Date(iso).getTime();
  const diff = (target - Date.now()) / 1000;
  if (diff <= 0) return null;
  const d = Math.floor(diff / 86400);
  const h = Math.floor((diff % 86400) / 3600);
  const m = Math.floor((diff % 3600) / 60);
  const parts: string[] = [];
  if (d) parts.push(`${d}d`);
  if (h) parts.push(`${h}h`);
  if (!d && m) parts.push(`${m}m`);
  return parts.join(" ") || "soon";
}
