/**
 * Finished-sheet geometry operations (local v1.9, station 4 版面设计).
 *
 * Lijian's layout doctrine, settled 2026-11-11: the PAPER adapts to
 * the map, never the other way round. Two whole-document transforms
 * implement it, both RIGID — neither ever rescales anything, so the
 * printed scale stays truthful by construction:
 *
 *  - swapPaperOrientation: portrait ⇄ landscape. The content keeps
 *    its exact size and its position relative to the sheet centre;
 *    layout furniture is stored as sheet fractions and rides along.
 *  - rotateMapBody: turn the whole map body (base image + surveyed
 *    features + course + whiteout + photo markers) by an angle
 *    about the sheet centre, for elongated / irregular areas that
 *    cannot fit with north lines flush to the paper edge (his
 *    Ribeira Brava precedent). The north lines and arrow are baked
 *    into the base image, so they turn with it and stay truthful;
 *    furniture is NOT touched and stays paper-aligned.
 *
 * After either op the content is re-centred on the sheet by pure
 * translation when its bounding box sits off-centre; if the box
 * still exceeds the paper, overflowOf() reports it and the panel
 * warns — the remedy offered is a different paper, never a silent
 * shrink.
 */
import { basePlacementRect, placementQuad, rotatePt, rotationOf, transformForPlacement } from "./basePlacement";
import {
  baseNaturalOf,
  IDENTITY_BASE_TRANSFORM,
  photosOf,
  whiteoutStrokesOf,
  type BaseNatural,
  type MapDoc,
  type Pt,
} from "./types";

export interface SheetBBox {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

function natOf(doc: MapDoc, nat?: BaseNatural | null): BaseNatural | null {
  return nat ?? baseNaturalOf(doc);
}

/** Bounding box of everything that belongs to the map body. */
export function contentBBox(doc: MapDoc, nat?: BaseNatural | null): SheetBBox | null {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const eat = (x: number, y: number) => {
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  };
  for (const f of doc.features) for (const p of f.points) eat(p[0], p[1]);
  for (const c of doc.controls) eat(c.x, c.y);
  for (const s of whiteoutStrokesOf(doc)) for (const p of s.points) eat(p[0], p[1]);
  for (const ph of photosOf(doc)) if (ph.x != null && ph.y != null) eat(ph.x, ph.y);
  const n = natOf(doc, nat);
  if (doc.base_image && n) {
    const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
    for (const p of placementQuad({ width: doc.width, height: doc.height }, bt, n)) eat(p.x, p.y);
  }
  if (minX === Infinity) return null;
  return { minX, minY, maxX, maxY };
}

/** How far the map body sticks out past each paper edge (sheet
 *  units), or null when it fits (1-unit tolerance). */
export function overflowOf(doc: MapDoc, nat?: BaseNatural | null): { left: number; top: number; right: number; bottom: number } | null {
  const b = contentBBox(doc, nat);
  if (!b) return null;
  const o = {
    left: Math.max(0, -b.minX),
    top: Math.max(0, -b.minY),
    right: Math.max(0, b.maxX - doc.width),
    bottom: Math.max(0, b.maxY - doc.height),
  };
  return o.left > 1 || o.top > 1 || o.right > 1 || o.bottom > 1 ? o : null;
}

function translateDoc(doc: MapDoc, tx: number, ty: number): MapDoc {
  if (Math.abs(tx) < 0.01 && Math.abs(ty) < 0.01) return doc;
  const mv = (p: Pt): Pt => [p[0] + tx, p[1] + ty];
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
  return {
    ...doc,
    features: doc.features.map((f) => ({ ...f, points: f.points.map(mv) })),
    controls: doc.controls.map((c) => ({ ...c, x: c.x + tx, y: c.y + ty })),
    whiteout_strokes: whiteoutStrokesOf(doc).map((s) => ({ ...s, points: s.points.map(mv) })),
    photos: photosOf(doc).map((ph) => (ph.x != null && ph.y != null ? { ...ph, x: ph.x + tx, y: ph.y + ty } : ph)),
    base_transform: { ...bt, dx: bt.dx + tx, dy: bt.dy + ty },
  };
}

/** Re-centre the map body on the sheet by translation only. */
function recentre(doc: MapDoc, nat?: BaseNatural | null): MapDoc {
  const b = contentBBox(doc, nat);
  if (!b) return doc;
  const tx = doc.width / 2 - (b.minX + b.maxX) / 2;
  const ty = doc.height / 2 - (b.minY + b.maxY) / 2;
  if (Math.abs(tx) < 0.5 && Math.abs(ty) < 0.5) return doc;
  return translateDoc(doc, tx, ty);
}

/**
 * Rotate the whole map body by `deltaDeg` (clockwise on the page)
 * about the sheet centre, then re-centre by translation. The base
 * image itself is turned by the renderer via base_transform.rotation;
 * every vector layer is baked by the same angle here, so the two
 * stay in lockstep. Scale is never touched.
 */
export function rotateMapBody(doc: MapDoc, deltaDeg: number, nat?: BaseNatural | null): MapDoc {
  if (!deltaDeg) return doc;
  const centre = { x: doc.width / 2, y: doc.height / 2 };
  const rp = (p: Pt): Pt => {
    const q = rotatePt({ x: p[0], y: p[1] }, centre, deltaDeg);
    return [q.x, q.y];
  };
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
  let rot = rotationOf(bt) + deltaDeg;
  while (rot > 180) rot -= 360;
  while (rot <= -180) rot += 360;
  const rotated: MapDoc = {
    ...doc,
    features: doc.features.map((f) => ({ ...f, points: f.points.map(rp) })),
    controls: doc.controls.map((c) => {
      const q = rotatePt({ x: c.x, y: c.y }, centre, deltaDeg);
      return { ...c, x: q.x, y: q.y };
    }),
    whiteout_strokes: whiteoutStrokesOf(doc).map((s) => ({ ...s, points: s.points.map(rp) })),
    photos: photosOf(doc).map((ph) => {
      if (ph.x == null || ph.y == null) return ph;
      const q = rotatePt({ x: ph.x, y: ph.y }, centre, deltaDeg);
      return { ...ph, x: q.x, y: q.y };
    }),
    base_transform: { ...bt, rotation: rot },
  };
  return recentre(rotated, nat);
}

/**
 * Change the paper to an arbitrary size (v1.12: paper and scale are
 * independent settings — Lijian: 「纸张大小和比例尺关系要分开」).
 * Only the frame changes: the content keeps its exact size and its
 * offset from the sheet centre, the base image keeps its exact
 * rendered size (its transform is re-anchored on the new sheet —
 * letting the meet fit re-size it would silently change the map's
 * scale, which is exactly what must not happen), and doc.scale is
 * not touched. If the content no longer fits, overflowOf() reports
 * it and the panels warn; nothing is ever shrunk to fit.
 */
export function resizePaper(doc: MapDoc, newW: number, newH: number, nat?: BaseNatural | null): MapDoc {
  const W = doc.width;
  const H = doc.height;
  if (W === newW && H === newH) return doc;
  const tx = (newW - W) / 2;
  const ty = (newH - H) / 2;
  let out = translateDoc({ ...doc, width: newW, height: newH }, tx, ty);
  const n = natOf(doc, nat);
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
  if (doc.base_image && n) {
    const oldRect = basePlacementRect({ width: W, height: H }, bt, n);
    const placed = transformForPlacement({ width: newW, height: newH }, { x: oldRect.x + tx, y: oldRect.y + ty, w: oldRect.w }, n);
    out = { ...out, base_transform: { ...placed, rotation: rotationOf(bt) } };
  }
  return out;
}

/** Swap the paper between portrait and landscape (same discipline
 *  as resizePaper: content size and scale untouched). */
export function swapPaperOrientation(doc: MapDoc, nat?: BaseNatural | null): MapDoc {
  if (doc.width === doc.height) return doc;
  return resizePaper(doc, doc.height, doc.width, nat);
}

/**
 * Change the map's scale (v1.12, the deliberate counterpart of
 * resizePaper): the PAPER does not change; the whole map BODY —
 * base image placement, features, controls, whiteout, photo
 * markers — is scaled rigidly about the sheet centre by
 * oldScale/newScale, so the drawing's true scale becomes the new
 * value. Before v1.12 the scale selectors only rewrote the doc's
 * scale NUMBER, leaving a drawing whose real scale no longer
 * matched its badge. Layout furniture is paper furniture and is
 * not scaled. Rotation is preserved (a uniform scale about the
 * centre commutes with the baked rotation).
 */
/** Standard finished-sheet scales — the snap stops for the
 *  station-4 drag-resize (local v1.25). Mirrors the scale list the
 *  map-settings selector offers. */
export const STANDARD_SCALES = [3000, 4000, 5000, 7500, 10000, 12500, 15000];

/** The standard scale nearest to `scale` when it is within `tol`
 *  (relative) of it, else null — the drag-resize snap test. */
export function snapToStandardScale(scale: number, tol = 0.03): number | null {
  let best: number | null = null;
  let bestRel = Infinity;
  for (const s of STANDARD_SCALES) {
    const rel = Math.abs(scale - s) / s;
    if (rel < bestRel) {
      bestRel = rel;
      best = s;
    }
  }
  return best !== null && bestRel <= tol ? best : null;
}

/**
 * The scale 「适配纸面」 (fit-to-paper, local v1.25) would produce:
 * the map body scaled rigidly so its bounding box just fills the
 * paper inside `marginUnits` on every side. Null when there is no
 * map body or the paper has no room inside the margins.
 */
export function fitScaleForPaper(doc: MapDoc, marginUnits: number, nat?: BaseNatural | null): number | null {
  const b = contentBBox(doc, nat);
  if (!b) return null;
  const bw = b.maxX - b.minX;
  const bh = b.maxY - b.minY;
  if (bw <= 0 || bh <= 0) return null;
  const availW = doc.width - 2 * marginUnits;
  const availH = doc.height - 2 * marginUnits;
  if (availW <= 0 || availH <= 0) return null;
  const f = Math.min(availW / bw, availH / bh);
  if (!Number.isFinite(f) || f <= 0) return null;
  return Math.max(100, Math.round(doc.scale / f));
}

/**
 * Fit the map body to the paper (local v1.25): an explicit,
 * one-click rescaleMapBody to fitScaleForPaper, then re-centred by
 * translation. Like every scale change this rewrites doc.scale, so
 * the scale value, scale bar and footer stay truthful — the fit is
 * a scale change the mapper asked for, never a silent shrink.
 */
export function fitMapBodyToPaper(doc: MapDoc, marginUnits = 50, nat?: BaseNatural | null): MapDoc {
  const target = fitScaleForPaper(doc, marginUnits, nat);
  if (target === null) return doc;
  return recentre(rescaleMapBody(doc, target, nat), nat);
}

export function rescaleMapBody(doc: MapDoc, newScale: number, nat?: BaseNatural | null): MapDoc {
  if (!newScale || newScale <= 0 || newScale === doc.scale) return doc;
  const r = doc.scale / newScale;
  const cx = doc.width / 2;
  const cy = doc.height / 2;
  const sp = (p: Pt): Pt => [cx + (p[0] - cx) * r, cy + (p[1] - cy) * r];
  let out: MapDoc = {
    ...doc,
    scale: newScale,
    features: doc.features.map((f) => ({ ...f, points: f.points.map(sp) })),
    controls: doc.controls.map((c) => {
      const q = sp([c.x, c.y]);
      return { ...c, x: q[0], y: q[1] };
    }),
    whiteout_strokes: whiteoutStrokesOf(doc).map((s) => ({ ...s, points: s.points.map(sp) })),
    photos: photosOf(doc).map((ph) => {
      if (ph.x == null || ph.y == null) return ph;
      const q = sp([ph.x, ph.y]);
      return { ...ph, x: q[0], y: q[1] };
    }),
  };
  const n = natOf(doc, nat);
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
  if (doc.base_image && n) {
    const oldRect = basePlacementRect(doc, bt, n);
    const newRect = {
      x: cx + (oldRect.x - cx) * r,
      y: cy + (oldRect.y - cy) * r,
      w: oldRect.w * r,
    };
    const placed = transformForPlacement(doc, newRect, n);
    out = { ...out, base_transform: { ...placed, rotation: rotationOf(bt) } };
  }
  return out;
}
