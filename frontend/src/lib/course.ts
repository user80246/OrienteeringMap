import type { Control, Pt } from "@/lib/types";

export const U_PER_MM = 5;
export const COURSE_RADIUS = { start: 20, control: 15, finish: 17.5 } as const;

/** Start → controls (array order) → finish. */
export function courseSequence(controls: Control[]): Control[] {
  const start = controls.find((c) => c.kind === "start");
  const finish = controls.find((c) => c.kind === "finish");
  const mids = controls.filter((c) => c.kind === "control");
  return [...(start ? [start] : []), ...mids, ...(finish ? [finish] : [])];
}

export function controlNumbers(controls: Control[]): Record<string, number> {
  const out: Record<string, number> = {};
  controls.filter((c) => c.kind === "control").forEach((c, i) => (out[c.id] = i + 1));
  return out;
}

export function unitsToMeters(units: number, scale: number): number {
  return ((units / U_PER_MM) * scale) / 1000;
}

export interface Leg {
  from: Control;
  to: Control;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  visible: boolean;
}

export function courseLegs(controls: Control[]): Leg[] {
  const seq = courseSequence(controls);
  const legs: Leg[] = [];
  for (let i = 0; i < seq.length - 1; i++) {
    const a = seq[i];
    const b = seq[i + 1];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy);
    const ra = COURSE_RADIUS[a.kind] + 3;
    const rb = COURSE_RADIUS[b.kind] + 3;
    const ux = len ? dx / len : 0;
    const uy = len ? dy / len : 0;
    legs.push({
      from: a,
      to: b,
      x1: a.x + ux * ra,
      y1: a.y + uy * ra,
      x2: b.x - ux * rb,
      y2: b.y - uy * rb,
      visible: len > ra + rb,
    });
  }
  return legs;
}

export function courseLengthMeters(controls: Control[], scale: number): number {
  const seq = courseSequence(controls);
  let u = 0;
  for (let i = 0; i < seq.length - 1; i++) u += Math.hypot(seq[i + 1].x - seq[i].x, seq[i + 1].y - seq[i].y);
  return unitsToMeters(u, scale);
}

export function nextControlCode(controls: Control[]): number {
  return Math.max(30, ...controls.map((c) => c.code ?? 0)) + 1;
}

export function formatDistance(m: number): string {
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

/* ---- Draft drawing helpers (Editor) ---------------------------------------
   Shared by every line/area symbol, click-by-click and freehand alike:
   the finish step drops points that sit within `tol` sheet units of the
   previous kept point (this also absorbs the duplicate point a
   double-click adds on its second click), and an area needs at least 3
   surviving points to close into a polygon (a line needs 2). Extracted
   as pure functions so scripts/prove-phase-h.test.tsx can pin the
   behaviour for every area symbol. */
export function cleanDraftPoints(pts: Pt[], tol: number): Pt[] {
  const clean: Pt[] = [];
  for (const p of pts) {
    const last = clean[clean.length - 1];
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > tol) clean.push(p);
  }
  return clean;
}

export function draftMinPoints(kind: "point" | "line" | "area" | "text"): number {
  return kind === "area" ? 3 : 2;
}
