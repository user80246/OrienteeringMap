// Local edition v1.6 proof — station-1 in-editor base-map generation.
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-base-gen.test.tsx
//
// Pins:
//   - lib/baseGen.ts extent geometry (the generator's own metre
//     factors and ring order), corner-resize semantics (independent
//     width/height, clamp instead of flip), formatting, and the
//     generate-payload builder with its Chinese validation errors;
//   - the station-1 mode switch in Inspector: hidden unless the
//     backend reports the engine available, generate mode swaps the
//     upload panel for the Editor-supplied generation panel, upload
//     mode (and every pre-v1.6 caller) keeps the old panel untouched;
//   - the 回程对齐 button's two-line label (the single-line label
//     overflowed the 228px panel and clipped its last character);
//   - GeneratePanel SSR: shared scale/contour controls, extent
//     readout with paper size, and the job status block (running
//     progress + log tail, error reason, disabled start button).

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  buildGeneratePayload,
  clampExtent,
  extentCorners,
  extentRing,
  formatExtent,
  formatMetres,
  paperMm,
  resizeExtentByCorner,
  type GeoCenter,
} from "@/lib/baseGen";
import Inspector from "@/components/editor/Inspector";
import GeneratePanel, { type GenJobView } from "@/components/editor/GeneratePanel";
import BaseGenMap from "@/components/editor/BaseGenMap";
import StationStepper from "@/components/editor/StationStepper";
import { DEFAULT_LAYOUT, type MapDoc } from "@/lib/types";

const HERE = path.dirname(fileURLToPath(import.meta.url));

const noop = () => undefined;
const VAN: GeoCenter = { lat: 49.2575, lon: -123.2173 };

function docWith(patch: Partial<MapDoc>): MapDoc {
  return {
    id: "proof-base-gen",
    name: "生成底图证明图",
    description: "",
    scale: 10000,
    width: 1050,
    height: 1485,
    contour_interval: 5,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: DEFAULT_LAYOUT,
    whiteout_strokes: [],
    features: [],
    controls: [],
    created_at: "2026-11-11T00:00:00Z",
    updated_at: "2026-11-11T00:00:00Z",
    ...patch,
  };
}

describe("extent geometry: the generator's metre factors", () => {
  it("corners are symmetric about the centre and span the extent in metres", () => {
    const e = { w: 1600, h: 1400 };
    const c = extentCorners(VAN, e);
    expect(c).toHaveLength(4);
    const kx = 111320 * Math.cos((VAN.lat * Math.PI) / 180);
    expect((c[1][0] - c[0][0]) * kx).toBeCloseTo(1600, 3); // SE - SW = width
    expect((c[2][1] - c[1][1]) * 110574).toBeCloseTo(1400, 3); // NE - SE = height
    expect((c[0][0] + c[2][0]) / 2).toBeCloseTo(VAN.lon, 9);
    expect((c[0][1] + c[2][1]) / 2).toBeCloseTo(VAN.lat, 9);
  });
  it("ring is the closed corner loop (SW, SE, NE, NW, SW)", () => {
    const ring = extentRing(VAN, { w: 600, h: 600 });
    expect(ring).toHaveLength(5);
    expect(ring[4]).toEqual(ring[0]);
    expect(ring[1][0]).toBeGreaterThan(ring[0][0]); // east
    expect(ring[2][1]).toBeGreaterThan(ring[1][1]); // north
  });
});

describe("resizeExtentByCorner", () => {
  it("dragging the NE corner outward grows width and height independently", () => {
    const e = { w: 1000, h: 800 };
    const target = extentCorners(VAN, { w: 2000, h: 1200 })[2];
    const out = resizeExtentByCorner(VAN, e, 2, target);
    expect(out.w).toBeCloseTo(2000, 3);
    expect(out.h).toBeCloseTo(1200, 3);
  });
  it("dragging the SW corner inward shrinks both dimensions", () => {
    const e = { w: 1000, h: 800 };
    const target = extentCorners(VAN, { w: 400, h: 300 })[0];
    const out = resizeExtentByCorner(VAN, e, 0, target);
    expect(out.w).toBeCloseTo(400, 3);
    expect(out.h).toBeCloseTo(300, 3);
  });
  it("crossing the centre clamps to the minimum instead of flipping", () => {
    const out = resizeExtentByCorner(VAN, { w: 1000, h: 800 }, 2, [VAN.lon - 0.01, VAN.lat - 0.01]);
    expect(out).toEqual({ w: 150, h: 100 });
  });
  it("huge drags clamp to the engine's extent limits", () => {
    const out = resizeExtentByCorner(VAN, { w: 1000, h: 800 }, 2, [VAN.lon + 5, VAN.lat + 5]);
    expect(out).toEqual({ w: 30000, h: 26000 });
  });
  it("clampExtent bounds both axes", () => {
    expect(clampExtent({ w: 10, h: 999999 })).toEqual({ w: 150, h: 26000 });
  });
});

describe("formatting", () => {
  it("formatMetres follows the generator's fmtDist", () => {
    expect(formatMetres(600)).toBe("600 m");
    expect(formatMetres(1600)).toBe("1.60 km");
    expect(formatExtent({ w: 600, h: 600 })).toBe("600 m × 600 m");
  });
  it("paperMm converts ground metres at the scale", () => {
    expect(paperMm({ w: 600, h: 450 }, 10000)).toEqual({ w: 60, h: 45 });
  });
});

describe("buildGeneratePayload", () => {
  const good = {
    center: { lat: 49.2418333, lon: -123.1126333 },
    extent: { w: 600.4, h: 599.6 },
    scale: 10000,
    interval: 5,
    style: "forest" as const,
  };
  it("builds the backend body with rounded centre/extent", () => {
    expect(buildGeneratePayload(good)).toEqual({
      lat: 49.241833,
      lon: -123.112633,
      scale: 10000,
      interval: 5,
      style: "forest",
      extent_w: 600,
      extent_h: 600,
    });
  });
  it("rejects bad inputs with Chinese messages", () => {
    expect(() => buildGeneratePayload({ ...good, center: { lat: 91, lon: 0 } })).toThrow("纬度不合理");
    expect(() => buildGeneratePayload({ ...good, center: { lat: 0, lon: 181 } })).toThrow("经度不合理");
    expect(() => buildGeneratePayload({ ...good, scale: 500 })).toThrow("比例尺不合理");
    expect(() => buildGeneratePayload({ ...good, interval: 0 })).toThrow("等高距不合理");
    expect(() => buildGeneratePayload({ ...good, extent: { w: NaN, h: 600 } })).toThrow("范围大小不合理");
  });
});

const inspectorProps = {
  station: 1 as const,
  selected: null,
  apply: noop,
  onSelect: noop,
  onDeleteSelected: noop,
  onMoveControl: noop,
  onUploadBase: noop,
  onReturnAlignBase: noop,
  onRemoveBase: noop,
  baseBusy: false,
  baseAdjust: false,
  onBaseAdjustChange: noop,
};

describe("station 1: base mode switch", () => {
  it("without engine availability there is no switch and the upload panel is unchanged", () => {
    const html = renderToStaticMarkup(createElement(Inspector, { doc: docWith({}), ...inspectorProps }));
    expect(html).not.toContain('data-testid="base-mode-switch"');
    expect(html).toContain('data-testid="base-panel"');
    expect(html).toContain('data-testid="base-image-upload-button"');
  });
  it("generate mode swaps the upload panel for the supplied generation panel", () => {
    const html = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({}),
        ...inspectorProps,
        genAvailable: true,
        baseMode: "generate" as const,
        onBaseModeChange: noop,
        genPanel: createElement("div", { "data-testid": "gen-panel-stub" }, "生成面板占位"),
      }),
    );
    expect(html).toContain('data-testid="base-mode-switch"');
    expect(html).toContain('data-testid="base-mode-generate"');
    expect(html).toContain('data-testid="base-mode-upload"');
    expect(html).toContain('data-testid="gen-panel-stub"');
    expect(html).not.toContain('data-testid="base-panel"');
    expect(html).toContain('data-testid="map-settings"'); // settings stay below in both modes
  });
  it("upload mode with the engine available keeps the upload panel", () => {
    const html = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({}),
        ...inspectorProps,
        genAvailable: true,
        baseMode: "upload" as const,
        onBaseModeChange: noop,
        genPanel: createElement("div", { "data-testid": "gen-panel-stub" }),
      }),
    );
    expect(html).toContain('data-testid="base-mode-switch"');
    expect(html).toContain('data-testid="base-panel"');
    expect(html).not.toContain('data-testid="gen-panel-stub"');
  });
  it("the 回程对齐 button label is two lines, never the overflowing single line", () => {
    const html = renderToStaticMarkup(createElement(Inspector, { doc: docWith({}), ...inspectorProps }));
    expect(html).toContain("回程对齐");
    expect(html).toContain("导入 OOM 精修图");
    expect(html).not.toContain("回程对齐：导入 OOM 精修图");
    expect(html).toContain("whitespace-normal"); // wrapping allowed: no clipped glyphs
  });
});

const jobBase: GenJobView = {
  job_id: "proof",
  map_id: "proof-base-gen",
  status: "running",
  log_tail: ["拉取 OpenStreetMap 地物…", "  共 1234 个要素"],
  elapsed_s: 42.4,
  result: null,
  error: null,
};

function renderPanel(job: GenJobView | null) {
  return renderToStaticMarkup(
    createElement(GeneratePanel, {
      doc: docWith({}),
      apply: noop,
      center: { lat: 49.2418, lon: -123.1126 },
      onCenterChange: noop,
      extent: { w: 600, h: 600 },
      onExtentChange: noop,
      style: "auto" as const,
      onStyleChange: noop,
      job,
      starting: false,
      onStart: noop,
    }),
  );
}

describe("GeneratePanel", () => {
  it("shows search, centre/extent inputs, style and the shared scale/interval", () => {
    const html = renderPanel(null);
    expect(html).toContain('data-testid="gen-search-input"');
    expect(html).toContain('data-testid="gen-lat-input"');
    expect(html).toContain('data-testid="gen-lon-input"');
    expect(html).toContain('data-testid="gen-extent-w-input"');
    expect(html).toContain('data-testid="gen-extent-h-input"');
    expect(html).toContain('data-testid="gen-style-select"');
    expect(html).toContain('data-testid="gen-scale-select"');
    expect(html).toContain('data-testid="gen-interval-input"');
    expect(html).toContain('data-testid="gen-start-button"');
    expect(html).not.toContain('data-testid="gen-job-status"');
  });
  it("extent readout shows ground size and paper size at the shared scale", () => {
    const html = renderPanel(null);
    expect(html).toContain("范围 600 m × 600 m");
    expect(html).toContain("1:10,000");
    expect(html).toContain("60 × 60 mm");
  });
  it("a running job shows progress text, elapsed time and the log tail; start is disabled", () => {
    const html = renderPanel(jobBase);
    expect(html).toContain('data-testid="gen-job-status"');
    expect(html).toContain('data-status="running"');
    expect(html).toContain("正在生成底图…");
    expect(html).toContain("已用 42 秒");
    expect(html).toContain("共 1234 个要素");
    expect(html).toContain("生成中…");
    expect(html).toMatch(/data-testid="gen-start-button"[^>]*disabled/);
  });
  it("a failed job surfaces the Chinese error reason", () => {
    const html = renderPanel({ ...jobBase, status: "error", error: "生成失败：Overpass 超时" });
    expect(html).toContain('data-status="error"');
    expect(html).toContain("生成失败：Overpass 超时");
  });
  it("a finished job reports completion", () => {
    const html = renderPanel({
      ...jobBase,
      status: "done",
      elapsed_s: 95,
      result: { base_image: "data:image/jpeg;base64,x", declination: 15.35, scale: 10000, interval: 5 },
    });
    expect(html).toContain("生成完成，底图已放入图纸");
    expect(html).toContain("用时 95 秒");
  });
});

describe("BaseGenMap shell", () => {
  it("SSR renders just the mount container (the map itself is client-side)", () => {
    const html = renderToStaticMarkup(
      createElement(BaseGenMap, { center: VAN, extent: { w: 600, h: 600 }, onChange: noop }),
    );
    expect(html).toContain('data-testid="base-gen-map"');
    expect(html).toContain("地图加载中…");
  });
});

describe("proof pages for screenshotting (scripts/prove-base-gen-shots.sh)", () => {
  it("writes station-1 generate-mode and upload-mode pages from the real components", () => {
    const cssDir = path.join(HERE, "..", "dist", "assets");
    const cssFile = existsSync(cssDir) ? readdirSync(cssDir).find((f) => f.endsWith(".css")) : undefined;
    const css = cssFile ? readFileSync(path.join(cssDir, cssFile), "utf8") : "";
    expect(css.length, "built app CSS must exist (run npm run build first)").toBeGreaterThan(10000);
    const frame = (body: string) => `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>${css}
html,body{margin:0;padding:0;background:#e2e8f0}
.station-frame{display:flex;flex-direction:column;height:980px;background:#e2e8f0}
.station-head{display:flex;align-items:center;height:52px;background:#fff;border-bottom:1px solid #e2e8f0;padding:0 12px;flex:none;gap:12px}
.station-body{display:flex;height:928px;min-height:0;overflow:hidden}
.station-body>*{height:928px}
.gen-centre{flex:1;min-width:0;position:relative;background:#dbe7dd}
</style></head><body><div class="station-frame">
<div class="station-head"><span style="font-weight:600;font-size:14px">生成底图证明图</span><span style="margin:0 auto">${renderToStaticMarkup(createElement(StationStepper, { station: 1, onStation: noop }))}</span><span style="font-family:monospace;font-size:11px;color:#047857;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:4px;padding:2px 8px">本地版 v1.6</span></div>
<div class="station-body">${body}</div></div></body></html>`;

    const panel = createElement(GeneratePanel, {
      doc: docWith({}),
      apply: noop,
      center: { lat: 49.2418, lon: -123.1126 },
      onCenterChange: noop,
      extent: { w: 600, h: 600 },
      onExtentChange: noop,
      style: "auto" as const,
      onStyleChange: noop,
      job: { ...jobBase, status: "running", elapsed_s: 42 },
      starting: false,
      onStart: noop,
    });
    const genInspector = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({}),
        ...inspectorProps,
        genAvailable: true,
        baseMode: "generate" as const,
        onBaseModeChange: noop,
        genPanel: panel,
      }),
    );
    const genCentre = `<div class="gen-centre">${renderToStaticMarkup(
      createElement(BaseGenMap, { center: VAN, extent: { w: 600, h: 600 }, onChange: noop }),
    )}</div>`;
    writeFileSync(path.join(HERE, "proof-station1-gen.html"), frame(`${genCentre}${genInspector}`));
    // Split renders for the WeasyPrint pipeline (it drops flex
    // siblings next to absolutely-positioned children; the shots
    // script composites these back at exact geometry).
    const bare = (w: number, h: number, body: string) => `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>${css}
html,body{margin:0;padding:0;background:#e2e8f0}
</style></head><body><div style="position:relative;width:${w}px;height:${h}px;overflow:hidden">${body}</div></body></html>`;
    writeFileSync(
      path.join(HERE, "proof-station1-gen-centre.html"),
      bare(1332, 928, renderToStaticMarkup(createElement(BaseGenMap, { center: VAN, extent: { w: 600, h: 600 }, onChange: noop }))),
    );
    writeFileSync(path.join(HERE, "proof-station1-gen-inspector.html"), bare(228, 928, genInspector));

    const uploadInspector = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({ base_image: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=" }),
        ...inspectorProps,
        genAvailable: true,
        baseMode: "upload" as const,
        onBaseModeChange: noop,
        genPanel: panel,
      }),
    );
    const sheetCentre = `<div class="gen-centre" style="display:flex;align-items:flex-start;justify-content:center;padding:16px;background-image:radial-gradient(#94a3b8 0.8px, transparent 0.8px);background-size:18px 18px"><div style="width:520px;height:735px;background:#fff;box-shadow:0 12px 28px rgba(15,23,42,0.28)"></div></div>`;
    writeFileSync(path.join(HERE, "proof-station1-upload.html"), frame(`${sheetCentre}${uploadInspector}`));
    // Tall inspector-only page so the fixed two-line return-align
    // button (below the fold in the framed page) can be screenshotted.
    const bareTall = (body: string) => `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>${css}
html,body{margin:0;padding:0;background:#fff}
</style></head><body>${body}</body></html>`;
    writeFileSync(path.join(HERE, "proof-station1-upload-inspector.html"), bareTall(uploadInspector));
    expect(existsSync(path.join(HERE, "proof-station1-gen.html"))).toBe(true);
    expect(existsSync(path.join(HERE, "proof-station1-upload.html"))).toBe(true);
  });
});
