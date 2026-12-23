import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { Status } from "./types";
import { mockRpc } from "./mock";

export const isTauri = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

/** Call a method on the Python worker (through the Rust host). */
export async function rpc<T = any>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  if (!isTauri()) return (await mockRpc(method, params)) as T; // browser preview / UI development
  try {
    return await invoke<T>("rpc", { method, params });
  } catch (e) {
    throw new Error(errMsg(e));
  }
}

export function errMsg(e: unknown): string {
  if (typeof e === "string") return e;
  if (e instanceof Error) return e.message;
  return "Something went wrong.";
}

export function onStatus(cb: (s: Status) => void): () => void {
  if (!isTauri()) return () => {};
  let un: (() => void) | undefined;
  let cancelled = false;
  listen<Status>("worker-status", (e) => cb(e.payload)).then((f) => {
    if (cancelled) f();
    else un = f;
  });
  return () => {
    cancelled = true;
    un?.();
  };
}

export function onWorkerFailed(cb: () => void): () => void {
  if (!isTauri()) return () => {};
  let un: (() => void) | undefined;
  let cancelled = false;
  listen("worker-failed", () => cb()).then((f) => {
    if (cancelled) f();
    else un = f;
  });
  return () => {
    cancelled = true;
    un?.();
  };
}

export async function readPoster(path: string): Promise<string> {
  return invoke<string>("read_poster", { path });
}