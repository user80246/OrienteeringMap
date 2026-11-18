// Save / open the current map as a standalone file (2026-11-10,
// Lijian: "四个步骤每一步都可以保存文件，以备在此功能区再次打开此
// 文件进行修改读写"). The header's 保存文件 button downloads the whole
// document as `{name}.orimap.json`; 打开文件 reads such a file back,
// lets the backend's own pydantic models validate it (create → full
// PUT → base-image PUT, rolling the new map back on any failure), and
// lands the imported map in the library, opened at the station the
// user is currently on (see lib/stationStore).
//
// The file body is the document's complete editable field set —
// features / controls (incl. the Phase G *_sym symbol ids), base
// transform, layout (incl. the draggable positions), whiteout strokes
// and the base image — so a round trip loses nothing. Server-owned
// fields (id / owner / timestamps) are deliberately not exported.

import { tNow } from "@/lib/i18n";
import {
  baseNaturalOf,
  IDENTITY_BASE_TRANSFORM,
  layoutOf,
  surveyItemsOf,
  type BaseNatural,
  type BaseTransform,
  type Control,
  type Feature,
  type MapDoc,
  type MapLayout,
  type MapUpdate,
  type SurveyItem,
  type WhiteoutStroke,
} from "./types";

/** The complete editable content of one map — the file format. */
export interface MapFilePayload {
  name: string;
  description: string;
  scale: number;
  width: number;
  height: number;
  contour_interval: number;
  /** Magnetic declination (Phase K3): travels with the file like
   *  every other document setting. Version snapshots deliberately
   *  do NOT travel — they are working history, not map content. */
  declination: number | null;
  base_image: string | null;
  base_opacity: number;
  base_visible: boolean;
  base_transform: BaseTransform;
  base_natural: BaseNatural | null;
  layout: MapLayout;
  whiteout_strokes: WhiteoutStroke[];
  features: Feature[];
  controls: Control[];
  /** Survey checklist (local v1.16): travels with the file so a
   *  re-imported map can still 发送实勘文件 from station 2. */
  survey_items: SurveyItem[];
  /** Base-map standard (local v1.26): travels with the file so the
   *  sheet footer keeps naming the right standard after import. */
  base_standard: string | null;
}

/** Body for POST /maps (backend MapCreate — carries paper size and the
 *  layout / whiteout / base-transform blocks, but not features,
 *  controls or the base image, which follow via PUT). */
export interface MapFileCreateBody {
  name: string;
  description?: string;
  scale?: number;
  width?: number;
  height?: number;
  contour_interval?: number;
  declination?: number | null;
  base_transform?: BaseTransform;
  base_natural?: BaseNatural | null;
  layout?: MapLayout;
  whiteout_strokes?: WhiteoutStroke[];
}

export interface ParsedMapFile {
  create: MapFileCreateBody;
  update: MapUpdate;
  baseImage: string | null;
}

export function mapFilePayload(doc: MapDoc): MapFilePayload {
  return {
    name: doc.name,
    description: doc.description,
    scale: doc.scale,
    width: doc.width,
    height: doc.height,
    contour_interval: doc.contour_interval,
    declination: doc.declination ?? null,
    base_image: doc.base_image,
    base_opacity: doc.base_opacity,
    base_visible: doc.base_visible,
    base_transform: doc.base_transform ?? IDENTITY_BASE_TRANSFORM,
    base_natural: baseNaturalOf(doc),
    layout: layoutOf(doc),
    whiteout_strokes: doc.whiteout_strokes ?? [],
    features: doc.features,
    controls: doc.controls,
    survey_items: surveyItemsOf(doc),
    base_standard: doc.base_standard ?? null,
  };
}

export function serializeMapFile(doc: MapDoc): string {
  return JSON.stringify(mapFilePayload(doc), null, 2);
}

/** Download filename for a map, with path-hostile characters stripped. */
export function mapFileName(name: string): string {
  const clean = name.replace(/[\\/:*?"<>|]/g, "_").trim();
  return `${clean || tNow("未命名地图")}.orimap.json`;
}

export function downloadTextFile(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/**
 * Parse a map file into the three request bodies the import performs.
 * Structural problems (not JSON, not an object, missing name /
 * features / controls, wrong primitive types) throw an Error with a
 * user-facing Chinese message; deep validation of features / controls
 * / layout values is left to the backend models at the POST/PUT steps.
 */
export function parseMapFile(text: string): ParsedMapFile {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error(tNow("打开失败：文件不是有效的 JSON 格式"));
  }
  if (!isRecord(raw)) throw new Error(tNow("打开失败：文件内容不是一张地图的数据"));
  if (typeof raw.name !== "string" || !raw.name.trim()) {
    throw new Error(tNow("打开失败：文件缺少地图名称"));
  }
  if (!Array.isArray(raw.features)) {
    throw new Error(tNow("打开失败：文件缺少地物数据（features）"));
  }
  if (!Array.isArray(raw.controls)) {
    throw new Error(tNow("打开失败：文件缺少检查点数据（controls）"));
  }
  const num = (v: unknown, field: string): number | undefined => {
    if (v === undefined) return undefined;
    if (typeof v !== "number" || !Number.isFinite(v)) {
      throw new Error(tNow("打开失败：文件中的「{field}」不是数字", { field }));
    }
    return v;
  };
  const obj = (v: unknown, field: string): Record<string, unknown> | undefined => {
    if (v === undefined) return undefined;
    if (!isRecord(v)) throw new Error(tNow("打开失败：文件中的「{field}」格式不正确", { field }));
    return v;
  };

  const name = raw.name;
  const description = typeof raw.description === "string" ? raw.description : "";
  // Resolved values mirror the backend defaults (MapCreate / _new_doc),
  // so the follow-up PUT (whose model has no defaults) sends the same
  // numbers the create step used when the file omits them.
  const scale = num(raw.scale, tNow("比例尺")) ?? 10000;
  const contour = num(raw.contour_interval, tNow("等高距")) ?? 5;
  const baseTransform = (obj(raw.base_transform, tNow("底图配准")) as BaseTransform | undefined) ?? IDENTITY_BASE_TRANSFORM;
  const layout = layoutOf({ layout: obj(raw.layout, tNow("版面布局")) as MapLayout | undefined });
  let whiteout: WhiteoutStroke[] = [];
  if (raw.whiteout_strokes !== undefined) {
    if (!Array.isArray(raw.whiteout_strokes)) {
      throw new Error(tNow("打开失败：文件中的「{field}」格式不正确", { field: tNow("刷白笔迹") }));
    }
    whiteout = raw.whiteout_strokes as WhiteoutStroke[];
  }
  let baseImage: string | null = null;
  if (raw.base_image !== undefined && raw.base_image !== null) {
    if (typeof raw.base_image !== "string") {
      throw new Error(tNow("打开失败：文件中的底图数据格式不正确"));
    }
    baseImage = raw.base_image;
  }

  const declination: number | null = raw.declination === null || raw.declination === undefined ? null : (num(raw.declination, tNow("磁偏角")) ?? null);
  if (declination !== null && (declination < -180 || declination > 180)) {
    throw new Error(tNow("打开失败：文件中的磁偏角超出范围（-180° ~ 180°）"));
  }
  const create: MapFileCreateBody = { name, description, scale, contour_interval: contour, declination };
  const width = num(raw.width, tNow("纸宽"));
  const height = num(raw.height, tNow("纸高"));
  if (width !== undefined) create.width = width;
  if (height !== undefined) create.height = height;
  if (raw.base_transform !== undefined) create.base_transform = baseTransform;
  const rawNat = raw.base_natural as { w?: unknown; h?: unknown } | undefined;
  const fileNat: BaseNatural | null =
    rawNat && typeof rawNat.w === "number" && typeof rawNat.h === "number" && rawNat.w > 0 && rawNat.h > 0
      ? { w: rawNat.w, h: rawNat.h }
      : null;
  if (raw.base_natural !== undefined) create.base_natural = fileNat;
  if (raw.layout !== undefined) create.layout = layout;
  if (raw.whiteout_strokes !== undefined) create.whiteout_strokes = whiteout;

  let surveyItems: SurveyItem[] | undefined;
  if (raw.survey_items !== undefined) {
    if (!Array.isArray(raw.survey_items)) {
      throw new Error(tNow("打开失败：文件中的「{field}」格式不正确", { field: tNow("实勘清单") }));
    }
    surveyItems = raw.survey_items as SurveyItem[];
  }
  const update: MapUpdate = {
    name,
    description,
    scale,
    width: width ?? 1050,
    height: height ?? 1485,
    contour_interval: contour,
    declination,
    base_opacity: num(raw.base_opacity, tNow("底图透明度")) ?? 0.6,
    base_visible: typeof raw.base_visible === "boolean" ? raw.base_visible : true,
    base_transform: baseTransform,
    base_natural: fileNat,
    layout,
    whiteout_strokes: whiteout,
    features: raw.features as Feature[],
    controls: raw.controls as Control[],
  };
  if (surveyItems !== undefined) update.survey_items = surveyItems;
  if (typeof raw.base_standard === "string") update.base_standard = raw.base_standard;
  return { create, update, baseImage };
}
