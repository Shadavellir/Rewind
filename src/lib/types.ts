export type MediaType = "movie" | "series" | "anime";
export type WatchStatus = "plan_to_watch" | "watching" | "completed" | "dropped";

export interface WatchItem {
  id: string;
  media_type: MediaType;
  title: string;
  genres: string | null;
  release_year: number | null;
  poster_url: string | null;
  local_poster_path: string | null;
  status: WatchStatus;
  progress: number;
  total_episodes: number | null;
  rating: number | null;
  airing: number | null;
  latest_aired: number | null;
  next_air_at: string | null;
  sort_order?: number | null;
  updated_at: string;
}

export interface SearchResult {
  id: string;
  media_type: MediaType;
  title: string;
  genres: string;
  release_year: number | null;
  poster_url: string | null;
  total_episodes: number | null;
  airing?: number;
  latest_aired?: number | null;
  next_air_at?: string | null;
  next_episode?: {
    number: number | null;
    air_date: string | null;
  };
}

export interface ServiceInfo {
  id: string;
  kind: "game" | "call" | "music" | "client";
  label: string;
  detail: string;
  mins: number | null;
  summary: string;
}

export interface NowPlaying {
  title: string;
  artist: string;
  source: "windows-media" | "window-title";
}

export interface Status {
  type?: "status";
  services: ServiceInfo[];
  now_playing: NowPlaying | null;
  game: string | null;
  game_mins: number;
  in_call: boolean;
  call_mins: number;
  client_open: boolean;
  afk: boolean;
  paused_until: string | null;
  paused_mins: number;
  warning: string | null;
}

export type Settings = Record<string, string>;

export interface HeatDay {
  date: string;
  games: number;
  discord: number;
  spotify: number;
  watch: number;
  total: number;
}

export interface TimelineEntry {
  kind: "game" | "call" | "watched";
  title: string;
  at: string;
  seconds: number | null;
  media_type?: MediaType;
}

export interface HomeData {
  stats: {
    watch: { episodes: number; hours: number; titles: number; completed: number; week_titles: number };
    games: { all: { s: number; n: number }; week: { s: number; n: number } };
    discord: { call_all: number; client_all: number; call_week: number; client_week: number };
    spotify: { all_ms: number; week_ms: number; plays: number };
  };
  heatmap: HeatDay[];
  continue_watching: WatchItem[];
  timeline: TimelineEntry[];
  first_run: boolean;
  status: Status | null;
}

export interface GameRow {
  exe_name: string;
  display_name: string;
  platform: string | null;
  genres: string | null;
  release_year: number | null;
  first_seen_at: string;
  is_ignored: number;
  /** 'user' = hidden on purpose, 'not_a_game' = rejected false positive */
  hide_reason: string;
  total_seconds: number;
  session_count: number;
  last_played: string | null;
  cover_path: string | null;
  has_custom_cover: boolean;
}

/** A candidate game found outside any known library, waiting for a one-time
 *  Track / Ignore decision in the Games tab. */
export interface PendingGame {
  exe_name: string;
  display_name: string;
  hint: string | null;
  first_seen_at: string;
  running: boolean;
}

export interface SessionRow {
  kind: "game" | "discord";
  session_id: string;
  title: string;
  sub: string;
  device_name: string;
  started_at: string;
  ended_at: string;
  duration_seconds: number;
  is_manual: number;
  active: boolean;
}

/** Every list endpoint pages server-side: the full filtered set is counted in the
 * database and only the requested slice comes back. */
export interface Paged<T> {
  items: T[];
  total: number;
}

/** Sessions log is snapshot-frozen: `new_count` is how many matching rows appeared
 * after the browse started, which drives the "new sessions" refresh prompt. */
export interface SessionsPage extends Paged<SessionRow> {
  new_count: number;
}

export interface SpotifyStatus {
  connected: boolean;
  connect_phase: "idle" | "waiting" | "connected" | "error";
  connect_message: string;
  redirect_uri: string;
  last_sync: string | null;
  last_error: string | null;
  last_added: number;
}

export interface AdjustResult {
  item: WatchItem;
  completed: boolean;
}

export interface WrappedStats {
  label: string;
  period: "month" | "year";
  games: { top: { name: string; secs: number; sessions: number }[]; total_seconds: number };
  calls: { seconds: number; count: number };
  music: { top_artists: { name: string; ms: number; plays: number }[]; top_track: { name: string; artist: string; plays: number } | null; ms: number; plays: number };
  watched: { total: number; by_type: Record<string, number>; titles: { title: string; media_type: MediaType; rating: number | null }[] };
}

/** Live title details (never saved). Movies, series and anime all use exactly this shape. */
export interface WatchDetails {
  source: "anilist" | "tmdb";
  link: { label: string; url: string };
  title: string | null;
  original_title: string | null;
  synopsis: string | null;
  genres: string[];
  score: number | null;
  release_date: string | null;
  status: "finished" | "airing" | "upcoming" | "cancelled" | "hiatus" | null;
  runtime_minutes: number | null;
  episodes: { total: number | null; aired: number | null } | null;
  next_episode: { number: number | null; air_date: string } | null;
  studios: string[];
  countries: string[];
  cast: { person: string; role: string | null }[];
  trailer_url: string | null;
  /** The only part that can differ: things only AniList has. */
  anime: { format: string | null; source: string | null; season: string | null; romaji: string | null; tags: string[] } | null;
}

export type DetailsResponse =
  | { state: "ok"; details: WatchDetails }
  | { state: "offline" }
  | { state: "needs_tmdb"; message: string }
  | { state: "error"; message: string };
