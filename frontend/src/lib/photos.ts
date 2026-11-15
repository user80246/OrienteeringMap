/**
 * Field-photo API + import helpers (local v1.7). The photo bytes
 * endpoints exist only in the local edition (backend
 * routers/photos.py); the panel itself is gated on local_mode.
 */

import { apiDelete, apiPost } from "@/lib/api";
import { tNow } from "@/lib/i18n";
import { parseExif, type ExifData } from "@/lib/exif";
import type { MapPhoto } from "@/lib/types";

export function photoImageUrl(mapId: string, photoId: string): string {
  return `/api/maps/${mapId}/photos/${photoId}/image`;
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
 *  archive copy keeps its resolution and its own EXIF). */
export async function uploadPhotoFile(mapId: string, file: File): Promise<UploadedPhoto> {
  const buf = await file.arrayBuffer();
  const exif = parseExif(buf);
  const dataUrl = await readAsDataUrl(file);
  const photo = await apiPost<MapPhoto>(`/maps/${mapId}/photos`, {
    filename: file.name,
    data_url: dataUrl,
    taken_at: exif.takenAt,
    lat: exif.lat,
    lon: exif.lon,
    heading: exif.heading,
  });
  return { photo, exif };
}

export async function deletePhotoFile(mapId: string, photoId: string): Promise<void> {
  await apiDelete(`/maps/${mapId}/photos/${photoId}`);
}
