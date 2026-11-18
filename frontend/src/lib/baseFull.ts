// Full-resolution base originals (local v1.27).
//
// The document's base_image is a <=2400 px JPEG preview — fine
// for the interactive sheet, visibly soft in print (a 600 dpi
// sheet body squeezed to ~150 dpi). When the backend holds the
// untouched original (base_image_ref, see lib/basestore.py),
// print and file export fetch it ONCE and swap it into the sheet
// SVG in place of the preview. Everything here degrades
// silently to the preview when no original is stored.

import { baseImageRefOf } from "@/lib/types";
import type { MapDoc } from "@/lib/types";
import { tNow } from "@/lib/i18n";

const cache = new Map<string, Promise<string>>();

/** The stored original as a data URL (SVG serialisation needs
 *  embedded data — an external URL would not rasterise).
 *  Memoised per (map, ref): the ref is content-addressed, so a
 *  cached entry can never go stale for a different base. */
export function fetchBaseFullDataUrl(mapId: string, ref: string): Promise<string> {
  const key = `${mapId}/${ref}`;
  let p = cache.get(key);
  if (!p) {
    p = (async () => {
      const res = await fetch(
        `/api/maps/${encodeURIComponent(mapId)}/base-image-full?ref=${encodeURIComponent(ref)}`,
      );
      if (!res.ok) throw new Error(`base-image-full ${res.status}`);
      const blob = await res.blob();
      return await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error(tNow("读取高清底图失败")));
        reader.onload = () => resolve(String(reader.result));
        reader.readAsDataURL(blob);
      });
    })();
    cache.set(key, p);
    p.catch(() => cache.delete(key));
  }
  return p;
}

/** The full-res data URL for a document, or null when it has no
 *  stored original / the fetch failed (callers use the preview). */
export async function fullResForDoc(doc: MapDoc): Promise<string | null> {
  const ref = baseImageRefOf(doc);
  if (!ref || !doc.base_image) return null;
  try {
    return await fetchBaseFullDataUrl(doc.id, ref);
  } catch {
    return null;
  }
}

/** Read a file as a data URL WITHOUT the preview downscale —
 *  the upload path sends the untouched original to the backend,
 *  which stores it and derives the preview itself. */
export function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(tNow("读取文件失败")));
    reader.onload = () => resolve(String(reader.result));
    reader.readAsDataURL(file);
  });
}

/** Swap the base <image> href inside a (cloned) sheet SVG. */
export function swapBaseHref(svg: SVGSVGElement, dataUrl: string): void {
  const img = svg.querySelector('image[data-testid="base-image-layer"]');
  if (img) {
    img.setAttribute("href", dataUrl);
  }
}

/** A clone of the sheet SVG with the full-res base swapped in,
 *  or the SVG itself when no swap applies. */
export function withFullResBase(
  svg: SVGSVGElement,
  fullRes: string | null,
): SVGSVGElement {
  if (!fullRes) return svg;
  const clone = svg.cloneNode(true) as SVGSVGElement;
  swapBaseHref(clone, fullRes);
  return clone;
}
