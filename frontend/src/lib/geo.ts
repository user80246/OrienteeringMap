/**
 * Geographic projection + verdict planning for field photos
 * (local v1.7). Pure functions, unit-tested in
 * scripts/prove-photos.test.tsx.
 *
 * The projection chain mirrors the generator engine exactly
 * (~/workspace/orienteering-map/orienteering_map.py, bundled in the
 * local package under generator/):
 *
 *  1. The engine's Projector: local metres from the frame centre
 *     with kx = 111320·cos(lat0), ky = 110574, then rotated by
 *     +declination (the engine rotates the terrain so magnetic
 *     north is sheet-vertical; a photo must rotate the same way).
 *  2. The engine's sheet layout (draw_map): the map frame sits in
 *     the printed PNG at left 8mm / bottom 12mm, the figure is
 *     (map + 89mm) × (map + 30mm) — 5+70+6mm of sidebar on the
 *     right, 18mm above the frame. If the bundled engine's layout
 *     constants ever change, ENGINE_FRAME must change with them.
 *  3. The editor's base-image placement (lib/basePlacement.ts):
 *     the PNG/JPEG is meet-fitted onto the sheet and then the
 *     user's calibration transform applies — photo markers go
 *     through the very same rect, so a calibrated base moves its
 *     photos with it.
 */

import { basePlacementRect, rotatePt, rotationOf, type SheetRect } from "@/lib/basePlacement";
import { SYMBOL_BY_CODE } from "@/lib/symbols";
import { tNow } from "@/lib/i18n";
import {
  EMPTY_VERDICT,
  type BaseTransform,
  type ControlRole,
  type Feature,
  type GeoAnchor,
  type MapPhoto,
  type PhotoVerdict,
  type Pt,
} from "@/lib/types";

/** Engine draw_map layout constants, millimetres. */
export const ENGINE_FRAME = {
  leftMm: 8,
  bottomMm: 12,
  /** fig width = map width + 89 (8 left + 5 gap + 70 sidebar + 6 right). */
  extraWidthMm: 89,
  /** fig height = map height + 30 (12 bottom + 18 top). */
  extraHeightMm: 30,
  topMm: 18,
} as const;

/** The map frame's rect as fractions of the whole base image
 *  (fx/fy from the image's top-left corner). */
export function frameFractions(anchor: GeoAnchor): { fx: number; fy: number; fw: number; fh: number } {
  const mapW = (anchor.extent_w * 1000) / anchor.scale;
  const mapH = (anchor.extent_h * 1000) / anchor.scale;
  const figW = mapW + ENGINE_FRAME.extraWidthMm;
  const figH = mapH + ENGINE_FRAME.extraHeightMm;
  return {
    fx: ENGINE_FRAME.leftMm / figW,
    fy: ENGINE_FRAME.topMm / figH,
    fw: mapW / figW,
    fh: mapH / figH,
  };
}

interface SheetSize {
  width: number;
  height: number;
}

/** Project a GPS position into sheet coordinates. Returns null
 *  when the anchor carries no declination (the rotation the engine
 *  applied is then unknown and guessing would misplace the photo).
 *  The point may fall outside the sheet — the caller decides
 *  whether that means "outside the mapped area". */
export function projectLatLon(
  anchor: GeoAnchor,
  sheet: SheetSize,
  bt: BaseTransform,
  nat: { w: number; h: number },
  lat: number,
  lon: number,
): Pt | null {
  if (anchor.declination === null || !Number.isFinite(anchor.declination)) return null;
  if (!(nat.w > 0 && nat.h > 0)) return null;
  const kx = 111320.0 * Math.cos((anchor.lat * Math.PI) / 180);
  const ky = 110574.0;
  const dx = (lon - anchor.lon) * kx;
  const dy = (lat - anchor.lat) * ky;
  const d = (anchor.declination * Math.PI) / 180;
  const cos = Math.cos(d);
  const sin = Math.sin(d);
  const mx = dx * cos - dy * sin;
  const my = dx * sin + dy * cos;
  const u = (mx + anchor.extent_w / 2) / anchor.extent_w;
  const vFromBottom = (my + anchor.extent_h / 2) / anchor.extent_h;
  const fr = frameFractions(anchor);
  const px = fr.fx + u * fr.fw;
  const py = fr.fy + (1 - vFromBottom) * fr.fh;
  const rect: SheetRect = basePlacementRect(sheet, bt, nat);
  const raw: Pt = [rect.x + px * rect.w, rect.y + py * rect.h];
  // Map-body rotation (local v1.9/v1.10): the placement rect is the
  // UNROTATED frame; the rendered base is turned by bt.rotation
  // about the sheet centre, so the projected point must be turned
  // by the same angle to land on the image the surveyor sees.
  const rot = rotationOf(bt);
  if (!rot) return raw;
  const q = rotatePt({ x: raw[0], y: raw[1] }, { x: sheet.width / 2, y: sheet.height / 2 }, rot);
  return [q.x, q.y];
}

/** Inverse of projectLatLon: sheet point → GPS position (used to
 *  keep a dragged marker's lat/lon readout honest). */
export function unprojectSheet(
  anchor: GeoAnchor,
  sheet: SheetSize,
  bt: BaseTransform,
  nat: { w: number; h: number },
  pt: Pt,
): { lat: number; lon: number } | null {
  if (anchor.declination === null || !Number.isFinite(anchor.declination)) return null;
  if (!(nat.w > 0 && nat.h > 0)) return null;
  const rect: SheetRect = basePlacementRect(sheet, bt, nat);
  if (rect.w <= 0 || rect.h <= 0) return null;
  // Inverse of projectLatLon's rotation step: bring the sheet
  // point back into the unrotated placement frame first.
  const rot = rotationOf(bt);
  const up = rot ? rotatePt({ x: pt[0], y: pt[1] }, { x: sheet.width / 2, y: sheet.height / 2 }, -rot) : { x: pt[0], y: pt[1] };
  const px = (up.x - rect.x) / rect.w;
  const py = (up.y - rect.y) / rect.h;
  const fr = frameFractions(anchor);
  const u = (px - fr.fx) / fr.fw;
  const vFromBottom = 1 - (py - fr.fy) / fr.fh;
  const mx = u * anchor.extent_w - anchor.extent_w / 2;
  const my = vFromBottom * anchor.extent_h - anchor.extent_h / 2;
  const d = (anchor.declination * Math.PI) / 180;
  const cos = Math.cos(d);
  const sin = Math.sin(d);
  // Inverse rotation (by −declination).
  const dx = mx * cos + my * sin;
  const dy = -mx * sin + my * cos;
  const kx = 111320.0 * Math.cos((anchor.lat * Math.PI) / 180);
  const ky = 110574.0;
  return { lat: anchor.lat + dy / ky, lon: anchor.lon + dx / kx };
}

export function isOnSheet(pt: Pt, sheet: SheetSize, margin = 0): boolean {
  return pt[0] >= -margin && pt[0] <= sheet.width + margin && pt[1] >= -margin && pt[1] <= sheet.height + margin;
}

/** Regular polygon draft around a centre (vegetation apply). */
export function circlePolygon(center: Pt, r: number, n = 20): Pt[] {
  const pts: Pt[] = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2;
    pts.push([Math.round((center[0] + r * Math.cos(a)) * 10) / 10, Math.round((center[1] + r * Math.sin(a)) * 10) / 10]);
  }
  return pts;
}

/** Axis-aligned square draft around a centre (building apply). */
export function squarePolygon(center: Pt, side: number): Pt[] {
  const h = side / 2;
  const r = (v: number) => Math.round(v * 10) / 10;
  return [
    [r(center[0] - h), r(center[1] - h)],
    [r(center[0] + h), r(center[1] - h)],
    [r(center[0] + h), r(center[1] + h)],
    [r(center[0] - h), r(center[1] + h)],
  ];
}

function pointSegDist(p: Pt, a: Pt, b: Pt): number {
  const abx = b[0] - a[0];
  const aby = b[1] - a[1];
  const len2 = abx * abx + aby * aby;
  const t = len2 === 0 ? 0 : Math.min(1, Math.max(0, ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / len2));
  const cx = a[0] + abx * t;
  const cy = a[1] + aby * t;
  return Math.hypot(p[0] - cx, p[1] - cy);
}

export const ROAD_SYMBOLS = ["road", "track", "footpath"] as const;

/** The nearest road-class line feature to a point (road verdicts
 *  reclass the road the surveyor was standing on — other line
 *  kinds like contours or fences are never road candidates). */
export function nearestRoadLine(
  features: Feature[],
  pt: Pt,
  maxDist: number,
): { feature: Feature; dist: number } | null {
  let best: { feature: Feature; dist: number } | null = null;
  for (const f of features) {
    if (!(ROAD_SYMBOLS as readonly string[]).includes(f.symbol)) continue;
    if (f.points.length < 2) continue;
    let d = Infinity;
    for (let i = 0; i < f.points.length - 1; i++) {
      d = Math.min(d, pointSegDist(pt, f.points[i], f.points[i + 1]));
    }
    if (d <= maxDist && (best === null || d < best.dist)) best = { feature: f, dist: d };
  }
  return best;
}

// ---------------------------------------------------------------------------
// Verdict vocabularies + apply planning (pure; the panel executes the plan)

export const VEG_GRADES: { grade: string; symbol: string; name: string }[] = [
  { grade: "405", symbol: "forest_runnable", name: "405 可通行林地" },
  { grade: "406", symbol: "forest_slow", name: "406 跑动较慢林" },
  { grade: "407", symbol: "undergrowth_slow", name: "407 灌木慢行" },
  { grade: "408", symbol: "forest_difficult", name: "408 难跑林" },
  { grade: "409", symbol: "undergrowth_difficult", name: "409 灌木难行" },
  { grade: "410", symbol: "vegetation_impassable", name: "410 不可通行" },
];

export const SHRUB_BANDS = ["无灌木", "及腰", "及肩", "2 米以上"] as const;

export const ROAD_BANDS: { symbol: string; name: string }[] = [
  { symbol: "road", name: "车行道" },
  { symbol: "track", name: "宽步道" },
  { symbol: "footpath", name: "窄径" },
];

export const SIZE_BANDS = ["小", "中", "大"] as const;

/** Building draft side length per size band, sheet units (5 = 1mm). */
export const BUILDING_SIDE: Record<string, number> = { 小: 15, 中: 30, 大: 50 };

export const CONTROL_ROLES: { role: ControlRole; name: string }[] = [
  { role: "start", name: "起点 ▲" },
  { role: "finish", name: "终点 ◎" },
  { role: "control", name: "检查点" },
];

/** Vegetation apply plan: a circle draft of the grade's area
 *  symbol at the photo position. Null when unplaced / no grade. */
export function planVegetationApply(
  photo: MapPhoto,
  radius: number,
): { symbol: string; points: Pt[] } | null {
  if (photo.x === null || photo.y === null || !photo.verdict.grade) return null;
  const g = VEG_GRADES.find((v) => v.grade === photo.verdict.grade);
  if (!g) return null;
  return { symbol: g.symbol, points: circlePolygon([photo.x, photo.y], Math.max(5, radius)) };
}

/** Feature apply plan: point symbols land as a single point; the
 *  one area symbol offered (building) lands as a square draft
 *  sized by the size band. Null when unplaced / no symbol. */
export function planFeatureApply(photo: MapPhoto): { symbol: string; points: Pt[] } | null {
  if (photo.x === null || photo.y === null || !photo.verdict.symbol) return null;
  const def = SYMBOL_BY_CODE[photo.verdict.symbol];
  if (!def) return null;
  if (def.kind === "point") return { symbol: def.code, points: [[photo.x, photo.y]] };
  if (def.kind === "area") {
    const side = BUILDING_SIDE[photo.verdict.size ?? "中"] ?? 30;
    return { symbol: def.code, points: squarePolygon([photo.x, photo.y], side) };
  }
  return null;
}

// ---------------------------------------------------------------------------
// Verdict-result JSON import (the channel for interpretations made
// in conversation with Finch to flow back into the panel, matched
// by file name). Format (README-LOCAL v1.7):
//   [{ "file": "IMG_1234.jpg", "kind": "vegetation",
//      "grade": "408", "shrub": "及肩", "note": "…" },
//    { "file": "IMG_1235.jpg", "kind": "feature",
//      "symbol": "boulder", "size": "大", "note": "…" },
//    { "file": "IMG_1236.jpg", "kind": "road",
//      "width": "footpath", "note": "…" },
//    { "file": "IMG_1237.jpg", "kind": "control",
//      "role": "control", "code": 35, "note": "…" }]

export interface VerdictImportEntry {
  file: string;
  patch: Partial<PhotoVerdict>;
}

const KIND_SET = new Set(["vegetation", "feature", "road", "control"]);
const ROLE_SET = new Set(["start", "finish", "control"]);

export function parseVerdictJson(text: string): { entries: VerdictImportEntry[]; errors: string[] } {
  const errors: string[] = [];
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return { entries: [], errors: [tNow("文件不是合法 JSON")] };
  }
  if (!Array.isArray(data)) return { entries: [], errors: [tNow("JSON 顶层必须是数组")] };
  const entries: VerdictImportEntry[] = [];
  data.forEach((raw, i) => {
    const at = tNow("第 {n} 条", { n: i + 1 });
    if (!raw || typeof raw !== "object") {
      errors.push(tNow("{at}：不是对象，已跳过", { at }));
      return;
    }
    const r = raw as Record<string, unknown>;
    const file = typeof r.file === "string" ? r.file : "";
    if (!file) {
      errors.push(tNow("{at}：缺 file（文件名），已跳过", { at }));
      return;
    }
    const kind = typeof r.kind === "string" ? r.kind : "";
    if (!KIND_SET.has(kind)) {
      errors.push(tNow("{at}（{file}）：kind 必须是 vegetation/feature/road/control，已跳过", { at, file }));
      return;
    }
    const patch: Partial<PhotoVerdict> = { kind: kind as PhotoVerdict["kind"] };
    if (typeof r.grade === "string") patch.grade = r.grade;
    if (typeof r.shrub === "string") patch.shrub = r.shrub;
    if (typeof r.symbol === "string") patch.symbol = r.symbol;
    if (typeof r.size === "string") patch.size = r.size;
    if (typeof r.width === "string") patch.width = r.width;
    if (typeof r.role === "string" && ROLE_SET.has(r.role)) patch.role = r.role as ControlRole;
    if (typeof r.code === "number" && Number.isFinite(r.code)) patch.code = Math.round(r.code);
    if (typeof r.note === "string") patch.note = r.note;
    entries.push({ file, patch });
  });
  return { entries, errors };
}

/** Merge one import entry's patch into a photo's verdict. Importing
 *  a fresh interpretation clears any previous application link —
 *  the feature on the map belongs to the old verdict. */
export function mergeVerdictImport(verdict: PhotoVerdict, patch: Partial<PhotoVerdict>): PhotoVerdict {
  return { ...EMPTY_VERDICT, ...verdict, ...patch, applied_feature_id: null, note: patch.note ?? verdict.note ?? "" };
}

/** Match import entries to photos by file name (exact, then
 *  basename). Returns per-photo patches keyed by photo id. */
export function matchVerdictImports(
  photos: MapPhoto[],
  entries: VerdictImportEntry[],
): Map<string, Partial<PhotoVerdict>> {
  const byName = new Map<string, Partial<PhotoVerdict>>();
  for (const e of entries) byName.set(e.file, e.patch);
  const out = new Map<string, Partial<PhotoVerdict>>();
  for (const p of photos) {
    const direct = byName.get(p.filename);
    if (direct) {
      out.set(p.id, direct);
      continue;
    }
    const base = p.filename.split(/[\\/]/).pop() ?? p.filename;
    const hit = byName.get(base);
    if (hit) out.set(p.id, hit);
  }
  return out;
}
