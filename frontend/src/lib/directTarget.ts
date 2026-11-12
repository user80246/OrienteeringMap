// Home-route decision for the local edition: opening the app should
// land directly in the editor — on the map the user was last working
// on — never on a login page or (when there is anything to open) a
// map list. Pure functions over the map list so the whole decision
// is unit-testable; Landing supplies the live data.
//
// The list arrives sorted by updated_at desc (GET /maps), so
// maps[0] is the most recently touched map: on a first run that is
// the seeded sample map (the only map there is); with a copied-in
// library it is the user's own latest map.

import type { MapSummary } from "./types";

type MapListLike = Pick<MapSummary, "id">;

/** Id of the map to open directly, or null when the library is
 *  empty (the caller then falls back to the map list). A recorded
 *  last-opened id wins while that map still exists; a stale record
 *  (map since deleted) falls through to the most recent map. */
export function pickDirectTargetId(
  maps: readonly MapListLike[],
  lastMapId: string | null,
): string | null {
  if (maps.length === 0) return null;
  if (lastMapId && maps.some((m) => m.id === lastMapId)) return lastMapId;
  return maps[0].id;
}

/** Route for the local home redirect: the editor for the picked
 *  map, or the map list when there is nothing to open. */
export function directTargetPath(
  maps: readonly MapListLike[],
  lastMapId: string | null,
): string {
  const id = pickDirectTargetId(maps, lastMapId);
  return id ? `/maps/${id}` : "/maps";
}
