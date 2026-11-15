// 发送实勘文件 (local v1.16): assemble the field-survey package for
// the current map and hand it to the phone through the editor
// backend. The package format is exactly what the 实勘助手 phone
// app imports (kind "orimap-survey-package", version 1) — the same
// structure tools/make_survey_package.py produces offline:
//
//   { kind, version, mapName, created,
//     base: { image (data:image/jpeg), imageW, imageH, framePx },
//     anchor: { lat, lon, extentW, extentH, declDeg },
//     items: [ { id, type, lat, lon, grade, priority, reason } ],
//     symbols: [ { code, isom, name, kind } ] }
//
// The frame rectangle (the map body's border inside the sheet
// image) is detected here, in the browser, from the document's
// stored base image — the same border-scan the offline tool runs
// (middle row / quarter column, dark-pixel runs, aspect cross-check
// against the anchor extent).

import { apiGet, apiPost } from "./api";
import { tNow } from "@/lib/i18n";
import { SYMBOLS, symbolName } from "./symbols";
import { surveyItemsOf, type GeoAnchor, type MapDoc, type SurveyItem } from "./types";

export interface SurveyPackage {
  kind: "orimap-survey-package";
  version: 1;
  mapName: string;
  created: string;
  base: {
    image: string;
    imageW: number;
    imageH: number;
    framePx: { x: number; y: number; w: number; h: number };
  };
  anchor: { lat: number; lon: number; extentW: number; extentH: number; declDeg: number };
  items: SurveyItem[];
  symbols: { code: string; isom: string; name: string; kind: string }[];
}

/** Line/area codes the phone app offers in addition to every point
 *  symbol — mirrors make_survey_package.py's EXTRA_CODES. */
const EXTRA_CODES = new Set([
  "footpath",
  "stream",
  "fence",
  "wall",
  "cliff",
  "marsh",
  "vegetation_impassable",
]);

export function surveyPalette(): SurveyPackage["symbols"] {
  return SYMBOLS.filter((s) => s.kind === "point" || EXTRA_CODES.has(s.code)).map((s) => ({
    code: s.code,
    isom: s.isom,
    name: symbolName(s.code),
    kind: s.kind,
  }));
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(tNow("底图读取失败，无法组装实勘包")));
    img.src = src;
  });
}

/**
 * Locate the map frame (the black border rectangle) in the stored
 * base image. JPEG blur raises the offline tool's threshold a
 * little (mean RGB < 80 counts as dark). Throws when no plausible
 * frame is found — better an honest error than a package whose
 * projection is silently wrong.
 */
export async function detectFramePx(
  img: HTMLImageElement,
  extentW: number,
  extentH: number,
): Promise<{ x: number; y: number; w: number; h: number }> {
  const W = img.naturalWidth;
  const H = img.naturalHeight;
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error(tNow("浏览器无法读取底图（canvas 不可用）"));
  ctx.drawImage(img, 0, 0);
  const data = ctx.getImageData(0, 0, W, H).data;
  const dark = (x: number, y: number): boolean => {
    const i = (y * W + x) * 4;
    return (data[i] + data[i + 1] + data[i + 2]) / 3 < 80;
  };
  const midY = Math.floor(H / 2);
  let fx = -1;
  let fx2 = -1;
  for (let x = 0; x < W; x++) {
    if (dark(x, midY)) {
      if (fx < 0) fx = x;
      fx2 = x;
    }
  }
  const colX = Math.floor(W / 4);
  let fy = -1;
  let fy2 = -1;
  for (let y = 0; y < H; y++) {
    if (dark(colX, y)) {
      if (fy < 0) fy = y;
      fy2 = y;
    }
  }
  if (fx < 0 || fy < 0) throw new Error(tNow("底图中未找到地图边框，无法组装实勘包"));
  const fw = fx2 - fx + 1;
  const fh = fy2 - fy + 1;
  if (fw < W * 0.2 || fh < H * 0.2) throw new Error(tNow("底图边框识别异常，无法组装实勘包"));
  const sx = fw / extentW;
  const sy = fh / extentH;
  if (Math.abs(sx - sy) / sx > 0.03) throw new Error(tNow("底图边框与范围比例不符，无法组装实勘包"));
  return { x: fx, y: fy, w: fw, h: fh };
}

/** Build the complete survey package for a map document. The caller
 *  guarantees the document has a geo anchor, a base image and at
 *  least one survey item (the button's disabled states). */
export async function buildSurveyPackage(doc: MapDoc, anchor: GeoAnchor): Promise<SurveyPackage> {
  if (!doc.base_image) throw new Error(tNow("本图没有底图，无法组装实勘包"));
  const img = await loadImage(doc.base_image);
  const framePx = await detectFramePx(img, anchor.extent_w, anchor.extent_h);
  return {
    kind: "orimap-survey-package",
    version: 1,
    mapName: doc.name,
    created: new Date().toISOString().slice(0, 10),
    base: {
      image: doc.base_image,
      imageW: img.naturalWidth,
      imageH: img.naturalHeight,
      framePx,
    },
    anchor: {
      lat: anchor.lat,
      lon: anchor.lon,
      extentW: anchor.extent_w,
      extentH: anchor.extent_h,
      declDeg: anchor.declination ?? doc.declination ?? 0,
    },
    items: surveyItemsOf(doc),
    symbols: surveyPalette(),
  };
}

export interface SurveySendStarted {
  token: string;
  /** The address to open in the phone browser (Tailscale 100.x
   *  preferred, else LAN — never localhost). */
  address: string;
  candidates: string[];
}

export async function startSurveySend(mapId: string, pkg: SurveyPackage): Promise<SurveySendStarted> {
  return apiPost<SurveySendStarted>(`/maps/${mapId}/survey-send`, { package: pkg });
}

export async function surveySendFetched(token: string): Promise<boolean> {
  const r = await apiGet<{ fetched: boolean }>(`/survey-send/${token}/status`);
  return r.fetched;
}
