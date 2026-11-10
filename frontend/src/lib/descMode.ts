// Shared 图形/文字 mode for the control description table. Module-level
// store (not component state) so every DescriptionSheet instance - the
// inspector panel, the landing preview and the hidden print area - renders
// in the same mode, and the printed table matches what the user picked.

import { useSyncExternalStore } from "react";

export type DescMode = "pictorial" | "text";

let mode: DescMode = "pictorial";
const listeners = new Set<() => void>();

export function getDescMode(): DescMode {
  return mode;
}

export function setDescMode(next: DescMode): void {
  if (next === mode) return;
  mode = next;
  listeners.forEach((fn) => fn());
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export function useDescMode(): [DescMode, (m: DescMode) => void] {
  return [useSyncExternalStore(subscribe, getDescMode, getDescMode), setDescMode];
}
