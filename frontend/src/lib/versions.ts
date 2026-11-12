// Version-snapshot diffing (Phase K3). The version list shows, for
// each frozen snapshot, how the CURRENT document differs from it:
// feature/control add-remove-modify counts plus the names of the
// changed objects. This is a count-and-name summary only — there is
// deliberately no graphical overlay comparison.

import { SYMBOL_BY_CODE } from "./symbols";
import type { Control, Feature, MapDoc, MapSnapshot } from "./types";
import { snapshotOf } from "./types";

export interface DiffSummary {
  featuresAdded: number;
  featuresRemoved: number;
  featuresModified: number;
  controlsAdded: number;
  controlsRemoved: number;
  controlsModified: number;
  /** Display names of changed objects (features by symbol name,
   *  controls by kind/code), capped — the total is in the counts. */
  changedNames: string[];
  /** Settings-level changes (name / scale / paper / contour /
   *  declination / layout / whiteout), human-readable labels. */
  settingsChanged: string[];
  totalChanges: number;
}

const featureKey = (f: Feature) => JSON.stringify([f.symbol, f.points, f.text ?? null, f.surveyed === true]);
const controlKey = (c: Control) =>
  JSON.stringify([c.kind, c.x, c.y, c.code ?? null, c.c, c.c_sym ?? null, c.d, c.d_sym ?? null, c.e, c.e_sym ?? null, c.f, c.g, c.g_sym ?? null, c.h, c.h_sym ?? null]);

function featureName(f: Feature): string {
  return SYMBOL_BY_CODE[f.symbol]?.name ?? f.symbol;
}

function controlName(c: Control): string {
  if (c.kind === "start") return "起点";
  if (c.kind === "finish") return "终点";
  return `检查点 ${c.code ?? "?"}`;
}

export function diffSummary(current: MapDoc, old: MapSnapshot): DiffSummary {
  const cur = snapshotOf(current);
  const names: string[] = [];
  const count = { fA: 0, fR: 0, fM: 0, cA: 0, cR: 0, cM: 0 };

  const oldF = new Map(old.features.map((f) => [f.id, f]));
  const curF = new Map(cur.features.map((f) => [f.id, f]));
  for (const f of cur.features) {
    const o = oldF.get(f.id);
    if (!o) {
      count.fA++;
      names.push(`＋${featureName(f)}`);
    } else if (featureKey(o) !== featureKey(f)) {
      count.fM++;
      names.push(`改 ${featureName(f)}`);
    }
  }
  for (const f of old.features) {
    if (!curF.has(f.id)) {
      count.fR++;
      names.push(`－${featureName(f)}`);
    }
  }

  const oldC = new Map(old.controls.map((c) => [c.id, c]));
  const curC = new Map(cur.controls.map((c) => [c.id, c]));
  for (const c of cur.controls) {
    const o = oldC.get(c.id);
    if (!o) {
      count.cA++;
      names.push(`＋${controlName(c)}`);
    } else if (controlKey(o) !== controlKey(c)) {
      count.cM++;
      names.push(`改 ${controlName(c)}`);
    }
  }
  for (const c of old.controls) {
    if (!curC.has(c.id)) {
      count.cR++;
      names.push(`－${controlName(c)}`);
    }
  }

  const settings: string[] = [];
  if (cur.name !== old.name) settings.push("图名");
  if (cur.scale !== old.scale) settings.push("比例尺");
  if (cur.width !== old.width || cur.height !== old.height) settings.push("纸张");
  if (cur.contour_interval !== old.contour_interval) settings.push("等高距");
  if ((cur.declination ?? null) !== (old.declination ?? null)) settings.push("磁偏角");
  if (JSON.stringify(cur.layout) !== JSON.stringify(old.layout)) settings.push("版面");
  if (JSON.stringify(cur.whiteout_strokes) !== JSON.stringify(old.whiteout_strokes)) settings.push("刷白");
  if (cur.base_visible !== old.base_visible || cur.base_opacity !== old.base_opacity) settings.push("底图显示");
  if (JSON.stringify(cur.base_transform) !== JSON.stringify(old.base_transform)) settings.push("底图配准");

  return {
    featuresAdded: count.fA,
    featuresRemoved: count.fR,
    featuresModified: count.fM,
    controlsAdded: count.cA,
    controlsRemoved: count.cR,
    controlsModified: count.cM,
    changedNames: names.slice(0, 8),
    settingsChanged: settings,
    totalChanges: count.fA + count.fR + count.fM + count.cA + count.cR + count.cM + settings.length,
  };
}

/** One-line rendering of a diff for the version list. */
export function diffLine(d: DiffSummary): string {
  if (d.totalChanges === 0) return "与当前内容相同";
  const parts: string[] = [];
  const f = d.featuresAdded + d.featuresRemoved + d.featuresModified;
  const c = d.controlsAdded + d.controlsRemoved + d.controlsModified;
  if (f) parts.push(`地物 +${d.featuresAdded} －${d.featuresRemoved} 改${d.featuresModified}`);
  if (c) parts.push(`检查点 +${d.controlsAdded} －${d.controlsRemoved} 改${d.controlsModified}`);
  if (d.settingsChanged.length) parts.push(`设置：${d.settingsChanged.join("、")}`);
  return parts.join(" · ");
}
