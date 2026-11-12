// Persistence for the editor's current pipeline station
// (sessionStorage). Opening a map file lands the user back on the
// station they were working in instead of resetting to station 1 —
// the station survives the route change to the imported map and any
// in-session navigation. Session-scoped on purpose: a fresh browser
// session still starts at station 1.

import type { Station } from "@/components/editor/StationStepper";

export const STATION_STORAGE_KEY = "orimap:station";

type StorageLike = Pick<Storage, "getItem" | "setItem">;

function defaultStorage(): StorageLike | null {
  try {
    return typeof sessionStorage !== "undefined" ? sessionStorage : null;
  } catch {
    return null;
  }
}

export function loadStation(storage: StorageLike | null = defaultStorage()): Station {
  try {
    const v = Number(storage?.getItem(STATION_STORAGE_KEY));
    return v === 1 || v === 2 || v === 3 || v === 4 ? (v as Station) : 1;
  } catch {
    return 1;
  }
}

export function saveStation(station: Station, storage: StorageLike | null = defaultStorage()): void {
  try {
    storage?.setItem(STATION_STORAGE_KEY, String(station));
  } catch {
    // Storage unavailable (private mode, SSR): the station simply
    // stays session-state-only.
  }
}
