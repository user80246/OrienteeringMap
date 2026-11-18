/**
 * Field-photo API + import helpers (local v1.7). The photo bytes
 * endpoints exist only in the local edition (backend
 * routers/photos.py); the panel itself is gated on local_mode.
 */

import { ApiError, apiDelete, apiPost } from "@/lib/api";
import { tNow } from "@/lib/i18n";
import { parseExif, type ExifData } from "@/lib/exif";
import type { MapPhoto } from "@/lib/types";

export function photoImageUrl(mapId: string, photoId: string): string {
  return `/api/maps/${mapId}/photos/${photoId}/image`;
}

/** Human-readable reason for a failed request (local v1.20): the
 *  backend's photo endpoints answer with user-facing Chinese
 *  `detail` strings (e.g. 「不支持的图片格式：application/zip
 *  （请用 JPEG / PNG）」) — before v1.20 the panel swallowed them
 *  and reported only a failure count. FastAPI validation failures
 *  carry an array of {msg} instead; join those. */
export function describeError(e: unknown): string {
  if (e instanceof ApiError) {
    const body = e.body as { detail?: unknown } | null;
    const detail = body?.detail;
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : ""))
        .filter(Boolean);
      if (msgs.length) return msgs.join("；");
    }
    return tNow("服务器返回错误（{status}）", { status: e.status });
  }
  if (e instanceof Error && e.message) return e.message;
  return tNow("未知错误");
}

const IMAGE_EXTS = new Set(["jpg", "jpeg", "png", "webp", "heic", "heif", "gif"]);

/** Fail fast on files that cannot be photos at all (local v1.20 —
 *  a survey package ZIP picked in the photo dialog used to travel
 *  all the way to the server and fail with a bare count). MIME is
 *  authoritative when present; extension covers HEIC files whose
 *  type the browser leaves empty. */
function assertImageFile(file: File): void {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (file.type.startsWith("image/") || IMAGE_EXTS.has(ext)) return;
  throw new Error(tNow("不是图片文件：{name}（请选择 JPG / PNG 照片）", { name: file.name }));
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(tNow("读取文件失败")));
    reader.onload = () => resolve(reader.result as string);
    reader.readAsDataURL(file);
  });
}

export interface UploadedPhoto {
  photo: MapPhoto;
  exif: ExifData;
}

/** Import one photo file: parse its EXIF here (the single EXIF
 *  implementation — the server stores what it is given), then post
 *  the ORIGINAL bytes as a data URL (never canvas-resized: the
 *  archive copy keeps its resolution and its own EXIF). Errors
 *  carry their real reason (see describeError). */
export async function uploadPhotoFile(mapId: string, file: File): Promise<UploadedPhoto> {
  assertImageFile(file);
  const buf = await file.arrayBuffer();
  const exif = parseExif(buf);
  const dataUrl = await readAsDataUrl(file);
  let photo: MapPhoto;
  try {
    photo = await apiPost<MapPhoto>(`/maps/${mapId}/photos`, {
      filename: file.name,
      data_url: dataUrl,
      taken_at: exif.takenAt,
      lat: exif.lat,
      lon: exif.lon,
      heading: exif.heading,
    });
  } catch (e) {
    throw new Error(describeError(e));
  }
  return { photo, exif };
}

/** The filename a survey-package photo is stored under — the
 *  importer dedupes no-GPS package photos on it (they have no fix
 *  to proximity-match, and without this a re-import would duplicate
 *  them every time). */
export function surveyPhotoFilename(ph: { id: string; itemId: string | null }): string {
  return `survey-${ph.itemId ?? ph.id}.jpg`;
}

/** Import one photo carried inside a survey-result package (local
 *  v1.20): the bytes arrive as a data URL and the GPS fix is part
 *  of the package record, so there is no EXIF to parse. */
export async function uploadSurveyPhoto(
  mapId: string,
  ph: { id: string; itemId: string | null; lat: number | null; lon: number | null; t: number | null; image: string },
): Promise<MapPhoto> {
  try {
    return await apiPost<MapPhoto>(`/maps/${mapId}/photos`, {
      filename: surveyPhotoFilename(ph),
      data_url: ph.image,
      taken_at: ph.t ? new Date(ph.t).toISOString() : null,
      lat: ph.lat,
      lon: ph.lon,
      heading: null,
    });
  } catch (e) {
    throw new Error(describeError(e));
  }
}

export async function deletePhotoFile(mapId: string, photoId: string): Promise<void> {
  await apiDelete(`/maps/${mapId}/photos/${photoId}`);
}
