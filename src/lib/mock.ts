/* Demo data so the UI can be previewed with `npm run dev` in a normal browser.
 * Inside the real app every call goes to the Python worker instead (see rpc.ts). */
import type { GameRow, HeatDay, SessionRow, Status, WatchItem } from "./types";

const iso = (d: Date) => d.toISOString().replace(/\.\d{3}Z$/, "Z");
const ago = (mins: number) => iso(new Date(Date.now() - mins * 60000));
const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

let settings: Record<string, string> = {
  device_name: "DESKTOP-DEMO", theme: "system", autostart_enabled: "1", start_minimized_tray: "1", autostart_registered: "1",
  track_games: "1", track_discord_client: "1", track_discord_calls: "1",
  track_spotify: "1", track_now_playing: "1", enable_tmdb: "1", afk_enabled: "1", afk_timeout_minutes: "10",
  auto_daily_backup: "1", first_run_dismissed: "1", tmdb_api_key: "", spotify_client_id: "",
};

const posterSvg = (t: string, hue: number) => "data:image/svg+xml;utf8," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="342" height="513"><rect width="342" height="513" fill="hsl(${hue},45%,32%)"/><text x="171" y="270" text-anchor="middle" font-family="Georgia" font-size="40" fill="#fff" font-weight="700">${t.slice(0, 14).replace(/&/g, "&amp;")}</text></svg>`);

const mkWatch = (id: string, t: string, mt: WatchItem["media_type"], g: string, y: number, st: WatchItem["status"], p: number, tot: number | null, r: number | null, ago_m: number, next_air_at?: string | null): WatchItem => ({
  id, media_type: mt, title: t, genres: g, release_year: y, poster_url: posterSvg(t, (t.length * 47) % 360), local_poster_path: null,
  status: st, progress: p, total_episodes: tot, rating: r, airing: 0, latest_aired: tot, next_air_at: next_air_at ?? null, updated_at: ago(ago_m),
});

let watch: WatchItem[] = [
  mkWatch("anilist:1", "Cowboy Bebop", "anime", "Action, Sci-Fi", 1998, "watching", 11, 26, null, 90),
  mkWatch("anilist:2", "Frieren: Beyond Journey's End", "anime", "Adventure, Fantasy", 2023, "watching", 19, 28, null, 400, "2026-12-20T08:30:00Z"),
  mkWatch("tmdb:tv:1396", "Breaking Bad", "series", "Drama, Crime", 2008, "watching", 31, 62, null, 1500),
  mkWatch("tmdb:tv:2", "Severance", "series", "Drama, Sci-Fi", 2022, "plan_to_watch", 0, 19, null, 3000, "2026-12-21T12:00:00Z"),
  mkWatch("tmdb:movie:550", "Fight Club", "movie", "Drama", 1999, "completed", 1, 1, 9, 5000),
  mkWatch("tmdb:movie:603", "The Matrix", "movie", "Action, Sci-Fi", 1999, "completed", 1, 1, 10, 9000),
  mkWatch("anilist:3", "Steins;Gate", "anime", "Sci-Fi, Thriller", 2011, "completed", 24, 24, 9, 12000),
  mkWatch("tmdb:movie:3", "Dune: Part Two", "movie", "Sci-Fi, Adventure", 2024, "plan_to_watch", 0, 1, null, 2000),
];

watch[1].total_episodes = null; watch[1].airing = 1; watch[1].latest_aired = 22; // Frieren: airing, no final count
watch[3].airing = 1; watch[3].total_episodes = null; watch[3].latest_aired = 0; // Severance: not started

const DEMO_COVER = "data:image/svg+xml;utf8," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="460" height="215"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2b1b3d"/><stop offset="1" stop-color="#c2410c"/></linearGradient></defs><rect width="460" height="215" fill="url(#g)"/><text x="30" y="125" font-family="Georgia" font-size="54" fill="#fde68a" font-weight="700">ELDEN RING</text></svg>');

const DEMO_COVER2 = "data:image/svg+xml;utf8," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="460" height="215"><rect width="460" height="215" fill="#0f766e"/><circle cx="360" cy="60" r="90" fill="#14b8a6" opacity=".5"/><text x="30" y="125" font-family="Georgia" font-size="46" fill="#ecfeff" font-weight="700">MY PICTURE</text></svg>');

const games: GameRow[] = [
  { exe_name: "eldenring.exe", display_name: "Elden Ring", platform: "Steam", genres: "RPG, Action", release_year: 2022, first_seen_at: ago(90000), is_ignored: 0, hide_reason: "user", total_seconds: 3600 * 112, session_count: 41, last_played: ago(300), cover_path: DEMO_COVER, has_custom_cover: false },
  { exe_name: "valorant-win64-shipping.exe", display_name: "VALORANT", platform: "Riot", genres: "FPS", release_year: 2020, first_seen_at: ago(70000), is_ignored: 0, hide_reason: "user", total_seconds: 3600 * 64, session_count: 88, last_played: ago(60), cover_path: null, has_custom_cover: false },
  { exe_name: "hades2.exe", display_name: "Hades II", platform: "Steam", genres: "Roguelike", release_year: 2024, first_seen_at: ago(20000), is_ignored: 0, hide_reason: "user", total_seconds: 3600 * 23, session_count: 19, last_played: ago(2000), cover_path: null, has_custom_cover: false },
  { exe_name: "epicgameslauncher.exe", display_name: "Epic Launcher", platform: "Epic", genres: null, release_year: null, first_seen_at: ago(20000), is_ignored: 1, hide_reason: "user", total_seconds: 600, session_count: 2, last_played: ago(9000), cover_path: null, has_custom_cover: false },
];

let sessions: SessionRow[] = [
  { kind: "game", session_id: "g1", title: "VALORANT", sub: "valorant-win64-shipping.exe", device_name: "DESKTOP-DEMO", started_at: ago(180), ended_at: ago(60), duration_seconds: 7200, is_manual: 0, active: false },
  { kind: "discord", session_id: "d1", title: "Discord voice call", sub: "voice_call", device_name: "DESKTOP-DEMO", started_at: ago(200), ended_at: ago(70), duration_seconds: 7800, is_manual: 0, active: false },
  { kind: "game", session_id: "g2", title: "Elden Ring", sub: "eldenring.exe", device_name: "DESKTOP-DEMO", started_at: ago(900), ended_at: ago(700), duration_seconds: 12000, is_manual: 1, active: false },
  { kind: "discord", session_id: "d2", title: "Discord open", sub: "client_open", device_name: "DESKTOP-DEMO", started_at: ago(1500), ended_at: ago(600), duration_seconds: 54000, is_manual: 0, active: false },
];

function heat(): HeatDay[] {
  const out: HeatDay[] = [];
  const today = new Date();
  for (let i = 0; i < 360; i++) {
    const d = new Date(today);
    d.setDate(d.getDate() - i);
    const r = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1;
    if (r < 0.28) continue;
    const comp = { games: r > 0.6 ? r * 200 : 0, discord: r > 0.45 ? r * 90 : 0, spotify: r * 120, watch: r > 0.8 ? 60 : 0 };
    out.push({ date: ymd(d), ...comp, total: comp.games + comp.discord + comp.spotify + comp.watch });
  }
  return out.reverse();
}

const status: Status = {
  services: [
    { id: "game:eldenring.exe", kind: "game", label: "Elden Ring", detail: "Playing", mins: 42, summary: "Elden Ring (42m)" },
    { id: "call", kind: "call", label: "Discord voice call", detail: "In a call", mins: 75, summary: "Discord call (1h 15m)" },
    { id: "music", kind: "music", label: "Nightcall", detail: "Kavinsky", mins: null, summary: "♪ Nightcall - Kavinsky" },
    { id: "client", kind: "client", label: "Discord", detail: "App open", mins: 190, summary: "Discord open (3h 10m)" },
  ],
  now_playing: { title: "Nightcall", artist: "Kavinsky", source: "windows-media" },
  game: "Elden Ring", game_mins: 42, in_call: true, call_mins: 75, client_open: true, afk: false, paused_until: null, paused_mins: 0, warning: null };

// Preview helper: open the page with ?services=0..4 to see the sidebar in each state.
function curStatus(): Status {
  const n = new URLSearchParams(window.location.search).get("services");
  if (n == null) return status;
  const k = Math.max(0, Math.min(4, Number(n)));
  return { ...status, services: status.services.slice(0, k), now_playing: status.services.slice(0, k).some((x) => x.kind === "music") ? status.now_playing : null };
}

const delay = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 60));

/** Mirror of sidecar api.py `_apply_delta`: caps at the latest aired episode for airing shows. */
function adjustMock(it: WatchItem, delta: number) {
  if (it.media_type === "movie") throw new Error("Movies don't have episodes.");
  const total = it.total_episodes;
  const airing = !!it.airing;
  const latest = it.latest_aired ?? 0;
  const old = it.progress;
  let prog = Math.max(0, old + delta);
  const cap = airing && latest > 0 ? (total ? Math.min(total, latest) : latest) : total;
  if (cap != null) prog = Math.min(prog, cap);
  let status = it.status;
  if (delta > 0 && (status === "plan_to_watch" || status === "dropped") && prog > 0) status = "watching";
  if (delta < 0 && status === "completed" && (airing || !total || prog < total)) status = "watching";
  if (prog === 0 && status === "watching") status = "plan_to_watch";
  const wasCompleted = status === "completed";
  let completed = false;
  if (total != null && prog >= total && delta > 0 && !airing) {
    status = "completed";
    completed = !wasCompleted;
  }
  let latestAired = it.latest_aired;
  if (airing && prog > (latestAired ?? 0)) latestAired = prog;  // not started airing yet: don't contradict the user
  if (prog !== old || status !== it.status || latestAired !== it.latest_aired) {
    it.progress = prog; it.status = status; it.latest_aired = latestAired; it.updated_at = ago(0);
  }
  return { item: { ...it }, completed };
}

export async function mockRpc(method: string, p: Record<string, any>): Promise<any> {
  switch (method) {
    case "get_settings": return delay({ ...settings });
    case "set_settings": settings = { ...settings, ...Object.fromEntries(Object.entries(p).map(([k, v]) => [k, String(v)])) }; return delay({ ...settings });
    case "get_status": return delay(curStatus());
    case "set_pause": return delay({});
    case "get_home":
      return delay({
        stats: {
          watch: { episodes: 86, hours: 54.3, titles: watch.length, completed: 3, week_titles: 4 },
          games: { all: { s: 3600 * 199, n: 150 }, week: { s: 3600 * 11.5, n: 9 } },
          discord: { call_all: 3600 * 88, client_all: 3600 * 740, call_week: 3600 * 6, client_week: 3600 * 41 },
          spotify: { all_ms: 3600000 * 312, week_ms: 3600000 * 14, plays: 5120 },
        },
        heatmap: heat(),
        continue_watching: watch.filter((w) => w.status === "watching"),
        timeline: [
          { kind: "game", title: "VALORANT", at: ago(60), seconds: 7200 },
          { kind: "call", title: "Discord voice call", at: ago(70), seconds: 7800 },
          { kind: "watched", title: "Fight Club", at: ago(5000), seconds: null, media_type: "movie" },
          { kind: "game", title: "Elden Ring", at: ago(700), seconds: 12000 },
        ],
        first_run: false, status: curStatus(),
      });
    case "watchlist_list": {
      let items = watch.slice();
      if (p.q) items = items.filter((i) => i.title.toLowerCase().includes(String(p.q).toLowerCase()));
      if (p.media_type && p.media_type !== "all") items = items.filter((i) => i.media_type === p.media_type);
      if (p.status && p.status !== "all") items = items.filter((i) => i.status === p.status);
      if (p.genre && p.genre !== "all") items = items.filter((i) => (i.genres || "").includes(p.genre));
      if (p.year && p.year !== "all") items = items.filter((i) => String(i.release_year) === String(p.year));
      const dir = p.reverse ? -1 : 1;
      const rank = (w: WatchItem) => ({ watching: 0, plan_to_watch: 1, completed: 2, dropped: 3 }[w.status]);
      const trank = (w: WatchItem) => ({ movie: 0, series: 1, anime: 2 }[w.media_type]);
      const cmp: Record<string, (a: WatchItem, b: WatchItem) => number> = {
        title: (a, b) => dir * a.title.localeCompare(b.title),
        status: (a, b) => dir * (rank(a) - rank(b)),
        year: (a, b) => dir * ((b.release_year ?? 0) - (a.release_year ?? 0)),
        type: (a, b) => dir * (trank(a) - trank(b)),
        added: (a, b) => dir * b.updated_at.localeCompare(a.updated_at),
        modified: (a, b) => dir * b.updated_at.localeCompare(a.updated_at),
      };
      if (p.sort !== "manual") items.sort(cmp[p.sort] ?? cmp.modified);
      const limit = Number(p.limit ?? 20) || 20, offset = Number(p.offset ?? 0) || 0;
      return delay({ items: items.slice(offset, offset + limit), genres: ["Action", "Adventure", "Crime", "Drama", "Fantasy", "Sci-Fi", "Thriller"], years: [2024, 2023, 2022, 2011, 1999, 1998, 2008], total: items.length });
    }
    case "watchlist_match_ids": {
      // Shares the same filters as watchlist_list (its _watch_where in api.py).
      let items = watch.slice();
      if (p.q) items = items.filter((i) => i.title.toLowerCase().includes(String(p.q).toLowerCase()));
      if (p.media_type && p.media_type !== "all") items = items.filter((i) => i.media_type === p.media_type);
      if (p.status && p.status !== "all") items = items.filter((i) => i.status === p.status);
      if (p.genre && p.genre !== "all") items = items.filter((i) => (i.genres || "").includes(p.genre));
      if (p.year && p.year !== "all") items = items.filter((i) => String(i.release_year) === String(p.year));
      return delay({ ids: items.map((i) => i.id) });
    }
    case "watchlist_inc": {
      const it = watch.find((w) => w.id === p.id)!;
      return delay(adjustMock(it, 1));
    }
    case "watchlist_adjust": {
      const it = watch.find((w) => w.id === p.id)!;
      const delta = Number(p.delta);
      if (!Number.isInteger(delta) || delta === 0 || Math.abs(delta) > 1000) return delay(Promise.reject(new Error("Invalid episode change.")));
      return delay(adjustMock(it, delta));
    }
    case "watchlist_update": {
      const it = watch.find((w) => w.id === p.id)!;
      Object.assign(it, p); it.updated_at = ago(0);
      if (p.status === "completed" && it.total_episodes) it.progress = it.total_episodes;
      return delay({ ...it });
    }
    case "watchlist_details": {
      const q = new URLSearchParams(window.location.search);
      if (q.get("offline")) return delay({ state: "offline" });
      const it = watch.find((w) => w.id === p.id)!;
      if (q.get("notmdb") && !it.id.startsWith("anilist:")) return delay({ state: "needs_tmdb", message: "Details for movies and series come from TMDB. Turn on TMDB in Settings and add your API key." });
      const anime = it.id.startsWith("anilist:");
      const movie = it.media_type === "movie";
      return delay({
        state: "ok",
        details: {
          source: anime ? "anilist" : "tmdb",
          link: anime ? { label: "AniList", url: "https://anilist.co/anime/1" } : { label: "TMDB", url: "https://www.themoviedb.org/tv/1" },
          title: it.title, original_title: anime ? "葬送のフリーレン" : null,
          synopsis: anime ? "The demon king has been defeated, and the victorious hero party disbanded. Frieren, an elf mage who lives for centuries, sets out to understand the people she once travelled with.\n\nA quiet journey about time, memory and what we leave behind." : "A chemistry teacher diagnosed with cancer teams up with a former student to secure his family's future. A tense, darkly funny drama about choices and consequences.",
          genres: it.genres ? it.genres.split(", ") : [],
          score: anime ? 9.1 : 8.9, release_date: anime ? "2023-09-29" : "2008-01-20",
          status: it.airing ? "airing" : "finished", runtime_minutes: movie ? 139 : anime ? 24 : 47,
          episodes: movie ? null : { total: it.airing ? null : it.total_episodes, aired: it.latest_aired ?? it.total_episodes },
          next_episode: it.airing ? { number: (it.latest_aired ?? 0) + 1, air_date: anime ? "2026-12-20T15:30:00Z" : "2026-12-21" } : null,
          studios: anime ? ["MADHOUSE"] : ["Sony Pictures Television", "High Bridge"], countries: anime ? ["JP"] : ["US"],
          cast: anime ? [{ person: "Atsumi Tanezaki", role: "Frieren" }, { person: "Kana Ichinose", role: "Fern" }, { person: "Chiaki Kobayashi", role: "Stark" }] : [{ person: "Bryan Cranston", role: "Walter White" }, { person: "Aaron Paul", role: "Jesse Pinkman" }, { person: "Anna Gunn", role: "Skyler White" }],
          trailer_url: "https://www.youtube.com/watch?v=demo",
          anime: anime ? { format: "TV series", source: "Manga", season: "Fall 2023", romaji: "Sousou no Frieren", tags: ["Elf", "Magic", "Travel", "Female Protagonist"] } : null,
        },
      });
    }
    case "media_details": {
      const q = new URLSearchParams(window.location.search);
      if (q.get("offline")) return delay({ state: "offline" });
      const anime = String(p.id).startsWith("anilist:");
      if (q.get("notmdb") && !anime) return delay({ state: "needs_tmdb", message: "Details for movies and series come from TMDB. Turn on TMDB in Settings and add your API key." });
      const movie = String(p.id).startsWith("tmdb:movie:");
      return delay({
        state: "ok",
        details: {
          source: anime ? "anilist" : "tmdb",
          link: anime ? { label: "AniList", url: "https://anilist.co/anime/99" } : { label: "TMDB", url: movie ? "https://www.themoviedb.org/movie/99" : "https://www.themoviedb.org/tv/99" },
          title: anime ? "Frieren (demo anime)" : movie ? "Frieren: The Movie" : "Frieren (demo series)",
          original_title: anime ? "葬送のフリーレン" : null,
          synopsis: anime ? "The demon king has been defeated, and the victorious hero party disbanded. Frieren, an elf mage who lives for centuries, sets out to understand the people she once travelled with.\n\nA quiet journey about time, memory and what we leave behind." : "A chemistry teacher diagnosed with cancer teams up with a former student to secure his family's future. A tense, darkly funny drama about choices and consequences.",
          genres: ["Action", "Drama"],
          score: anime ? 9.1 : 8.9, release_date: anime ? "2023-09-29" : "2008-01-20",
          status: "finished", runtime_minutes: movie ? 139 : anime ? 24 : 47,
          episodes: movie ? null : { total: 12, aired: 12 },
          next_episode: null,
          studios: anime ? ["MADHOUSE"] : ["Sony Pictures Television", "High Bridge"], countries: anime ? ["JP"] : ["US"],
          cast: anime ? [{ person: "Atsumi Tanezaki", role: "Frieren" }, { person: "Kana Ichinose", role: "Fern" }, { person: "Chiaki Kobayashi", role: "Stark" }] : [{ person: "Bryan Cranston", role: "Walter White" }, { person: "Aaron Paul", role: "Jesse Pinkman" }, { person: "Anna Gunn", role: "Skyler White" }],
          trailer_url: "https://www.youtube.com/watch?v=demo",
          anime: anime ? { format: "TV series", source: "Manga", season: "Fall 2023", romaji: "Sousou no Frieren", tags: ["Elf", "Magic", "Travel", "Female Protagonist"] } : null,
        },
      });
    }
    case "watchlist_reorder": { const ids: string[] = p.ids; watch = [...ids.map((i) => watch.find((w) => w.id === i)!).filter(Boolean), ...watch.filter((w) => !ids.includes(w.id))]; return delay({ ok: true }); }
    case "watchlist_bulk": {
      if (p.action === "delete") { const n = watch.filter((w) => p.ids.includes(w.id)).length; watch = watch.filter((w) => !p.ids.includes(w.id)); return delay({ deleted: n }); }
      watch.filter((w) => p.ids.includes(w.id)).forEach((w) => { if (p.status) w.status = p.status; if ("rating" in p) w.rating = p.rating; });
      return delay({ updated: p.ids.length });
    }
    case "watchlist_refresh_one": {
      const it = watch.find((w) => w.id === p.id)!;
      if (it.airing) it.latest_aired = (it.latest_aired ?? 0) + 1;
      return delay({ item: { ...it }, result: it.airing ? "updated" : "unchanged", completed: false });
    }
    case "watchlist_delete": watch = watch.filter((w) => w.id !== p.id); return delay({ deleted: true });
    case "watchlist_add": watch.unshift({ ...(p.item as WatchItem), status: p.status, progress: 0, rating: null, local_poster_path: null, updated_at: ago(0) }); return delay({ added: true });
    case "search_media":
      return delay({ errors: [], results: [
        { id: "anilist:99", media_type: "anime", title: `${p.query} (demo result)`, genres: "Action, Drama", release_year: 2020, poster_url: null, total_episodes: 12 },
        { id: "tmdb:movie:99", media_type: "movie", title: `${p.query}: The Movie`, genres: "Adventure", release_year: 2019, poster_url: null, total_episodes: 1 },
      ] });
    case "test_tmdb": return delay({ ok: !!p.key, message: p.key ? "Connected to TMDB." : "Enter an API key first." });
    case "games_list": {
      let items = games.filter((g) => (p.status === "ignored" ? g.is_ignored : p.status === "all" ? true : !g.is_ignored));
      if (p.q) items = items.filter((g) => g.display_name.toLowerCase().includes(String(p.q).toLowerCase()));
      const dir = p.reverse ? -1 : 1;
      const cmp: Record<string, (a: GameRow, b: GameRow) => number> = {
        playtime: (a, b) => dir * (b.total_seconds - a.total_seconds),
        name: (a, b) => dir * a.display_name.localeCompare(b.display_name),
        last: (a, b) => dir * (b.last_played ?? "").localeCompare(a.last_played ?? ""),
        added: (a, b) => dir * b.first_seen_at.localeCompare(a.first_seen_at),
        platform: (a, b) => dir * (a.platform ?? "").localeCompare(b.platform ?? ""),
      };
      if (p.sort !== "manual") items = items.slice().sort(cmp[p.sort] ?? cmp.playtime);
      const limit = Number(p.limit ?? 20) || 20, offset = Number(p.offset ?? 0) || 0;
      return delay({ items: items.slice(offset, offset + limit).map((g) => ({ ...g })), all_games: games.filter((g) => !g.is_ignored).map((g) => ({ exe_name: g.exe_name, display_name: g.display_name })), ignored_count: games.filter((g) => g.is_ignored).length, total: items.length });
    }
    case "games_reorder": { const ids: string[] = p.ids; const picked = ids.map((i) => games.find((g) => g.exe_name === i)!).filter(Boolean); games.splice(0, games.length, ...picked, ...games.filter((g) => !ids.includes(g.exe_name))); return delay({ ok: true }); }
    case "game_set_cover": { const g = games.find((x) => x.exe_name === p.exe_name)!; g.cover_path = DEMO_COVER2; g.has_custom_cover = true; return delay({ cover_path: g.cover_path }); }
    case "game_clear_cover": { const g = games.find((x) => x.exe_name === p.exe_name)!; g.cover_path = null; g.has_custom_cover = false; return delay({ cover_path: null }); }
    case "game_refresh": { const g = games.find((x) => x.exe_name === p.exe_name)!; g.cover_path = DEMO_COVER2; g.has_custom_cover = false; return delay({ cover_path: g.cover_path, refreshed: true }); }
    case "game_update": {
      const g = games.find((x) => x.exe_name === p.exe_name);
      if (g) { if ("is_ignored" in p) g.hide_reason = "user"; Object.assign(g, p); }
      return delay({ updated: true });
    }
    case "game_merge": return delay({ merged: true });
    case "game_remove": {
      const g = games.find((x) => x.exe_name === p.exe_name);
      if (!g) throw new Error("Game not found.");
      if (p.never_again) g.is_ignored = 1;
      else games.splice(games.indexOf(g), 1); // sessions stay, so the next launch brings it back
      return delay({ removed: true, never_again: p.never_again ? 1 : 0 });
    }
    case "game_delete": {
      const idx = games.findIndex((x) => x.exe_name === p.exe_name);
      if (idx < 0) throw new Error("Game not found.");
      sessions = sessions.filter((s) => s.kind !== "game" || s.sub !== p.exe_name);
      games.splice(idx, 1);
      return delay({ deleted: true });
    }
    case "sessions_list": {
      // Mirrors api.sessions_list: month = YYYY-MM start-window, snapshot freezes
      // the set to started_at <= snapshot; new_count counts matching rows after it.
      let rows = sessions.filter((s) => (!p.kind || p.kind === "all" || s.kind === p.kind) && (!p.q || s.title.toLowerCase().includes(String(p.q).toLowerCase())));
      if (p.month) {
        const [y, m] = String(p.month).split("-").map(Number);
        if (y && m) {
          const start = `${p.month}-01T00:00:00Z`;
          const end = m === 12 ? `${y + 1}-01-01T00:00:00Z` : `${y}-${String(m + 1).padStart(2, "0")}-01T00:00:00Z`;
          rows = rows.filter((s) => s.started_at >= start && s.started_at < end);
        }
      }
      const total = rows.length;
      if (p.snapshot) {
        rows = rows.filter((s) => s.started_at <= p.snapshot);
      }
      const new_count = p.snapshot ? total - rows.length : 0;
      rows.sort((a, b) => (b.started_at + b.session_id).localeCompare(a.started_at + a.session_id));
      const limit = Number(p.limit ?? 25) || 25, offset = Number(p.offset ?? 0) || 0;
      return delay({ items: rows.slice(offset, offset + limit).map((s) => ({ ...s })), total: rows.length, new_count });
    }
    case "session_add": sessions.unshift({ kind: p.kind, session_id: String(Math.random()), title: p.display_name || p.exe_name || "Discord voice call", sub: p.exe_name || p.session_type, device_name: "DESKTOP-DEMO", started_at: p.started_at, ended_at: p.ended_at, duration_seconds: (Date.parse(p.ended_at) - Date.parse(p.started_at)) / 1000, is_manual: 1, active: false }); return delay({});
    case "session_update": { const s = sessions.find((x) => x.session_id === p.session_id); if (s) { s.started_at = p.started_at; s.ended_at = p.ended_at; s.duration_seconds = (Date.parse(p.ended_at) - Date.parse(p.started_at)) / 1000; s.is_manual = 1; } return delay({}); }
    case "sessions_bulk": {
      const ids = p.items.map((i: any) => i.session_id);
      if (p.action === "delete") sessions = sessions.filter((x) => !ids.includes(x.session_id));
      else sessions.filter((x) => ids.includes(x.session_id)).forEach((x) => { if (p.device_name) x.device_name = p.device_name; x.is_manual = 1; });
      return delay({ done: ids.length, skipped: 0 });
    }
    case "wrapped_stats":
      return delay({
        label: p.period === "year" ? String(p.year) : new Date(p.year, (p.month ?? 1) - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" }), period: p.period,
        games: { top: [{ name: "Elden Ring", secs: 3600 * 41, sessions: 12 }, { name: "VALORANT", secs: 3600 * 22, sessions: 31 }, { name: "Hades II", secs: 3600 * 9, sessions: 5 }], total_seconds: 3600 * 72 },
        calls: { seconds: 3600 * 19.5, count: 14 },
        music: { top_artists: [{ name: "Kavinsky", ms: 3600000 * 11, plays: 190 }], top_track: { name: "Nightcall", artist: "Kavinsky", plays: 31 }, ms: 3600000 * 48, plays: 780 },
        watched: { total: 6, by_type: { anime: 3, movie: 2, series: 1 }, titles: [{ title: "Frieren: Beyond Journey's End", media_type: "anime", rating: 10 }, { title: "Fight Club", media_type: "movie", rating: 9 }, { title: "Steins;Gate", media_type: "anime", rating: 9 }, { title: "The Matrix", media_type: "movie", rating: null }, { title: "Breaking Bad", media_type: "series", rating: 10 }] },
      });
    case "save_image": return delay({ path: p.path });
    case "session_delete": sessions = sessions.filter((s) => s.session_id !== p.session_id); return delay({});
    case "discord_stats":
      return delay({ call_total: 3600 * 88, client_total: 3600 * 740, call_count: 61, avg_daily_call: 5400, longest_call: 3600 * 5.5,
        daily: Array.from({ length: 30 }, (_, i) => ({ date: ymd(new Date(Date.now() - (29 - i) * 86400000)), call_seconds: Math.abs(Math.sin(i * 3.1)) * 9000, client_seconds: 20000 + Math.abs(Math.cos(i * 1.7)) * 30000 })) });
    case "spotify_stats":
      return delay({ total_ms: 3600000 * 312, plays: 5120, enabled: true, status: { connected: true, connect_phase: "connected", connect_message: "", redirect_uri: "http://127.0.0.1:8898/callback", last_sync: ago(12), last_error: null, last_added: 6 },
        top_tracks: [{ track_name: "Nightcall", artist_name: "Kavinsky", plays: 88, ms: 88 * 258000 }, { track_name: "Resonance", artist_name: "HOME", plays: 71, ms: 71 * 212000 }, { track_name: "A Real Hero", artist_name: "College, Electric Youth", plays: 64, ms: 64 * 267000 }],
        top_artists: [{ artist: "Kavinsky", plays: 210, ms: 210 * 240000 }, { artist: "HOME", plays: 190, ms: 190 * 200000 }, { artist: "Perturbator", plays: 150, ms: 150 * 280000 }],
        recent: [{ played_at: ago(20), track_name: "Nightcall", artist_name: "Kavinsky", duration_ms: 258000 }, { played_at: ago(25), track_name: "Resonance", artist_name: "HOME", duration_ms: 212000 }] });
    case "spotify_status": return delay({ connected: false, connect_phase: "idle", connect_message: "", redirect_uri: "http://127.0.0.1:8898/callback", last_sync: null, last_error: null, last_added: 0 });
    case "spotify_connect": return delay({ started: true });
    case "delete_all_data": watch = []; sessions = []; games.length = 0; return delay({ counts: {}, safety_backup: "demo" });
    case "inspect_import": return delay({ ok: true, kind: String(p.path).endsWith(".json") ? "json" : "db" });
    default: return delay({});
  }
}
