import { createContext, useContext } from "react";
import type { Settings, Status } from "./types";

export type TabId = "home" | "watchlist" | "games" | "social" | "sessions" | "settings";

export interface AppCtx {
  settings: Settings;
  saveSettings: (patch: Record<string, string | number | boolean>) => Promise<void>;
  status: Status | null;
  go: (tab: TabId) => void;
  toast: (message: string, kind?: "info" | "error" | "success") => void;
  openAddMedia: () => void;
}

export const AppContext = createContext<AppCtx | null>(null);

export function useApp(): AppCtx {
  const c = useContext(AppContext);
  if (!c) throw new Error("AppContext missing");
  return c;
}
