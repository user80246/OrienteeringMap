// Phase J proof — final acceptance against the approved design spec
// (mockup final + Phase H spec + Phase I brush + draggable blocks).
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-phase-j.test.tsx
// Then: scripts/prove-phase-j-shots.sh  (headless Chromium screenshots
//   of the four station pages written here -> proof-station1..4.png)
//
// Each station page is composed from the REAL components (StationStepper,
// SymbolPalette, Inspector, LayoutPreview, LayoutPanel, MapStatic) with
// the app's real built CSS, so the screenshots show the actual UI.

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MapStatic, layoutOrgAnchor } from "@/components/MapSheet";
import Inspector, { SelectionDock } from "@/components/editor/Inspector";
import LayoutPanel from "@/components/editor/LayoutPanel";
import LayoutPreview from "@/components/editor/LayoutPreview";
import StationStepper, { STATIONS } from "@/components/editor/StationStepper";
import SymbolPalette from "@/components/editor/SymbolPalette";
import { SAMPLE_MAP } from "@/lib/sample";
import type { MapDoc, MapLayout } from "@/lib/types";

const HERE = path.dirname(new URL(import.meta.url).pathname);
const noop = () => {};
const LOGO_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEUlEQVR4nGO4KdKDFTEMLQkA5yReQbswaBEAAAAASUVORK5CYII=";

// The UBC campus race set (same fixture family as Phases H/I).
const UBC_LAYOUT: MapLayout = {
  event_name: "城市定向挑战赛",
  organizer: "市定向运动协会",
  show_desc: true,
  sponsors: [
    { id: "sp1", name: "山地户外", logo: LOGO_PNG, x: 0.13, y: 0.955, scale: 1.4, aspect: 2 },
    { id: "sp2", name: "清泉饮水", logo: null, x: 0.5, y: 0.93, scale: 1, aspect: 2 },
  ],
  event_info: {
    show: true,
    meeting_point: "Main Mall 南端广场",
    start_interval: "1 分钟 · 首发 10:00",
    closing_time: "出发后 60 分钟",
    safety: "校园内注意行人与车辆",
  },
  title_pos: null,
  desc_pos: null,
  org_pos: null,
};

function docWith(patch: Partial<MapDoc>): MapDoc {
  return {
    id: "proof-j",
    name: SAMPLE_MAP.name,
    description: "UBC 校园赛示例图",
    scale: SAMPLE_MAP.scale,
    width: SAMPLE_MAP.width,
    height: SAMPLE_MAP.height,
    contour_interval: 5,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: UBC_LAYOUT,
    whiteout_strokes: [],
    features: SAMPLE_MAP.features,
    controls: SAMPLE_MAP.controls,
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
    ...patch,
  };
}

describe("phase-j acceptance", () => {
  it("① stepper: four named stations, done ✓ dark / current magenta pulse / todo hollow, all clickable", () => {
    const html = renderToStaticMarkup(<StationStepper station={3} onStation={noop} />);
    expect(STATIONS.map((s) => s.name)).toEqual(["制作地图", "实勘修图", "线路设计", "版面设计"]);
    for (const n of [1, 2, 3, 4]) expect(html).toContain(`data-testid="station-${n}"`);
    expect(html).toContain('data-testid="station-1" data-state="done"');
    expect(html).toContain('data-testid="station-2" data-state="done"');
    expect(html).toContain('data-testid="station-3" data-state="current"');
    expect(html).toContain('data-testid="station-4" data-state="todo"');
    expect(html).toContain("station-node-pulse"); // current-station pulse
    expect(html).toContain("station-flow-line"); // flowing dashed connectors
    expect(html).not.toContain("disabled"); // free jumping: nothing is gated
  });

  it("② station 1 inspector: calibration + scale/paper/contour/notes", () => {
    const doc = docWith({ base_image: LOGO_PNG });
    const html = renderToStaticMarkup(
      <Inspector doc={doc} station={1} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
    );
    for (const id of ["base-panel", "base-image-opacity-slider", "base-adjust-toggle", "base-scale-slider", "base-transform-reset", "map-settings", "map-scale-select", "map-paper-select", "map-contour-input", "map-description-input"]) {
      expect(html, id).toContain(`data-testid="${id}"`);
    }
  });

  it("③ station 2: survey palette = 5 survey groups, all 35 tools; inspector home = survey overview", () => {
    const pal = renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="survey" />);
    for (const g of ["路径类", "人工物类", "水体类", "植被地貌类", "注记"]) expect(pal, g).toContain(g);
    const tools = new Set([...pal.matchAll(/data-testid="tool-([a-z_]+)"/g)].map((m) => m[1]).filter((t) => t !== "select" && t !== "pan" && t !== "nodes"));
    expect(tools.size).toBe(35); // 34 map symbols + text note (31 + the v1.7 vegetation grades 405/407/409), each exactly once (modes select/pan/nodes excluded — 节点编辑 is a mode, not a catalogue tool)
    const insp = renderToStaticMarkup(
      <Inspector doc={docWith({})} station={2} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
    );
    expect(insp).toContain('data-testid="survey-panel"');
    expect(insp).toContain("全部地物");
  });

  it("④ station 3: course palette + compact 19px pictorial description sheet (Phase G editing)", () => {
    const pal = renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="course" />);
    expect(pal).toContain('data-variant="course"');
    const insp = renderToStaticMarkup(
      <Inspector doc={docWith({})} station={3} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
    );
    expect(insp).toContain('data-testid="desc-panel"');
    expect(insp).toContain('data-testid="control-desc-table"');
    expect(insp).toContain("h-[19px]"); // compact row height
    // Pictorial cells actually render (inline SVG symbols in the table).
    const tableSvg = insp.slice(insp.indexOf('data-testid="control-desc-table"'));
    expect((tableSvg.match(/<svg/g) ?? []).length).toBeGreaterThan(10);
  });

  it("⑤ station 4 panel order: brush → event/organizer/info → sponsors → desc switch; preview has handles+logos", () => {
    const doc = docWith({ whiteout_strokes: [{ points: [[700, 30], [900, 44], [1012, 120]], radius: 55 }] });
    const panel = renderToStaticMarkup(
      <LayoutPanel doc={doc} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    const order = ["layout-brush-toggle", "layout-event-name", "layout-organizer", "layout-info-show", "layout-sponsor-add-name", "layout-show-desc"].map((id) => panel.indexOf(`data-testid="${id}"`));
    expect(order.every((i) => i > -1)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    const prev = renderToStaticMarkup(
      <LayoutPreview doc={doc} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} />,
    );
    expect(prev).toContain('data-testid="whiteout-layer"');
    expect(prev).toContain('data-testid="layout-logo-sp1"');
    expect(prev).toContain('data-testid="layout-title-handle"');
    expect(prev).toContain('data-testid="layout-desc-handle"');
  });

  it("⑦ organizer block: org_pos pins a standalone 主办 block; null keeps the Phase H credit row", () => {
    const noop = () => {};
    // --- pinned: org_pos set → standalone block at the anchor, credit row drops the organizer ---
    const pinned = docWith({ layout: { ...UBC_LAYOUT, org_pos: { x: 0.16, y: 0.86 } } });
    expect(layoutOrgAnchor(pinned)).toEqual({ x: 168, y: 1277.1 });
    const svg = renderToStaticMarkup(<MapStatic map={pinned} showLayout />);
    expect(svg).toContain('data-testid="layout-org-block"');
    const orgSeg = svg.slice(svg.indexOf('data-testid="layout-org-block"'), svg.indexOf('data-testid="layout-org-block"') + 400);
    expect(orgSeg).toContain('x="168"');
    expect(orgSeg).toContain('y="1277.1"');
    expect(orgSeg).toContain("主办：市定向运动协会");
    expect(svg).not.toContain("主办单位："); // no duplicate in the credit row
    // Print/export share this markup (LayoutLayer is the single render
    // path), so the anchor assertion above IS the print-geometry claim.
    // --- preview handle sits at the same anchor fractions ---
    const prev = renderToStaticMarkup(
      <LayoutPreview doc={pinned} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} />,
    );
    expect(prev).toContain('data-testid="layout-org-handle"');
    const orgHandle = prev.match(/data-testid="layout-org-handle"[^>]*style="[^"]*left:([\d.]+)%[^"]*top:([\d.]+)%/);
    expect(orgHandle, "org handle position").not.toBeNull();
    expect(Math.abs(Number(orgHandle![1]) - 16)).toBeLessThan(0.01);
    expect(Math.abs(Number(orgHandle![2]) - 86)).toBeLessThan(0.01);
    // --- panel reports the pinned state and offers the reset ---
    const panelPinned = renderToStaticMarkup(
      <LayoutPanel doc={pinned} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    expect(panelPinned).toContain('data-testid="layout-org-pos-status"');
    expect(panelPinned).toContain("主办单位位置：已定位（可拖动）");
    expect(panelPinned).toContain('data-testid="layout-org-pos-reset"');
    // --- null: behaviour identical to Phase J (credit row, no block) ---
    const plain = docWith({});
    expect(layoutOrgAnchor(plain)).toEqual({ x: 110, y: 1464 }); // credit-row text centre
    const svgNull = renderToStaticMarkup(<MapStatic map={plain} showLayout />);
    expect(svgNull).toContain("主办单位：市定向运动协会");
    expect(svgNull).not.toContain("layout-org-block");
    const prevNull = renderToStaticMarkup(
      <LayoutPreview doc={plain} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} />,
    );
    expect(prevNull).toContain('data-testid="layout-org-handle"'); // overlays the credit row, ready to grab
    const panelNull = renderToStaticMarkup(
      <LayoutPanel doc={plain} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    expect(panelNull).toContain("主办单位位置：跟随底部");
    expect(panelNull).not.toContain("layout-org-pos-reset");
  });

  it("⑥ density: right panels 228px, left columns unified at 224px (layout shift)", () => {
    const insp = renderToStaticMarkup(
      <Inspector doc={docWith({})} station={1} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
    );
    expect(insp).toContain("w-[228px]");
    const panel = renderToStaticMarkup(
      <LayoutPanel doc={docWith({})} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    expect(panel).toContain("w-[228px]");
    // Layout shift (2026-11-10): the selection editor docks under the
    // rail, so both rails grew to the editor-friendly 224px (w-56) —
    // survey 208→224, course 176→224; the right column stays 228px.
    expect(renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="survey" />)).toContain("w-56");
    expect(renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="course" />)).toContain("w-56");
    expect(
      renderToStaticMarkup(<SelectionDock doc={docWith({})} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} />),
    ).toContain("w-56");
  });

  it("writes the four station pages for screenshotting", () => {
    const cssPath = path.join(HERE, "..", "dist", "assets");
    const cssFile = existsSync(cssPath) ? require("node:fs").readdirSync(cssPath).find((f: string) => f.endsWith(".css")) : null;
    const css = cssFile ? readFileSync(path.join(cssPath, cssFile), "utf8") : "";
    expect(css.length, "built app CSS must exist (run npm run build first)").toBeGreaterThan(10000);

    const frame = (station: 1 | 2 | 3 | 4, body: string) => `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>${css}
html,body{margin:0;padding:0;background:#e2e8f0}
.station-frame{display:flex;flex-direction:column;height:980px;background:#e2e8f0}
.station-head{display:flex;align-items:center;height:52px;background:#fff;border-bottom:1px solid #e2e8f0;padding:0 12px;flex:none;gap:12px}
.station-body{display:flex;height:928px;min-height:0;overflow:hidden}
.station-body>*{height:928px}
.station-centre{flex:1;min-width:0;overflow:auto;display:flex;align-items:flex-start;justify-content:center;padding:16px;background-image:radial-gradient(#94a3b8 0.8px, transparent 0.8px);background-size:18px 18px}
.print-btn{background:#0f172a;color:#fff;border:0;border-radius:8px;padding:7px 14px;font-size:13px;margin-left:auto}
</style></head><body><div class="station-frame">
<div class="station-head"><span style="font-weight:600;font-size:14px">${SAMPLE_MAP.name}</span><span style="margin:0 auto">${renderToStaticMarkup(<StationStepper station={station} onStation={noop} />)}</span><button class="print-btn">打印出图</button></div>
<div class="station-body">${body}</div></div></body></html>`;

    const centre = (doc: MapDoc) =>
      `<div style="width:600px;flex:none">${renderToStaticMarkup(<MapStatic map={doc} className="block h-auto w-full" />)}</div>`;
    const inspector = (doc: MapDoc, station: 1 | 2 | 3) =>
      renderToStaticMarkup(
        <Inspector doc={doc} station={station} selected={null} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
      );

    // Left column (layout shift): rail on top, selection dock below —
    // composed exactly as Editor composes them (flex column).
    const leftCol = (variant: "survey" | "course", doc: MapDoc, selected: { type: "feature" | "control"; id: string } | null) =>
      `<div data-leftcol="1" style="display:flex;flex-direction:column;height:928px;flex:none">${renderToStaticMarkup(
        <SymbolPalette tool="select" onTool={noop} variant={variant} />,
      )}${renderToStaticMarkup(<SelectionDock doc={doc} selected={selected} apply={noop} onSelect={noop} onDeleteSelected={noop} />)}</div>`;
    const selCtl = SAMPLE_MAP.controls.find((c) => c.kind === "control")!;
    const sel3 = { type: "control" as const, id: selCtl.id };

    writeFileSync(path.join(HERE, "proof-station1.html"), frame(1, `${centre(docWith({ base_image: LOGO_PNG }))}${inspector(docWith({ base_image: LOGO_PNG }), 1)}`));
    writeFileSync(path.join(HERE, "proof-station2.html"), frame(2, `${leftCol("survey", docWith({}), null)}${centre(docWith({}))}${inspector(docWith({}), 2)}`));
    // Station 3 is shot with a control SELECTED: its editor sits in the
    // left dock while the description sheet stays in the right column.
    const insp3 = renderToStaticMarkup(
      <Inspector doc={docWith({})} station={3} selected={sel3} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
    );
    writeFileSync(path.join(HERE, "proof-station3.html"), frame(3, `${leftCol("course", docWith({}), sel3)}${centre(docWith({}))}${insp3}`));
    const doc4 = docWith({
      // org_pos pinned: the station-4 shot shows the organizer as a
      // standalone block on the sheet + the panel's 已定位 state.
      layout: { ...UBC_LAYOUT, org_pos: { x: 0.16, y: 0.86 } },
      whiteout_strokes: [
        { points: [[700, 30], [850, 44], [972, 90], [1022, 220]], radius: 55 },
        { points: [[26, 1452], [180, 1436], [380, 1450]], radius: 62 },
      ],
    });
    writeFileSync(
      path.join(HERE, "proof-station4.html"),
      frame(
        4,
        `${renderToStaticMarkup(<LayoutPreview doc={doc4} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} />)}${renderToStaticMarkup(<LayoutPanel doc={doc4} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />)}`,
      ),
    );
    expect(existsSync(path.join(HERE, "proof-station4.html"))).toBe(true);
  });
});
