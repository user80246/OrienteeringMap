// Local edition v1.7 proof — station-2 field-photo survey editing.
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-photos.test.tsx
//
// Pins:
//   - lib/exif.ts (zero-dependency JPEG EXIF/GPS parser) against a
//     PIL-synthesized photo whose GPS was written byte-by-byte
//     (scripts/make-photo-fixture.py) and cross-checked with
//     Pillow's own parser: lat 49.2418 / lon -123.1126 exactly,
//     heading 135.5, DateTimeOriginal; a no-GPS photo, HEIC
//     detection, garbage input, and a big-endian synthetic TIFF;
//   - lib/geo.ts projection against hand-computed sheet positions
//     (engine frame layout + Projector rotation by declination):
//     the anchor-centre photo and a photo 100 m due north of it
//     (its westward shift is the declination signature), round-trip
//     inversion, and the no-declination refusal;
//   - verdict planning (vegetation circle drafts per grade incl.
//     the new 405/407/409 symbols, feature points/building squares,
//     nearest-road selection) and the verdict-JSON import channel
//     (all four kinds incl. control role/code);
//   - rendering: the three new vegetation symbols (405 white,
//     407/409 stripe patterns), photo markers as editor-only
//     overlays, the PhotoPanel SSR (list / verdict forms / applied
//     state / no-anchor note), Inspector station-2 composition,
//     and station 3 seeing a photo-placed control through the
//     shared controls data (sheet render + description sheet).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parseExif } from "@/lib/exif";
import {
  frameFractions,
  isOnSheet,
  matchVerdictImports,
  mergeVerdictImport,
  nearestRoadLine,
  parseVerdictJson,
  planFeatureApply,
  planVegetationApply,
  projectLatLon,
  unprojectSheet,
  VEG_GRADES,
} from "@/lib/geo";
import { MapDefs, MapLayers, FeatureShape } from "@/components/MapSheet";
import DescriptionSheet from "@/components/DescriptionSheet";
import Inspector from "@/components/editor/Inspector";
import PhotoPanel, { PhotoMarkers } from "@/components/editor/PhotoPanel";
import StationStepper from "@/components/editor/StationStepper";
import { SURVEY_GROUPS, SYMBOLS, SYMBOL_BY_CODE } from "@/lib/symbols";
import {
  EMPTY_VERDICT,
  IDENTITY_BASE_TRANSFORM,
  DEFAULT_LAYOUT,
  type Control,
  type Feature,
  type GeoAnchor,
  type MapDoc,
  type MapPhoto,
} from "@/lib/types";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const noop = () => undefined;
const applyNoop = (fn: (d: MapDoc) => MapDoc) => fn;

// QE Park anchor: the v1.6 end-to-end generation frame (600 x 600 m
// at 1:10000, centre 49.2418/-123.1126), declination set to the
// Vancouver value 15.37 so expectations can be hand-computed.
const ANCHOR: GeoAnchor = {
  lat: 49.2418,
  lon: -123.1126,
  extent_w: 600,
  extent_h: 600,
  scale: 10000,
  declination: 15.37,
};
// Engine PNG for that frame: fig 149 x 90 mm; aspect-exact stand-in.
const NAT = { w: 1490, h: 900 };
const SHEET = { width: 1050, height: 1485 };

function photo(partial: Partial<MapPhoto>): MapPhoto {
  return {
    id: "ph1",
    filename: "field-photo-qe.jpg",
    taken_at: "2026-11-11T09:41:27",
    lat: 49.2418,
    lon: -123.1126,
    heading: 135.5,
    x: null,
    y: null,
    placed: "none",
    verdict: { ...EMPTY_VERDICT },
    ...partial,
  };
}

const ROAD: Feature = { id: "road1", symbol: "footpath", points: [[100, 100], [300, 100]], text: null };
const CONTOUR: Feature = { id: "ct1", symbol: "contour", points: [[100, 130], [300, 130]], text: null };

const VEG_PHOTO = photo({
  id: "ph-veg",
  x: 200,
  y: 300,
  placed: "gps",
  verdict: { ...EMPTY_VERDICT, kind: "vegetation", grade: "408", shrub: "及肩", note: "松栎混交，林下灌木及肩" },
});
const UNLOCATED = photo({ id: "ph-un", filename: "field-photo-nogps.jpg", lat: null, lon: null, taken_at: "2026-11-11T10:02:03" });
const CONTROL_PHOTO = photo({
  id: "ph-ctl",
  filename: "IMG_2049.jpg",
  x: 420,
  y: 260,
  placed: "manual",
  verdict: { ...EMPTY_VERDICT, kind: "control", role: "control", code: 35, applied_feature_id: "ctl-35" },
});
const PHOTO_CONTROL: Control = {
  id: "ctl-35",
  kind: "control",
  x: 420,
  y: 260,
  code: 35,
  c: "",
  d: "",
  e: "",
  f: "",
  g: "",
  h: "",
  photo_id: "ph-ctl",
};

function makeDoc(overrides: Partial<MapDoc> = {}): MapDoc {
  return {
    id: "map-photos",
    name: "照片修图证明图",
    description: "",
    scale: 10000,
    width: 1050,
    height: 1485,
    contour_interval: 5,
    declination: 15.37,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: IDENTITY_BASE_TRANSFORM,
    layout: DEFAULT_LAYOUT,
    whiteout_strokes: [],
    features: [ROAD, CONTOUR],
    controls: [PHOTO_CONTROL],
    photos: [VEG_PHOTO, UNLOCATED, CONTROL_PHOTO],
    geo_anchor: ANCHOR,
    created_at: "2026-11-11T00:00:00Z",
    updated_at: "2026-11-11T00:00:00Z",
    ...overrides,
  };
}

// ------------------------------------------------------------------ EXIF

describe("exif parser", () => {
  it("reads the PIL-synthesized QE photo exactly", () => {
    const buf = readFileSync(path.join(HERE, "fixtures", "field-photo-qe.jpg"));
    const ex = parseExif(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer);
    expect(ex.format).toBe("jpeg");
    expect(ex.lat).not.toBeNull();
    expect(Math.abs(ex.lat! - 49.2418)).toBeLessThan(1e-9);
    expect(Math.abs(ex.lon! - -123.1126)).toBeLessThan(1e-9);
    expect(ex.heading).toBeCloseTo(135.5, 9);
    expect(ex.takenAt).toBe("2026-11-11T09:41:27");
  });

  it("a photo without GPS still yields its capture time", () => {
    const buf = readFileSync(path.join(HERE, "fixtures", "field-photo-nogps.jpg"));
    const ex = parseExif(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer);
    expect(ex.format).toBe("jpeg");
    expect(ex.lat).toBeNull();
    expect(ex.lon).toBeNull();
    expect(ex.takenAt).toBe("2026-11-11T10:02:03");
  });

  it("detects HEIC by brand and returns no GPS (documented limit)", () => {
    const b = new Uint8Array(24);
    b.set([0, 0, 0, 24], 0);
    b.set([0x66, 0x74, 0x79, 0x70], 4); // ftyp
    b.set([0x68, 0x65, 0x69, 0x63], 8); // heic
    const ex = parseExif(b.buffer as ArrayBuffer);
    expect(ex.format).toBe("heic");
    expect(ex.lat).toBeNull();
  });

  it("never throws on garbage", () => {
    const ex = parseExif(new Uint8Array([1, 2, 3]).buffer as ArrayBuffer);
    expect(ex.format).toBe("other");
    expect(ex.lat).toBeNull();
  });

  it("parses a big-endian TIFF with a southern/western fix", () => {
    // Minimal MM TIFF: IFD0 -> GPS IFD; lat 33° 51' 54" S,
    // lon 151° 12' 34.8" E (Sydney). Built field by field.
    const bytes: number[] = [];
    const u16 = (v: number) => bytes.push((v >> 8) & 255, v & 255);
    const u32 = (v: number) => bytes.push((v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255);
    bytes.push(0x4d, 0x4d); // MM
    u16(42);
    u32(8); // IFD0 at 8
    u16(1); // 1 entry
    u16(0x8825); u16(4); u32(1); u32(26); // GPS ptr -> 26
    u32(0);
    // GPS IFD at 26: 4 entries
    u16(4);
    u16(1); u16(2); u32(2); bytes.push(0x53, 0, 0, 0); // LatRef "S"
    u16(2); u16(5); u32(3); u32(80); // Lat rationals at 80 (26 + 2 + 48 + 4)
    u16(3); u16(2); u32(2); bytes.push(0x45, 0, 0, 0); // LonRef "E"
    u16(4); u16(5); u32(3); u32(104); // Lon rationals at 104
    u32(0);
    const rat = (n: number, d: number) => { u32(n); u32(d); };
    rat(33, 1); rat(51, 1); rat(54, 1);
    rat(151, 1); rat(12, 1); rat(348, 10);
    // Wrap as JPEG APP1.
    const app1 = [0x45, 0x78, 0x69, 0x66, 0, 0, ...bytes];
    const seg = [0xff, 0xd8, 0xff, 0xe1, (app1.length + 2) >> 8, (app1.length + 2) & 255, ...app1, 0xff, 0xd9];
    const ex = parseExif(new Uint8Array(seg).buffer as ArrayBuffer);
    expect(ex.lat).toBeCloseTo(-(33 + 51 / 60 + 54 / 3600), 9);
    expect(ex.lon).toBeCloseTo(151 + 12 / 60 + 34.8 / 3600, 9);
  });
});

// ------------------------------------------------------------- projection

describe("geo projection", () => {
  it("frame fractions follow the engine sheet layout", () => {
    const fr = frameFractions(ANCHOR);
    expect(fr.fx).toBeCloseTo(8 / 149, 12);
    expect(fr.fy).toBeCloseTo(0.2, 12);
    expect(fr.fw).toBeCloseTo(60 / 149, 12);
    expect(fr.fh).toBeCloseTo(2 / 3, 12);
  });

  it("the anchor-centre photo lands at the hand-computed sheet point", () => {
    const pt = projectLatLon(ANCHOR, SHEET, IDENTITY_BASE_TRANSFORM, NAT, 49.2418, -123.1126)!;
    // Independent recomputation with literal constants: meet fit of
    // the 149x90 image on the 1050x1485 sheet, frame fractions, centre.
    const rectW = 1050;
    const rectH = 900 * (1050 / 1490);
    const rectY = (1485 - rectH) / 2;
    const expX = (8 / 149 + 0.5 * (60 / 149)) * rectW;
    const expY = rectY + (0.2 + 0.5 * (2 / 3)) * rectH;
    expect(Math.abs(pt[0] - expX)).toBeLessThan(0.01);
    expect(Math.abs(pt[1] - expY)).toBeLessThan(0.01);
    // The same numbers rounded by hand before the code was written:
    expect(Math.abs(pt[0] - 267.8)).toBeLessThan(1.5);
    expect(Math.abs(pt[1] - 763.6)).toBeLessThan(1.5);
    expect(isOnSheet(pt, SHEET)).toBe(true);
  });

  it("a photo 100 m due north shifts west by the declination rotation", () => {
    const dLat = 100 / 110574;
    const pt = projectLatLon(ANCHOR, SHEET, IDENTITY_BASE_TRANSFORM, NAT, 49.2418 + dLat, -123.1126)!;
    // Hand-computed: rotate (0, +100 m) by +15.37 deg ->
    // (-26.5 m, +96.4 m) in frame metres, then through the frame.
    expect(Math.abs(pt[0] - 249.1)).toBeLessThan(1.5);
    expect(Math.abs(pt[1] - 695.7)).toBeLessThan(1.5);
    const centre = projectLatLon(ANCHOR, SHEET, IDENTITY_BASE_TRANSFORM, NAT, 49.2418, -123.1126)!;
    expect(pt[0]).toBeLessThan(centre[0]); // west of centre: the +declination signature
    expect(pt[1]).toBeLessThan(centre[1]); // and north of it
  });

  it("round-trips through unprojectSheet, also under a calibration transform", () => {
    for (const bt of [IDENTITY_BASE_TRANSFORM, { dx: 12, dy: -8, scale: 1.1 }]) {
      const pt = projectLatLon(ANCHOR, SHEET, bt, NAT, 49.2435, -123.1089)!;
      const back = unprojectSheet(ANCHOR, SHEET, bt, NAT, pt)!;
      expect(Math.abs(back.lat - 49.2435)).toBeLessThan(1e-6);
      expect(Math.abs(back.lon - -123.1089)).toBeLessThan(1e-6);
    }
  });

  it("refuses to project when the anchor has no declination", () => {
    const a = { ...ANCHOR, declination: null };
    expect(projectLatLon(a, SHEET, IDENTITY_BASE_TRANSFORM, NAT, 49.2418, -123.1126)).toBeNull();
    expect(unprojectSheet(a, SHEET, IDENTITY_BASE_TRANSFORM, NAT, [100, 100])).toBeNull();
  });
});

// ---------------------------------------------------------------- verdicts

describe("verdict planning + import", () => {
  it("vegetation grades map to the six ISOM area symbols", () => {
    expect(VEG_GRADES.map((g) => g.symbol)).toEqual([
      "forest_runnable",
      "forest_slow",
      "undergrowth_slow",
      "forest_difficult",
      "undergrowth_difficult",
      "vegetation_impassable",
    ]);
    const plan = planVegetationApply(VEG_PHOTO, 25)!;
    expect(plan.symbol).toBe("forest_difficult");
    expect(plan.points).toHaveLength(20);
    for (const p of plan.points) {
      expect(Math.hypot(p[0] - 200, p[1] - 300)).toBeCloseTo(25, 0);
    }
    expect(planVegetationApply(photo({ verdict: { ...EMPTY_VERDICT, kind: "vegetation", grade: "408" } }), 25)).toBeNull();
  });

  it("feature apply: point symbols land as points, building as a sized square", () => {
    const boulder = planFeatureApply(photo({ x: 50, y: 60, verdict: { ...EMPTY_VERDICT, kind: "feature", symbol: "boulder", size: "大" } }))!;
    expect(boulder).toEqual({ symbol: "boulder", points: [[50, 60]] });
    const bld = planFeatureApply(photo({ x: 50, y: 60, verdict: { ...EMPTY_VERDICT, kind: "feature", symbol: "building", size: "大" } }))!;
    expect(bld.symbol).toBe("building");
    expect(bld.points).toHaveLength(4);
    expect(Math.max(...bld.points.map((p) => p[0])) - Math.min(...bld.points.map((p) => p[0]))).toBe(50);
  });

  it("nearest road line ignores non-road lines and respects max distance", () => {
    const near = nearestRoadLine([CONTOUR, ROAD], [200, 112], 60);
    expect(near?.feature.id).toBe("road1");
    expect(near?.dist).toBeCloseTo(12, 5);
    expect(nearestRoadLine([CONTOUR, ROAD], [200, 112], 5)).toBeNull();
    expect(nearestRoadLine([CONTOUR], [200, 131], 60)).toBeNull();
  });

  it("verdict JSON parses all four kinds and reports bad entries", () => {
    const { entries, errors } = parseVerdictJson(
      JSON.stringify([
        { file: "a.jpg", kind: "vegetation", grade: "407", shrub: "及腰", note: "灌木及腰" },
        { file: "b.jpg", kind: "feature", symbol: "boulder", size: "大" },
        { file: "c.jpg", kind: "road", width: "track" },
        { file: "d.jpg", kind: "control", role: "control", code: 41 },
        { file: "e.jpg", kind: "bogus" },
        { kind: "road", width: "road" },
      ]),
    );
    expect(entries).toHaveLength(4);
    expect(errors).toHaveLength(2);
    expect(entries[0].patch).toMatchObject({ kind: "vegetation", grade: "407", shrub: "及腰" });
    expect(entries[3].patch).toMatchObject({ kind: "control", role: "control", code: 41 });
    expect(parseVerdictJson("not json").errors).toHaveLength(1);
    expect(parseVerdictJson("{}").errors).toHaveLength(1);
  });

  it("import matching is by filename and clears the applied link", () => {
    const { entries } = parseVerdictJson(JSON.stringify([{ file: "field-photo-qe.jpg", kind: "road", width: "road" }]));
    const matches = matchVerdictImports([VEG_PHOTO], entries);
    expect(matches.get("ph-veg")).toMatchObject({ kind: "road", width: "road" });
    const merged = mergeVerdictImport(
      { ...EMPTY_VERDICT, kind: "vegetation", grade: "408", applied_feature_id: "old" },
      matches.get("ph-veg")!,
    );
    expect(merged.kind).toBe("road");
    expect(merged.applied_feature_id).toBeNull();
  });
});

// --------------------------------------------------------------- rendering

describe("symbols + markers + panel", () => {
  it("the catalog carries 405/407/409 and every symbol sits in exactly one survey group", () => {
    expect(SYMBOL_BY_CODE.forest_runnable.isom).toBe("405");
    expect(SYMBOL_BY_CODE.undergrowth_slow.isom).toBe("407");
    expect(SYMBOL_BY_CODE.undergrowth_difficult.isom).toBe("409");
    const grouped = SURVEY_GROUPS.flatMap((g) => g.codes);
    expect([...grouped].sort()).toEqual(SYMBOLS.map((s) => s.code).sort());
  });

  it("405 renders white and 407/409 render as stripe patterns", () => {
    const defs = renderToStaticMarkup(createElement(MapDefs, { uid: "t" }));
    expect(defs).toContain("t-ug1");
    expect(defs).toContain("t-ug2");
    const white = renderToStaticMarkup(
      createElement(FeatureShape, { f: { id: "a", symbol: "forest_runnable", points: [[0, 0], [10, 0], [10, 10]] as [number, number][], text: null }, uid: "t" }),
    );
    expect(white).toContain('fill="#FFFFFF"');
    const ug = renderToStaticMarkup(
      createElement(FeatureShape, { f: { id: "b", symbol: "undergrowth_slow", points: [[0, 0], [10, 0], [10, 10]] as [number, number][], text: null }, uid: "t" }),
    );
    expect(ug).toContain("url(#t-ug1)");
  });

  it("markers render for placed photos only, numbered in list order", () => {
    const html = renderToStaticMarkup(createElement(PhotoMarkers, { photos: [VEG_PHOTO, UNLOCATED, CONTROL_PHOTO], k: 1, selPhotoId: "ph-veg" }));
    expect(html).toContain('data-testid="photo-marker-ph-veg"');
    expect(html).toContain('data-testid="photo-marker-ph-ctl"');
    expect(html).not.toContain("photo-marker-ph-un");
    expect(html).toContain('data-pid="ph-veg"');
    expect(html).toContain(">1<");
    expect(html).toContain(">3<");
  });

  it("panel SSR: list, verdict form, applied state, unlocated placement", () => {
    const doc = makeDoc();
    const html = renderToStaticMarkup(
      createElement(PhotoPanel, {
        doc,
        apply: applyNoop,
        baseNatural: NAT,
        selPhotoId: "ph-veg",
        onSelectPhoto: noop,
        onSelectSel: noop,
      }),
    );
    expect(html).toContain('data-testid="photo-panel"');
    expect(html).toContain('data-testid="photo-import-button"');
    expect(html).toContain('data-testid="photo-verdict-import-button"');
    expect(html).toContain('data-testid="photo-item-ph-un"');
    expect(html).toContain('data-testid="photo-kind-vegetation"');
    expect(html).toContain('data-testid="photo-kind-control"');
    expect(html).toContain('data-testid="photo-grade-select"');
    expect(html).toContain("408 难跑林");
    expect(html).toContain('data-testid="photo-apply"');
    expect(html).toContain("GPS 49.241800, -123.112600");
    expect(html).not.toContain("photo-no-anchor-note");
    // The control photo shows its applied state + linked control code.
    const htmlCtl = renderToStaticMarkup(
      createElement(PhotoPanel, {
        doc,
        apply: applyNoop,
        baseNatural: NAT,
        selPhotoId: "ph-ctl",
        onSelectPhoto: noop,
        onSelectSel: noop,
      }),
    );
    expect(htmlCtl).toContain('data-testid="photo-applied-chip"');
    expect(htmlCtl).toContain("检查点 35");
    expect(htmlCtl).toContain('data-testid="photo-role-control"');
    // The unlocated photo offers manual placement.
    const htmlUn = renderToStaticMarkup(
      createElement(PhotoPanel, {
        doc,
        apply: applyNoop,
        baseNatural: NAT,
        selPhotoId: "ph-un",
        onSelectPhoto: noop,
        onSelectSel: noop,
      }),
    );
    expect(htmlUn).toContain('data-testid="photo-place-center"');
    expect(htmlUn).toContain("无 GPS 坐标");
  });

  it("panel warns when the map has no geographic anchor", () => {
    const doc = makeDoc({ geo_anchor: null });
    const html = renderToStaticMarkup(
      createElement(PhotoPanel, {
        doc,
        apply: applyNoop,
        baseNatural: null,
        selPhotoId: null,
        onSelectPhoto: noop,
        onSelectSel: noop,
      }),
    );
    expect(html).toContain('data-testid="photo-no-anchor-note"');
  });

  it("inspector station 2 hosts the photo panel only when passed one", () => {
    const doc = makeDoc();
    const panel = createElement(PhotoPanel, {
      doc,
      apply: applyNoop,
      baseNatural: NAT,
      selPhotoId: null,
      onSelectPhoto: noop,
      onSelectSel: noop,
    });
    const withPanel = renderToStaticMarkup(
      createElement(Inspector, {
        doc,
        station: 2,
        selected: null,
        apply: applyNoop,
        onSelect: noop,
        onDeleteSelected: noop,
        onMoveControl: noop,
        onUploadBase: noop,
        onReturnAlignBase: noop,
        onRemoveBase: noop,
        baseBusy: false,
        baseAdjust: false,
        onBaseAdjustChange: noop,
        photoPanel: panel,
      }),
    );
    expect(withPanel).toContain('data-testid="survey-panel"');
    expect(withPanel).toContain('data-testid="photo-panel"');
    const without = renderToStaticMarkup(
      createElement(Inspector, {
        doc,
        station: 2,
        selected: null,
        apply: applyNoop,
        onSelect: noop,
        onDeleteSelected: noop,
        onMoveControl: noop,
        onUploadBase: noop,
        onReturnAlignBase: noop,
        onRemoveBase: noop,
        baseBusy: false,
        baseAdjust: false,
        onBaseAdjustChange: noop,
      }),
    );
    expect(without).toContain('data-testid="survey-panel"');
    expect(without).not.toContain("photo-panel");
  });
});

// ------------------------------------------------------ station 3 sees it

describe("station 3 uses photo-placed controls", () => {
  it("the photo control renders on the sheet and lists in the description sheet", () => {
    const doc = makeDoc();
    const sheet = renderToStaticMarkup(
      createElement(
        "svg",
        { viewBox: "0 0 1050 1485" },
        createElement(MapLayers, { map: doc, uid: "s3" }),
      ),
    );
    // The control's magenta circle sits at the photo position.
    expect(sheet).toContain('cx="420"');
    expect(sheet).toContain('cy="260"');
    const desc = renderToStaticMarkup(
      createElement(DescriptionSheet, { name: doc.name, scale: doc.scale, controls: doc.controls }),
    );
    expect(desc).toContain("35");
  });
});

// ------------------------------------------------------------- proof pages

describe("proof pages", () => {
  it("writes the station-2 and station-3 proof pages", () => {
    const doc = makeDoc();
    const centrePt = projectLatLon(ANCHOR, SHEET, IDENTITY_BASE_TRANSFORM, NAT, 49.2418, -123.1126)!;
    const gpsPhoto = photo({ id: "ph-gps", x: Math.round(centrePt[0] * 10) / 10, y: Math.round(centrePt[1] * 10) / 10, placed: "gps" });
    const doc2 = makeDoc({ photos: [gpsPhoto, VEG_PHOTO, CONTROL_PHOTO, UNLOCATED] });
    const panel = renderToStaticMarkup(
      createElement(PhotoPanel, {
        doc: doc2,
        apply: applyNoop,
        baseNatural: NAT,
        selPhotoId: "ph-gps",
        onSelectPhoto: noop,
        onSelectSel: noop,
      }),
    );
    const sheet = renderToStaticMarkup(
      createElement(
        "svg",
        { width: 1050, height: 1485, viewBox: "0 0 1050 1485", style: { background: "#fff" } },
        createElement(MapDefs, { uid: "pp" }),
        createElement(MapLayers, { map: doc2, uid: "pp" }),
        createElement(PhotoMarkers, { photos: doc2.photos!, k: 1, selPhotoId: "ph-gps" }),
      ),
    );
    const html = `<!doctype html><html><head><meta charset="utf-8"><style>
      @page { size: 1420px 1560px; margin: 0; }
      body { margin: 0; font-family: "Noto Sans CJK SC", sans-serif; background: #e2e8f0; }
      .sheet { position: absolute; left: 16px; top: 16px; box-shadow: 0 8px 24px rgba(15,23,42,.25); }
      .rail { position: absolute; left: 1090px; top: 16px; width: 228px; background: #fff; padding: 12px; border-radius: 8px; }
      .head { position: absolute; left: 1090px; top: 16px; }
    </style></head><body>
      <div class="sheet">${sheet}</div>
      <div class="rail">${panel}</div>
    </body></html>`;
    writeFileSync(path.join(HERE, "proof-station2-photos.html"), html);

    const desc = renderToStaticMarkup(
      createElement(DescriptionSheet, { name: doc.name, scale: doc.scale, controls: doc.controls }),
    );
    const sheet3 = renderToStaticMarkup(
      createElement(
        "svg",
        { width: 1050, height: 1485, viewBox: "0 0 1050 1485", style: { background: "#fff" } },
        createElement(MapDefs, { uid: "p3" }),
        createElement(MapLayers, { map: doc, uid: "p3" }),
      ),
    );
    const html3 = `<!doctype html><html><head><meta charset="utf-8"><style>
      @page { size: 1420px 1560px; margin: 0; }
      body { margin: 0; font-family: "Noto Sans CJK SC", sans-serif; background: #e2e8f0; }
      .sheet { position: absolute; left: 16px; top: 16px; box-shadow: 0 8px 24px rgba(15,23,42,.25); }
      .rail { position: absolute; left: 1090px; top: 16px; width: 300px; background: #fff; padding: 12px; border-radius: 8px; }
    </style></head><body>
      <div class="sheet">${sheet3}</div>
      <div class="rail"><h3 style="margin:0 0 8px">第三站 · 说明表（照片设点 35 在列）</h3>${desc}</div>
    </body></html>`;
    writeFileSync(path.join(HERE, "proof-station3-photos.html"), html3);
    expect(html).toContain('data-testid="photo-marker-ph-gps"');
    expect(html3).toContain("35");
  });
});
