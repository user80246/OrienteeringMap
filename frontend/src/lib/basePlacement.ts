/**
 * Base-image placement geometry (local v1.4 · 回程自动对齐).
 *
 * All values are in SHEET UNITS — the app's paper coordinates used by
 * features, controls and base_transform alike (U_PER_MM = 5 units per
 * millimetre; divide by U_PER_MM for mm). Nothing here knows about
 * pixels on screen or geographic coordinates: the OOM round trip is
 * aligned purely by "the new picture takes the old picture's place on
 * the sheet", which is exact for an uncropped full-sheet export.
 *
 * Rendering ground truth (MapSheet.tsx): the underlay <image> spans
 * the whole sheet with preserveAspectRatio="xMidYMid meet", and the
 * calibration transform T(dx, dy) ∘ S(scale about the sheet centre)
 * is applied on top. The functions below are that formula and its
 * inverse — the editor's calibration-frame overlay uses
 * basePlacementRect too, so what is computed here is what is drawn.
 */
import { IDENTITY_BASE_TRANSFORM, type BaseTransform } from "./types";

/** A rectangle on the sheet: origin (top-left) + size, in sheet units. */
export interface SheetRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface SheetSize {
  width: number;
  height: number;
}

/** An image's intrinsic pixel size (only its aspect ratio matters). */
export interface NaturalSize {
  w: number;
  h: number;
}

function assertNatural(nat: NaturalSize): void {
  if (!(nat.w > 0) || !(nat.h > 0)) throw new RangeError(`invalid natural size ${nat.w}x${nat.h}`);
}

/**
 * Where an image sits with the identity transform: the meet fit
 * inside the sheet, centred — exactly what the renderer's
 * preserveAspectRatio="xMidYMid meet" produces.
 */
export function meetFitRect(sheet: SheetSize, nat: NaturalSize): SheetRect {
  assertNatural(nat);
  const fit = Math.min(sheet.width / nat.w, sheet.height / nat.h);
  const w = nat.w * fit;
  const h = nat.h * fit;
  return { x: (sheet.width - w) / 2, y: (sheet.height - h) / 2, w, h };
}

/**
 * The current underlay's placement rect: meet fit, then the
 * calibration transform (translation outermost, scale about the
 * sheet centre) — the same arithmetic as the renderer's SVG
 * transform string and the editor's calibration frame.
 */
export function basePlacementRect(sheet: SheetSize, bt: BaseTransform, nat: NaturalSize): SheetRect {
  const fit = meetFitRect(sheet, nat);
  const cx = sheet.width / 2;
  const cy = sheet.height / 2;
  return {
    x: cx + (fit.x - cx) * bt.scale + bt.dx,
    y: cy + (fit.y - cy) * bt.scale + bt.dy,
    w: fit.w * bt.scale,
    h: fit.h * bt.scale,
  };
}

/**
 * Inverse of basePlacementRect, anchored by top-left + width: the
 * base_transform that renders an image of natural size `nat` with
 * its rect's top-left at (target.x, target.y) and its width equal
 * to target.w. The scale is uniform, so the rendered height always
 * follows the image's own aspect ratio — an image is NEVER stretched
 * non-uniformly; when the target's aspect differs from the image's,
 * the height simply lands wherever the aspect puts it.
 */
export function transformForPlacement(
  sheet: SheetSize,
  target: { x: number; y: number; w: number },
  nat: NaturalSize,
): BaseTransform {
  const fit = meetFitRect(sheet, nat);
  const scale = target.w / fit.w;
  const cx = sheet.width / 2;
  const cy = sheet.height / 2;
  return {
    dx: target.x - cx - (fit.x - cx) * scale,
    dy: target.y - cy - (fit.y - cy) * scale,
    scale,
  };
}

/** The map-body rotation stored in a calibration, 0 when unset. */
export function rotationOf(bt: BaseTransform): number {
  return bt.rotation ?? 0;
}

/**
 * Rotate a sheet point by `deg` about `centre`. Sheet coordinates
 * are y-down (SVG), so a positive angle turns the point CLOCKWISE
 * on the page — the same sense as SVG's rotate() and as the
 * renderer's base-image transform.
 */
export function rotatePt(p: { x: number; y: number }, centre: { x: number; y: number }, deg: number): { x: number; y: number } {
  if (!deg) return { x: p.x, y: p.y };
  const rad = (deg * Math.PI) / 180;
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  const dx = p.x - centre.x;
  const dy = p.y - centre.y;
  return { x: centre.x + dx * cos - dy * sin, y: centre.y + dx * sin + dy * cos };
}

/**
 * The underlay's placement as a (possibly rotated) quad: the four
 * corners of basePlacementRect turned by the stored rotation about
 * the sheet centre — exactly where the rendered image's corners
 * land. The 图白 frame mask (MapSheet) and the station-4 overflow
 * check (lib/sheetOps) both read this.
 */
export function placementQuad(sheet: SheetSize, bt: BaseTransform, nat: NaturalSize): { x: number; y: number }[] {
  const r = basePlacementRect(sheet, bt, nat);
  const centre = { x: sheet.width / 2, y: sheet.height / 2 };
  const rot = rotationOf(bt);
  return [
    { x: r.x, y: r.y },
    { x: r.x + r.w, y: r.y },
    { x: r.x + r.w, y: r.y + r.h },
    { x: r.x, y: r.y + r.h },
  ].map((p) => rotatePt(p, centre, rot));
}

/** Aspect-ratio mismatch beyond this fraction triggers the warning branch. */
export const ASPECT_TOLERANCE = 0.01;

export type ReturnAlignMode =
  /** New image's aspect matches the old placement: it inherits the rect exactly. */
  | "inherit"
  /** Aspect differs by >1% (the export was probably cropped in OOM):
   *  anchored by width at the old rect's top-left; height follows aspect. */
  | "width-anchor"
  /** No previous underlay: span the full paper width, centred vertically. */
  | "fallback";

export interface ReturnAlignPlan {
  transform: BaseTransform;
  mode: ReturnAlignMode;
  /** |newAspect − rectAspect| / rectAspect; null in fallback mode. */
  aspectDelta: number | null;
}

/**
 * Plan a 回程对齐 import: given the sheet, the OLD underlay's
 * placement rect (null when the document has no underlay yet) and
 * the NEW image's natural size, produce the base_transform the new
 * image must start from so it lands where the old one was.
 */
export function planBaseReturn(sheet: SheetSize, oldRect: SheetRect | null, newNat: NaturalSize): ReturnAlignPlan {
  assertNatural(newNat);
  if (!oldRect) {
    const h = (sheet.width * newNat.h) / newNat.w;
    const transform = transformForPlacement(sheet, { x: 0, y: (sheet.height - h) / 2, w: sheet.width }, newNat);
    return { transform, mode: "fallback", aspectDelta: null };
  }
  const rectAspect = oldRect.w / oldRect.h;
  const newAspect = newNat.w / newNat.h;
  const aspectDelta = Math.abs(newAspect - rectAspect) / rectAspect;
  const transform = transformForPlacement(sheet, { x: oldRect.x, y: oldRect.y, w: oldRect.w }, newNat);
  return { transform, mode: aspectDelta > ASPECT_TOLERANCE ? "width-anchor" : "inherit", aspectDelta };
}

/** The identity plan pieces re-exported for tests/callers. */
export { IDENTITY_BASE_TRANSFORM };
