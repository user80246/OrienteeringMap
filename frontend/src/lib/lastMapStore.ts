// Persistence for the most recently opened map (localStorage, so it
// survives full browser restarts — deliberately unlike the station,
// which stays session-scoped in stationStore.ts). The local
// edition's home redirect (Landing + lib/directTarget.ts) uses it to
// land the user back in the map they were last editing instead of a
// login page or a map list.

export const LAST_MAP_STORAGE_KEY = "orimap:lastMap";

type StorageLike = Pick<Storage, "getItem" | "setItem">;

function defaultStorage(): StorageLike | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage : null;
  } catch {
    return null;
  }
}

export function loadLastMapId(storage: StorageLike | null = defaultStorage()): string | null {
  try {
    const v = storage?.getItem(LAST_MAP_STORAGE_KEY);
    return v ? v : null;
  } catch {
    return null;
  }
}

export function saveLastMapId(id: string, storage: StorageLike | null = defaultStorage()): void {
  try {
    if (id) storage?.setItem(LAST_MAP_STORAGE_KEY, id);
  } catch {
    // Storage unavailable (private mode): the home redirect simply
    // falls back to the most recently updated map.
  }
}
