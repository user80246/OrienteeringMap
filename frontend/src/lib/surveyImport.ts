/**
 * Survey-result package import (local v1.20) — the RETURN leg of
 * the field-survey loop. Station 2 has always been able to SEND a
 * survey package to the phone （发送实勘文件， lib/surveySend.ts);
 * until v1.20 nothing could receive the results back, so the UBC
 * corrections of 2026-11-16 had to detour through the photo
 * channel. This module parses a 判读包 (kind "orimap-survey-result",
 * as exported by the 实勘助手 phone app) and plans its landing on
 * the open map:
 *
 *   verdicts       → written onto the document's survey items
 *                    (matched by item id);
 *   addedFeatures  → editor features, projected through the map's
 *                    geo anchor exactly like field photos
 *                    (lib/geo.ts projectLatLon);
 *   areas          → editor area features from the boundary-walk
 *                    rings, symbol resolved by ISOM code;
 *   photos         → handed back to the panel, which uploads them
 *                    through the photo API (GPS placement included).
 *
 * Pure planning only — the panel executes the plan (doc writes +
 * photo uploads) and reports the counts. Re-importing the same
 * package is safe: features/areas dedupe on their package entry id
 * (stored as Feature.survey_id), photos dedupe on GPS proximity.
 */

import { isOnSheet, projectLatLon } from "@/lib/geo";
import { tNow } from "@/lib/i18n";
import { SYMBOL_BY_CODE, SYMBOLS } from "@/lib/symbols";
import {
  geoAnchorOf,
  surveyItemsOf,
  type Feature,
  type MapDoc,
  type Pt,
  type SurveyItem,
} from "@/lib/types";

export interface SurveyResultVerdict {
  verdict: string;
  note: string;
  heightClass: string | null;
  t: number | null;
}

export interface SurveyResultFeature {
  id: string;
  code: string;
  isom: string;
  kind: string;
  lat: number | null;
  lon: number | null;
  line: { lat: number; lon: number }[] | null;
  note: string;
}

export interface SurveyResultArea {
  id: string;
  code: string;
  label: string;
  ring: { lat: number; lon: number }[];
  note: string;
}

export interface SurveyResultPhoto {
  id: string;
  itemId: string | null;
  lat: number | null;
  lon: number | null;
  t: number | null;
  image: string;
}

export interface SurveyResultPkg {
  mapName: string;
  anchor: { lat: number; lon: number } | null;
  verdicts: Record<string, SurveyResultVerdict>;
  features: SurveyResultFeature[];
  areas: SurveyResultArea[];
  photos: SurveyResultPhoto[];
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

function latLonList(v: unknown): { lat: number; lon: number }[] | null {
  if (!Array.isArray(v)) return null;
  const out: { lat: number; lon: number }[] = [];
  for (const p of v) {
    if (!p || typeof p !== "object") return null;
    const lat = num((p as Record<string, unknown>).lat);
    const lon = num((p as Record<string, unknown>).lon);
    if (lat === null || lon === null) return null;
    out.push({ lat, lon });
  }
  return out;
}

/** Parse a 判读包 file's text. Returns the package, or a
 *  user-facing error string when the file is not one. */
export function parseSurveyResult(text: string): { pkg: SurveyResultPkg } | { error: string } {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return { error: tNow("文件不是合法 JSON") };
  }
  if (!data || typeof data !== "object") return { error: tNow("判读包格式不对：顶层必须是对象") };
  const r = data as Record<string, unknown>;
  if (r.kind !== "orimap-survey-result") {
    return {
      error: tNow("不是判读包文件：应为 orimap-survey-result（收到的是 {kind}）", {
        kind: typeof r.kind === "string" ? r.kind : "—",
      }),
    };
  }
  const verdicts: Record<string, SurveyResultVerdict> = {};
  if (r.verdicts && typeof r.verdicts === "object" && !Array.isArray(r.verdicts)) {
    for (const [id, raw] of Object.entries(r.verdicts as Record<string, unknown>)) {
      if (!raw || typeof raw !== "object") continue;
      const v = raw as Record<string, unknown>;
      verdicts[id] = {
        verdict: str(v.verdict),
        note: str(v.note),
        heightClass: typeof v.heightClass === "string" ? v.heightClass : null,
        t: num(v.t),
      };
    }
  }
  const features: SurveyResultFeature[] = [];
  if (Array.isArray(r.addedFeatures)) {
    for (const raw of r.addedFeatures) {
      if (!raw || typeof raw !== "object") continue;
      const f = raw as Record<string, unknown>;
      const id = str(f.id);
      if (!id) continue;
      features.push({
        id,
        code: str(f.code),
        isom: str(f.isom),
        kind: str(f.kind),
        lat: num(f.lat),
        lon: num(f.lon),
        line: latLonList(f.line),
        note: str(f.note),
      });
    }
  }
  const areas: SurveyResultArea[] = [];
  if (Array.isArray(r.areas)) {
    for (const raw of r.areas) {
      if (!raw || typeof raw !== "object") continue;
      const a = raw as Record<string, unknown>;
      const id = str(a.id);
      const ring = latLonList(a.ring);
      if (!id || !ring) continue;
      areas.push({ id, code: str(a.code), label: str(a.label) || str(a.kind), ring, note: str(a.note) });
    }
  }
  const photos: SurveyResultPhoto[] = [];
  if (Array.isArray(r.photos)) {
    for (const raw of r.photos) {
      if (!raw || typeof raw !== "object") continue;
      const p = raw as Record<string, unknown>;
      const image = str(p.image);
      if (!image.startsWith("data:image/")) continue;
      photos.push({
        id: str(p.id) || `photo-${photos.length + 1}`,
        itemId: typeof p.itemId === "string" ? p.itemId : null,
        lat: num(p.lat),
        lon: num(p.lon),
        t: num(p.t),
        image,
      });
    }
  }
  const anchorRaw = r.anchor && typeof r.anchor === "object" ? (r.anchor as Record<string, unknown>) : null;
  const aLat = anchorRaw ? num(anchorRaw.lat) : null;
  const aLon = anchorRaw ? num(anchorRaw.lon) : null;
  return {
    pkg: {
      mapName: str(r.mapName),
      anchor: aLat !== null && aLon !== null ? { lat: aLat, lon: aLon } : null,
      verdicts,
      features,
      areas,
      photos,
    },
  };
}

export interface SurveyImportCounts {
  verdictsApplied: number;
  verdictsSkipped: number;
  featuresCreated: number;
  featureEndpoints: number;
  featuresSkipped: number;
  featuresDuplicate: number;
  areasCreated: number;
  areasSkipped: number;
  areasDuplicate: number;
}

export interface SurveyImportPlan {
  /** Abort reason when the package cannot land on this map at all. */
  fatal: string | null;
  itemPatches: Map<string, Partial<SurveyItem>>;
  newFeatures: Feature[];
  photos: SurveyResultPhoto[];
  counts: SurveyImportCounts;
}

const round1 = (n: number) => Math.round(n * 10) / 10;

function haversineM(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const kx = 111320.0 * Math.cos((aLat * Math.PI) / 180);
  return Math.hypot((bLon - aLon) * kx, (bLat - aLat) * 110574.0);
}

/** Match the package to the open map and plan the landing.
 *  `baseNatural` is the underlay's intrinsic size (projection
 *  needs the placement rect) — the Editor loads it on open. */
export function planSurveyImport(
  doc: MapDoc,
  pkg: SurveyResultPkg,
  baseNatural: { w: number; h: number } | null,
): SurveyImportPlan {
  const counts: SurveyImportCounts = {
    verdictsApplied: 0,
    verdictsSkipped: 0,
    featuresCreated: 0,
    featureEndpoints: 0,
    featuresSkipped: 0,
    featuresDuplicate: 0,
    areasCreated: 0,
    areasSkipped: 0,
    areasDuplicate: 0,
  };
  const plan: SurveyImportPlan = { fatal: null, itemPatches: new Map(), newFeatures: [], photos: pkg.photos, counts };
  if (pkg.mapName && doc.name && pkg.mapName !== doc.name) {
    plan.fatal = tNow("判读包属于地图「{a}」，当前打开的是「{b}」，已取消导入", { a: pkg.mapName, b: doc.name });
    return plan;
  }
  const anchor = geoAnchorOf(doc);
  if (!anchor) {
    plan.fatal = tNow("本图没有地理锚点（底图不是在第一站生成的），判读包里的地物无法落图，已取消导入");
    return plan;
  }
  if (pkg.anchor) {
    const dist = haversineM(anchor.lat, anchor.lon, pkg.anchor.lat, pkg.anchor.lon);
    if (dist > 1000) {
      plan.fatal = tNow("判读包的锚点与本图相差约 {d} 米，不像是同一张图，已取消导入", { d: Math.round(dist) });
      return plan;
    }
  }
  if (anchor.declination === null || !Number.isFinite(anchor.declination)) {
    plan.fatal = tNow("本图锚点缺磁偏角数据，无法把判读包里的地物投影落图，已取消导入");
    return plan;
  }
  if (!baseNatural) {
    plan.fatal = tNow("底图尺寸尚未就绪，稍等片刻再导入判读包");
    return plan;
  }
  const nat = baseNatural;
  const proj = (lat: number, lon: number): Pt | null => {
    const pt = projectLatLon(anchor, doc, doc.base_transform, nat, lat, lon);
    return pt ? [round1(pt[0]), round1(pt[1])] : null;
  };

  // ---- verdicts onto survey items --------------------------------
  const items = surveyItemsOf(doc);
  const itemIds = new Set(items.map((it) => it.id));
  for (const [itemId, v] of Object.entries(pkg.verdicts)) {
    if (!itemIds.has(itemId) || !v.verdict) {
      counts.verdictsSkipped++;
      continue;
    }
    plan.itemPatches.set(itemId, {
      verdict: v.verdict,
      verdict_note: v.note,
      height_class: v.heightClass,
      judged_at: v.t ? new Date(v.t).toISOString() : null,
    });
    counts.verdictsApplied++;
  }

  // ---- added features + areas ------------------------------------
  const existingSurveyIds = new Set(
    doc.features.map((f) => f.survey_id).filter((x): x is string => typeof x === "string" && x.length > 0),
  );
  const resolveSymbol = (code: string, isom: string): string | null => {
    if (code && SYMBOL_BY_CODE[code]) return code;
    if (isom) {
      const byIsom = SYMBOLS.find((s) => s.isom === isom);
      if (byIsom) return byIsom.code;
    }
    if (code) {
      const byCodeIsom = SYMBOLS.find((s) => s.isom === code);
      if (byCodeIsom) return byCodeIsom.code;
    }
    return null;
  };

  for (const rec of pkg.features) {
    if (existingSurveyIds.has(rec.id)) {
      counts.featuresDuplicate++;
      continue;
    }
    const symbol = resolveSymbol(rec.code, rec.isom);
    if (!symbol) {
      counts.featuresSkipped++;
      continue;
    }
    const rawPts = rec.line && rec.line.length >= 2 ? rec.line : rec.lat !== null && rec.lon !== null ? [{ lat: rec.lat, lon: rec.lon }] : [];
    const pts: Pt[] = [];
    let bad = rawPts.length === 0;
    for (const gp of rawPts) {
      const pt = proj(gp.lat, gp.lon);
      if (!pt) {
        bad = true;
        break;
      }
      pts.push(pt);
    }
    if (bad || pts.length === 0) {
      counts.featuresSkipped++;
      continue;
    }
    if (!pts.some((pt) => isOnSheet(pt, doc, 120))) {
      counts.featuresSkipped++;
      continue;
    }
    if (rec.kind === "line" && pts.length === 1) counts.featureEndpoints++;
    plan.newFeatures.push({
      id: crypto.randomUUID(),
      symbol,
      points: pts,
      text: rec.note || null,
      surveyed: true,
      photo_id: null,
      survey_id: rec.id,
    });
    counts.featuresCreated++;
  }

  for (const rec of pkg.areas) {
    if (existingSurveyIds.has(rec.id)) {
      counts.areasDuplicate++;
      continue;
    }
    const symbol = resolveSymbol(rec.code, "");
    if (!symbol) {
      counts.areasSkipped++;
      continue;
    }
    const pts: Pt[] = [];
    let bad = false;
    for (const gp of rec.ring) {
      const pt = proj(gp.lat, gp.lon);
      if (!pt) {
        bad = true;
        break;
      }
      const last = pts[pts.length - 1];
      if (!last || last[0] !== pt[0] || last[1] !== pt[1]) pts.push(pt);
    }
    // A boundary-walk ring repeats its first point at the end; the
    // editor's area features store the open ring.
    if (pts.length > 1) {
      const first = pts[0];
      const last = pts[pts.length - 1];
      if (first[0] === last[0] && first[1] === last[1]) pts.pop();
    }
    if (bad || pts.length < 3 || !pts.some((pt) => isOnSheet(pt, doc, 120))) {
      counts.areasSkipped++;
      continue;
    }
    plan.newFeatures.push({
      id: crypto.randomUUID(),
      symbol,
      points: pts,
      text: rec.note || null,
      surveyed: true,
      photo_id: null,
      survey_id: rec.id,
    });
    counts.areasCreated++;
  }

  return plan;
}
