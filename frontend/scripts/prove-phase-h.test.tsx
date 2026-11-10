// Proofs for Phase H (pipeline stations + survey palette + finished-sheet
// layout + the area-symbol drawing audit Lijian asked for).
// Run:  npx vitest run --config scripts/proof.vitest.config.mts
// Then: cairosvg scripts/proof-layout.svg -o scripts/proof-layout.png -W 1400
//
// What is proven here, with the app's real components and data:
//  1. StationStepper renders the four stations with done/current/todo
//     states and no disabled (gated) station.
//  2. SURVEY_GROUPS covers every symbol exactly once; all ten area
//     symbols are kind "area" and reachable in the survey palette.
//  3. AREA DRAWING AUDIT: the shared draft mechanism (cleanDraftPoints /
//     draftMinPoints — the exact functions Editor.finishDraft calls)
//     accepts click-by-click polygons (incl. the double-click duplicate
//     point) and freehand loops for area symbols, and every area symbol
//     renders as a CLOSED, filled path through the real MapStatic — for
//     both a few-vertex polygon and a many-point freehand-style loop.
//  4. The finished-sheet layout composes on the real renderer: event
//     name, on-sheet pictorial description table (pure symbols), event
//     info, organizer + sponsor credit row, placed sponsor logo; and
//     none of it appears without showLayout.
//  5. LayoutPreview's HTML logo overlays use the same geometry the SVG
//     layer prints (centre fractions, 5.5% height × scale, aspect).

import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MapStatic, descTableHeight } from "../src/components/MapSheet.tsx";
import StationStepper from "../src/components/editor/StationStepper.tsx";
import LayoutPanel from "../src/components/editor/LayoutPanel.tsx";
import LayoutPreview from "../src/components/editor/LayoutPreview.tsx";
import { cleanDraftPoints, draftMinPoints } from "../src/lib/course.ts";
import { SAMPLE_MAP } from "../src/lib/sample.ts";
import { ISOM, SURVEY_GROUPS, SYMBOLS, SYMBOL_BY_CODE } from "../src/lib/symbols.ts";
import {
  DEFAULT_LAYOUT,
  hasLayoutContent,
  layoutOf,
  type MapDoc,
  type MapLayout,
  type Pt,
  type SheetData,
} from "../src/lib/types.ts";

const here = dirname(fileURLToPath(import.meta.url));
const noopApply = () => undefined;

const AREA_CODES = [
  "open_land", "rough_open", "forest_slow", "forest_difficult", "vegetation_impassable",
  "lake", "marsh", "stony_ground", "paved_area", "building",
] as const;

const AREA_FILL: Record<string, string> = {
  open_land: ISOM.yellow,
  rough_open: ISOM.yellowLight,
  forest_slow: ISOM.green1,
  forest_difficult: ISOM.green2,
  vegetation_impassable: ISOM.green3,
  lake: ISOM.blue,
  paved_area: ISOM.paved,
  building: ISOM.black,
};

/** A wobbly closed loop like a freehand drag produces (many points). */
function freehandLoop(cx: number, cy: number, r: number, n = 24): Pt[] {
  const pts: Pt[] = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2;
    const rr = r * (1 + 0.14 * Math.sin(a * 3 + 1));
    pts.push([Math.round(cx + rr * Math.cos(a)), Math.round(cy + rr * Math.sin(a))]);
  }
  return pts;
}

describe("phase-h station stepper", () => {
  it("renders four stations, states follow position, nothing is gated", () => {
    const html = renderToStaticMarkup(<StationStepper station={3} onStation={() => undefined} />);
    for (const name of ["制作地图", "实勘修图", "线路设计", "版面设计"]) expect(html).toContain(name);
    expect(html).toContain('data-testid="station-1" data-state="done"');
    expect(html).toContain('data-testid="station-2" data-state="done"');
    expect(html).toContain('data-testid="station-3" data-state="current"');
    expect(html).toContain('data-testid="station-4" data-state="todo"');
    expect(html).toContain('aria-current="step"');
    expect(html).not.toContain("disabled");
    const first = renderToStaticMarkup(<StationStepper station={1} onStation={() => undefined} />);
    expect(first).toContain('data-testid="station-1" data-state="current"');
  });
});

describe("phase-h survey palette + area drawing audit", () => {
  it("survey groups cover every symbol exactly once", () => {
    const grouped = SURVEY_GROUPS.flatMap((g) => g.codes).sort();
    const all = SYMBOLS.map((s) => s.code).sort();
    expect(grouped).toEqual(all);
  });

  it("all ten area symbols are area-kind and in the survey palette", () => {
    const grouped = new Set(SURVEY_GROUPS.flatMap((g) => g.codes));
    for (const code of AREA_CODES) {
      expect(SYMBOL_BY_CODE[code]?.kind, code).toBe("area");
      expect(grouped.has(code), code).toBe(true);
    }
  });

  it("draft finish rules: click polygons and freehand loops survive, area needs 3 points", () => {
    // click-by-click: 5 vertices + the duplicate point a double-click adds
    const click: Pt[] = [[0, 0], [80, 0], [100, 60], [40, 90], [0, 50], [0, 50]];
    expect(cleanDraftPoints(click, 4)).toHaveLength(5);
    // freehand: 24 loop points spaced ~16 units apart, tol 4 (k=0.5) keeps all
    const loop = freehandLoop(200, 200, 60);
    expect(cleanDraftPoints(loop, 4)).toHaveLength(24);
    expect(draftMinPoints("area")).toBe(3);
    expect(draftMinPoints("line")).toBe(2);
    // a two-point "area" can never close — the guard finishDraft applies
    expect(cleanDraftPoints([[0, 0], [50, 50]], 4).length).toBeLessThan(draftMinPoints("area"));
  });

  it("every area symbol renders closed + filled for polygon and freehand shapes", () => {
    for (const code of AREA_CODES) {
      const sheet: SheetData = {
        name: `area-${code}`,
        scale: 5000,
        width: 400,
        height: 300,
        contour_interval: 5,
        features: [
          { id: "poly", symbol: code, points: [[40, 40], [200, 30], [260, 120], [120, 160], [30, 110]], text: null },
          { id: "free", symbol: code, points: freehandLoop(180, 230, 45), text: null },
        ],
        controls: [],
      };
      const svg = renderToStaticMarkup(<MapStatic map={sheet} showMarginalia={false} />);
      const closed = svg.match(/ Z"/g) ?? svg.match(/Z/g) ?? [];
      expect(closed.length, `${code} closed paths`).toBeGreaterThanOrEqual(2);
      if (code === "marsh") expect(svg).toContain("-marsh)");
      else if (code === "stony_ground") expect(svg).toContain("-stony)");
      else expect(svg, `${code} fill`).toContain(`fill="${AREA_FILL[code]}"`);
    }
  });
});

// A real, well-formed 8x8 PNG (magenta block). The commonly copied 1x1
// transparent-pixel base64 is rejected by cairo's PNG loader
// (CAIRO_STATUS_NO_MEMORY), which would break the cairosvg proof render.
const LOGO_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEUlEQVR4nGO4KdKDFTEMLQkA5yReQbswaBEAAAAASUVORK5CYII=";

const TEST_LAYOUT: MapLayout = {
  event_name: "城市定向挑战赛",
  organizer: "市定向运动协会",
  show_desc: true,
  sponsors: [
    { id: "sp1", name: "山地户外", logo: LOGO_PNG, x: 0.5, y: 0.93, scale: 1, aspect: 2 },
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

function layoutDoc(): MapDoc {
  return {
    id: "proof",
    name: SAMPLE_MAP.name,
    description: "",
    scale: SAMPLE_MAP.scale,
    width: SAMPLE_MAP.width,
    height: SAMPLE_MAP.height,
    contour_interval: 5,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: TEST_LAYOUT,
    whiteout_strokes: [],
    features: SAMPLE_MAP.features,
    controls: SAMPLE_MAP.controls,
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
  };
}

describe("phase-h finished-sheet layout", () => {
  it("layout model helpers: defaults are unconfigured, content flips the switch", () => {
    expect(hasLayoutContent(DEFAULT_LAYOUT)).toBe(false);
    expect(hasLayoutContent(TEST_LAYOUT)).toBe(true);
    expect(hasLayoutContent({ ...DEFAULT_LAYOUT, organizer: "某协会" })).toBe(true);
    expect(layoutOf({}).event_name).toBe("");
    expect(layoutOf({ layout: TEST_LAYOUT }).sponsors).toHaveLength(2);
  });

  it("composes the finished sheet on the real renderer", () => {
    const doc = layoutDoc();
    const svg = renderToStaticMarkup(<MapStatic map={doc} showLayout testId="proof-layout" />);
    const out = join(here, "proof-layout.svg");
    writeFileSync(out, svg);
    expect(svg).toContain("城市定向挑战赛");
    expect(svg).toContain('data-testid="layout-desc-table"');
    // pictorial, not text: control 33 is 巨石 -> IOF symbol 2.4 in the D cell
    expect(svg).toContain('data-testid="iof-symbol-2.4"');
    expect(svg).toContain('data-testid="layout-event-info"');
    // the info column wraps at 16 chars/line, so the meeting point lands
    // on two lines: "集合点：Main Mall 南端" + "广场"
    expect(svg).toContain("集合点：Main Mall 南端");
    expect(svg).toContain(">广场<");
    expect(svg).toContain("主办单位：市定向运动协会");
    expect(svg).toContain("赞助单位：清泉饮水");
    expect(svg).toContain('data-testid="layout-sponsor-sp1"');
    expect(svg).toContain(LOGO_PNG.slice(0, 40));
    console.log(`finished-sheet proof -> ${out} (${svg.length} bytes)`);
  });

  it("no layout furniture without showLayout", () => {
    const doc = layoutDoc();
    const svg = renderToStaticMarkup(<MapStatic map={doc} />);
    expect(svg).not.toContain("layout-desc-table");
    expect(svg).not.toContain("主办单位");
  });

  it("description table height matches the row plan", () => {
    // title 32 + info 24 + head 20 + (start + 5 controls) * 23 + finish 22
    expect(descTableHeight(SAMPLE_MAP.controls)).toBe(32 + 24 + 20 + 6 * 23 + 22);
  });

  it("preview overlays use the print geometry; panel reflects the print rule", () => {
    const doc = layoutDoc();
    const preview = renderToStaticMarkup(
      <LayoutPreview doc={doc} apply={noopApply} onBeginDrag={() => undefined} selSponsor="sp1" onSelSponsor={() => undefined} />,
    );
    expect(preview).toContain('data-testid="layout-logo-sp1"');
    expect(preview).toContain("left:50%");
    expect(preview).toContain("top:93%");
    expect(preview).toContain("height:5.5%");
    // the SVG inside the preview must NOT also draw the logo (no double render)
    expect(preview).not.toContain('data-testid="layout-sponsor-sp1"');
    const panel = renderToStaticMarkup(
      <LayoutPanel doc={doc} apply={noopApply} selSponsor={null} onSelSponsor={() => undefined} />,
    );
    expect(panel).toContain('data-testid="layout-event-name"');
    expect(panel).toContain("不再单独成页");
  });
});
