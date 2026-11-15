/**
 * Station-1 base-map generation geometry + payload (local v1.6).
 *
 * The extent box mirrors the standalone generator's web UI
 * (~/orienteering-map web_ui.py): a true-north rectangle on an OSM
 * map, converted with the same ground-metre factors
 * (kx = 111320·cos(lat), ky = 110574). In the generator the box is
 * centred on the map centre and corner drags scale it; here the box
 * has its own centre (drag the centre handle to move it) and corner
 * drags resize width and height independently, because the editor's
 * paper aspect is the map's own, not the generator's fixed sheet.
 *
 * Everything here is pure and unit-tested
 * (scripts/prove-base-gen.test.tsx).
 */

import { tNow } from "@/lib/i18n";

export interface GeoCenter {
  lat: number;
  lon: number;
}

export interface Extent {
  /** Ground width (east-west), metres. */
  w: number;
  /** Ground height (north-south), metres. */
  h: number;
}

export type GenStyle = "auto" | "forest" | "sprint";

/** The engine CLI's own extent validation bounds. */
export const EXTENT_LIMITS = { wMin: 150, wMax: 30000, hMin: 100, hMax: 26000 } as const;

const kx = (latDeg: number) => 111320 * Math.cos((latDeg * Math.PI) / 180);
const KY = 110574;

/** Corner signs in [lon, lat] space: SW, SE, NE, NW. */
export const CORNER_SIGNS: ReadonlyArray<readonly [number, number]> = [
  [-1, -1],
  [1, -1],
  [1, 1],
  [-1, 1],
];

export function clampExtent(e: Extent): Extent {
  return {
    w: Math.min(EXTENT_LIMITS.wMax, Math.max(EXTENT_LIMITS.wMin, e.w)),
    h: Math.min(EXTENT_LIMITS.hMax, Math.max(EXTENT_LIMITS.hMin, e.h)),
  };
}

/** The four box corners as [lon, lat], SW → SE → NE → NW. */
export function extentCorners(center: GeoCenter, extent: Extent): Array<[number, number]> {
  const k = kx(center.lat);
  return CORNER_SIGNS.map(
    ([sx, sy]) =>
      [
        center.lon + (sx * extent.w) / 2 / k,
        center.lat + (sy * extent.h) / 2 / KY,
      ] as [number, number],
  );
}

/** Closed GeoJSON ring for the extent polygon. */
export function extentRing(center: GeoCenter, extent: Extent): Array<[number, number]> {
  const c = extentCorners(center, extent);
  return [...c, c[0]];
}

/**
 * Resize by dragging corner `idx` to `pointer` ([lon, lat]): the new
 * half-extents are the pointer's signed offsets along that corner's
 * directions, so width and height follow the pointer independently.
 * A pointer dragged across the centre clamps to the minimum size
 * instead of flipping the box.
 */
export function resizeExtentByCorner(
  center: GeoCenter,
  extent: Extent,
  idx: number,
  pointer: [number, number],
): Extent {
  const [sx, sy] = CORNER_SIGNS[idx];
  const ex = (pointer[0] - center.lon) * kx(center.lat);
  const ey = (pointer[1] - center.lat) * KY;
  return clampExtent({
    w: Math.max(EXTENT_LIMITS.wMin, 2 * ex * sx),
    h: Math.max(EXTENT_LIMITS.hMin, 2 * ey * sy),
  });
}

/** The generator's distance formatting (fmtDist in web_ui.py). */
export function formatMetres(m: number): string {
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

export function formatExtent(e: Extent): string {
  return `${formatMetres(e.w)} × ${formatMetres(e.h)}`;
}

/** Paper size the generated sheet's map area will occupy, in mm. */
export function paperMm(extent: Extent, scale: number): { w: number; h: number } {
  return { w: Math.round((extent.w / scale) * 1000), h: Math.round((extent.h / scale) * 1000) };
}

export interface GeneratePayload {
  lat: number;
  lon: number;
  scale: number;
  interval: number;
  style: GenStyle;
  extent_w: number;
  extent_h: number;
}

/**
 * Build (and validate) the POST /maps/{id}/generate-base body.
 * Throws an Error with a Chinese, user-facing message on bad input.
 */
export function buildGeneratePayload(input: {
  center: GeoCenter;
  extent: Extent;
  scale: number;
  interval: number;
  style: GenStyle;
}): GeneratePayload {
  const { center, extent, scale, interval, style } = input;
  if (!Number.isFinite(center.lat) || center.lat < -90 || center.lat > 90) {
    throw new Error(tNow("纬度不合理（应在 -90 到 90 之间）"));
  }
  if (!Number.isFinite(center.lon) || center.lon < -180 || center.lon > 180) {
    throw new Error(tNow("经度不合理（应在 -180 到 180 之间）"));
  }
  if (!Number.isInteger(scale) || scale < 1000 || scale > 30000) {
    throw new Error(tNow("比例尺不合理（分母应在 1000 到 30000 之间）"));
  }
  if (!Number.isFinite(interval) || interval <= 0 || interval > 50) {
    throw new Error(tNow("等高距不合理（应在 0 到 50 米之间）"));
  }
  if (style !== "auto" && style !== "forest" && style !== "sprint") {
    throw new Error(tNow("图式不合理"));
  }
  const e = clampExtent(extent);
  if (!Number.isFinite(e.w) || !Number.isFinite(e.h)) {
    throw new Error(tNow("范围大小不合理"));
  }
  return {
    lat: Math.round(center.lat * 1e6) / 1e6,
    lon: Math.round(center.lon * 1e6) / 1e6,
    scale,
    interval,
    style,
    extent_w: Math.round(e.w),
    extent_h: Math.round(e.h),
  };
}
