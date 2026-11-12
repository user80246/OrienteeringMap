/**
 * Zero-dependency EXIF reader for field photos (local v1.7).
 *
 * The offline yarn mirror carries no EXIF library, and the parser
 * only needs four things from a camera JPEG: GPS latitude/longitude
 * (the whole point of the feature), the capture time, and the
 * compass direction when the phone recorded one. So this walks the
 * JPEG APP1 segment and the TIFF IFD chain by hand — IFD0 → GPS IFD
 * (tag 0x8825) and IFD0 → Exif IFD (0x8769, DateTimeOriginal).
 * Everything is bounds-checked and failure-proof: any structural
 * surprise returns nulls, never throws, so a photo with unreadable
 * EXIF still imports and lands in the 未定位 list.
 *
 * Coverage, stated plainly:
 *  - JPEG with EXIF: GPS (deg/min/sec rationals, N/S/E/W refs),
 *    direction (GPS tag 17, ref tag 16), DateTimeOriginal with
 *    IFD0 DateTime as fallback. Both TIFF byte orders.
 *  - HEIC/HEIF (iPhone default): detected by the ftyp brand and
 *    reported as format "heic" WITHOUT a GPS reading — the EXIF
 *    sits inside ISOBMFF boxes whose item-location walk is a much
 *    bigger parser; the panel warns and asks for a JPEG export.
 *  - PNG / WebP / anything else: format "other", no EXIF reading
 *    (their EXIF chunks are rare in phone workflows).
 */

export interface ExifData {
  lat: number | null;
  lon: number | null;
  /** ISO local time "2026-11-11T10:23:45" (EXIF carries no zone). */
  takenAt: string | null;
  /** Compass direction the camera faced, degrees 0..360. */
  heading: number | null;
  format: "jpeg" | "heic" | "other";
}

const EMPTY: Omit<ExifData, "format"> = { lat: null, lon: null, takenAt: null, heading: null };

const TYPE_SIZE: Record<number, number> = {
  1: 1, // BYTE
  2: 1, // ASCII
  3: 2, // SHORT
  4: 4, // LONG
  5: 8, // RATIONAL
  6: 1, // SBYTE
  7: 1, // UNDEFINED
  8: 2, // SSHORT
  9: 4, // SLONG
  10: 8, // SRATIONAL
  11: 4, // FLOAT
  12: 8, // DOUBLE
};

class Tiff {
  private view: DataView;
  private base: number; // offset of the TIFF header inside the buffer
  private le: boolean;

  constructor(view: DataView, base: number) {
    this.view = view;
    this.base = base;
    const b0 = view.getUint8(base);
    const b1 = view.getUint8(base + 1);
    if (b0 === 0x49 && b1 === 0x49) this.le = true;
    else if (b0 === 0x4d && b1 === 0x4d) this.le = false;
    else throw new Error("bad byte order");
    if (this.u16(2) !== 42) throw new Error("bad tiff magic");
  }

  private off(rel: number): number {
    const o = this.base + rel;
    if (o < 0 || o >= this.view.byteLength) throw new Error("oob");
    return o;
  }
  u8(rel: number): number {
    return this.view.getUint8(this.off(rel));
  }
  u16(rel: number): number {
    return this.view.getUint16(this.off(rel), this.le);
  }
  u32(rel: number): number {
    return this.view.getUint32(this.off(rel), this.le);
  }

  /** Read one IFD: map of tag → raw value bytes (as a DataView slice info). */
  ifd(relOffset: number): Map<number, { type: number; count: number; valueAt: number }> {
    const out = new Map<number, { type: number; count: number; valueAt: number }>();
    const n = this.u16(relOffset);
    for (let i = 0; i < n; i++) {
      const e = relOffset + 2 + i * 12;
      const tag = this.u16(e);
      const type = this.u16(e + 2);
      const count = this.u32(e + 4);
      const size = (TYPE_SIZE[type] ?? 1) * count;
      // Values up to 4 bytes live inline in the entry; larger ones
      // sit at the offset stored in the entry.
      const valueAt = size <= 4 ? e + 8 : this.u32(e + 8);
      out.set(tag, { type, count, valueAt });
    }
    return out;
  }

  ascii(entry: { type: number; count: number; valueAt: number }): string {
    let s = "";
    for (let i = 0; i < entry.count; i++) {
      const c = this.u8(entry.valueAt + i);
      if (c === 0) break;
      s += String.fromCharCode(c);
    }
    return s;
  }

  rationals(entry: { type: number; count: number; valueAt: number }): number[] {
    const out: number[] = [];
    for (let i = 0; i < entry.count; i++) {
      const at = entry.valueAt + i * 8;
      const num = this.u32(at);
      const den = this.u32(at + 4);
      out.push(den === 0 ? 0 : num / den);
    }
    return out;
  }

  long(entry: { type: number; count: number; valueAt: number }): number {
    return entry.type === 3 ? this.u16(entry.valueAt) : this.u32(entry.valueAt);
  }
}

function dmsToDeg(parts: number[], ref: string): number | null {
  if (parts.length < 3) return null;
  const [d, m, s] = parts;
  if (![d, m, s].every((v) => Number.isFinite(v) && v >= 0)) return null;
  let deg = d + m / 60 + s / 3600;
  if (ref === "S" || ref === "W") deg = -deg;
  return deg;
}

function exifTimeToIso(raw: string): string | null {
  const m = raw.trim().match(/^(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/);
  if (!m) return null;
  return `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}`;
}

function parseJpegExif(view: DataView): Omit<ExifData, "format"> {
  // SOI
  if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return EMPTY;
  let pos = 2;
  while (pos + 4 <= view.byteLength) {
    if (view.getUint8(pos) !== 0xff) break;
    const marker = view.getUint8(pos + 1);
    if (marker === 0xda || marker === 0xd9) break; // SOS / EOI: metadata is over
    const len = view.getUint16(pos + 2);
    if (len < 2 || pos + 2 + len > view.byteLength) break;
    if (marker === 0xe1) {
      // APP1: check the "Exif\0\0" signature.
      const sigAt = pos + 4;
      if (
        sigAt + 6 <= view.byteLength &&
        view.getUint8(sigAt) === 0x45 && // E
        view.getUint8(sigAt + 1) === 0x78 && // x
        view.getUint8(sigAt + 2) === 0x69 && // i
        view.getUint8(sigAt + 3) === 0x66 // f
      ) {
        return readTiff(view, sigAt + 6);
      }
    }
    pos += 2 + len;
  }
  return EMPTY;
}

function readTiff(view: DataView, tiffAt: number): Omit<ExifData, "format"> {
  const t = new Tiff(view, tiffAt);
  const ifd0At = t.u32(4);
  const ifd0 = t.ifd(ifd0At);
  const out: Omit<ExifData, "format"> = { ...EMPTY };

  // Capture time: DateTimeOriginal (Exif IFD) first, IFD0 DateTime next.
  const exifPtr = ifd0.get(0x8769);
  if (exifPtr) {
    const exif = t.ifd(t.long(exifPtr));
    const dto = exif.get(0x9003);
    if (dto) out.takenAt = exifTimeToIso(t.ascii(dto));
  }
  if (!out.takenAt) {
    const dt = ifd0.get(0x0132);
    if (dt) out.takenAt = exifTimeToIso(t.ascii(dt));
  }

  const gpsPtr = ifd0.get(0x8825);
  if (gpsPtr) {
    const gps = t.ifd(t.long(gpsPtr));
    const latE = gps.get(2);
    const latRefE = gps.get(1);
    const lonE = gps.get(4);
    const lonRefE = gps.get(3);
    if (latE && lonE) {
      const lat = dmsToDeg(t.rationals(latE), latRefE ? t.ascii(latRefE) : "N");
      const lon = dmsToDeg(t.rationals(lonE), lonRefE ? t.ascii(lonRefE) : "E");
      if (lat !== null && lon !== null && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
        // 0,0 is the classic "no fix written" placeholder — treat
        // it as no GPS rather than teleporting the photo to the
        // Gulf of Guinea.
        if (lat !== 0 || lon !== 0) {
          out.lat = lat;
          out.lon = lon;
        }
      }
    }
    const dirE = gps.get(17);
    if (dirE) {
      const dirs = t.rationals(dirE);
      if (dirs.length >= 1 && Number.isFinite(dirs[0])) {
        out.heading = ((dirs[0] % 360) + 360) % 360;
      }
    }
  }
  return out;
}

const HEIC_BRANDS = new Set(["heic", "heix", "hevc", "hevx", "mif1", "mif2", "msf1", "heim", "avif"]);

export function detectFormat(view: DataView): ExifData["format"] {
  if (view.byteLength >= 2 && view.getUint16(0) === 0xffd8) return "jpeg";
  if (view.byteLength >= 12) {
    const box = String.fromCharCode(view.getUint8(4), view.getUint8(5), view.getUint8(6), view.getUint8(7));
    if (box === "ftyp") {
      const brand = String.fromCharCode(view.getUint8(8), view.getUint8(9), view.getUint8(10), view.getUint8(11));
      if (HEIC_BRANDS.has(brand)) return "heic";
    }
  }
  return "other";
}

/** Parse a photo file's bytes. Never throws. */
export function parseExif(buf: ArrayBuffer): ExifData {
  try {
    const view = new DataView(buf);
    const format = detectFormat(view);
    if (format === "jpeg") return { ...parseJpegExif(view), format };
    return { ...EMPTY, format };
  } catch {
    return { ...EMPTY, format: "other" };
  }
}
