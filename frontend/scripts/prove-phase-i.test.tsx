// Phase I proof — whiteout brush （刷白修边）, station 4 （版面设计）.
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-phase-i.test.tsx
// Then: ~/workspace/tools/orienteering-venv/bin/python scripts/prove-phase-i-pixels.py
//   (rasterises proof-whiteout-fixture.svg + proof-whiteout.svg written
//   here and asserts sampled pixels: whitened band white, untouched
//   content coloured, a sponsor logo sitting ON a stroke still
//   visible — furniture always paints above the whiteout.)
//
// The brush replaced an earlier polygon-cut design on Lijian's word
// (2026-11-10): a cut edge looks ugly; a brushed edge must be SMOOTH —
// strokes render as Catmull-Rom smooth paths with round caps/joins,
// never polylines or dot strings. The markup assertions below pin the
// curve commands and the paint order (content → whiteout → furniture).

import { writeFileSync } from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MapStatic, layoutDescOrigin, layoutTitleAnchor } from "@/components/MapSheet";
import LayoutPanel from "@/components/editor/LayoutPanel";
import LayoutPreview from "@/components/editor/LayoutPreview";
import { SAMPLE_MAP } from "@/lib/sample";
import {
  whiteoutStrokesOf,
  type Control,
  type MapDoc,
  type MapLayout,
  type SheetData,
  type WhiteoutStroke,
} from "@/lib/types";

const HERE = path.dirname(new URL(import.meta.url).pathname);

// Same 8x8 magenta PNG as the Phase H proof (cairosvg-safe).
const LOGO_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEUlEQVR4nGO4KdKDFTEMLQkA5yReQbswaBEAAAAASUVORK5CYII=";

// The UBC campus race set (same fixture family as the Phase H proof).
const UBC_LAYOUT: MapLayout = {
  event_name: "城市定向挑战赛",
  organizer: "市定向运动协会",
  show_desc: true,
  sponsors: [{ id: "sp1", name: "山地户外", logo: LOGO_PNG, x: 0.5, y: 0.93, scale: 1, aspect: 2 }],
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
    id: "proof-i",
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
    layout: UBC_LAYOUT,
    whiteout_strokes: [],
    features: SAMPLE_MAP.features,
    controls: SAMPLE_MAP.controls,
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
    ...patch,
  };
}

const WAVY: WhiteoutStroke = {
  points: [
    [700, 30],
    [820, 44],
    [930, 30],
    [1012, 52],
    [1022, 180],
    [1006, 300],
    [1020, 430],
  ],
  radius: 55,
};

describe("phase-i whiteout brush", () => {
  it("model helper: missing field -> [], valid strokes pass, junk dropped", () => {
    expect(whiteoutStrokesOf({})).toEqual([]);
    expect(whiteoutStrokesOf({ whiteout_strokes: [] })).toEqual([]);
    expect(whiteoutStrokesOf({ whiteout_strokes: [WAVY] })).toEqual([WAVY]);
    expect(
      whiteoutStrokesOf({
        whiteout_strokes: [
          { points: [], radius: 10 },
          { points: [[1, 1]], radius: 0 },
          WAVY,
        ] as WhiteoutStroke[],
      }),
    ).toEqual([WAVY]);
  });

  it("renders strokes as SMOOTH white paths (bézier curves, round cap/join) + dabs for single points", () => {
    const doc = docWith({ whiteout_strokes: [WAVY, { points: [[80, 80]], radius: 30 }] });
    const svg = renderToStaticMarkup(<MapStatic map={doc} />);
    expect(svg).toContain('data-testid="whiteout-layer"');
    const strokeTag = svg.match(/<path[^>]*data-testid="whiteout-stroke"[^>]*>/);
    expect(strokeTag, "whiteout stroke path").not.toBeNull();
    expect(strokeTag![0]).toContain('stroke="#fff"');
    expect(strokeTag![0]).toContain('stroke-linecap="round"');
    expect(strokeTag![0]).toContain('stroke-linejoin="round"');
    expect(strokeTag![0]).toContain('stroke-width="110"'); // diameter = 2 × radius 55
    const d = strokeTag![0].match(/ d="([^"]+)"/)?.[1] ?? "";
    expect(d, "stroke path uses bézier C commands (smooth, no polyline zigzag)").toContain("C");
    expect(svg).toContain('data-testid="whiteout-dab"');
  });

  it("paint order: course < whiteout < layout furniture (title, desc, sponsor logo)", () => {
    const doc = docWith({ whiteout_strokes: [WAVY] });
    const svg = renderToStaticMarkup(<MapStatic map={doc} showLayout />);
    const iCourse = svg.indexOf('data-testid="course-layer"');
    const iWhite = svg.indexOf('data-testid="whiteout-layer"');
    const iTitle = svg.indexOf('data-testid="layout-title-block"');
    const iSponsor = svg.indexOf('data-testid="layout-sponsor-sp1"');
    expect(iCourse).toBeGreaterThan(-1);
    expect(iWhite).toBeGreaterThan(iCourse);
    expect(iTitle).toBeGreaterThan(iWhite);
    expect(iSponsor).toBeGreaterThan(iWhite);
  });

  it("no strokes -> no whiteout layer (legacy maps unchanged)", () => {
    const svg = renderToStaticMarkup(<MapStatic map={docWith({})} showLayout />);
    expect(svg).not.toContain("whiteout-layer");
  });

  it("panel: brush controls present; status + undo + clear once strokes exist", () => {
    const noop = () => {};
    const empty = renderToStaticMarkup(
      <LayoutPanel doc={docWith({})} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    expect(empty).toContain('data-testid="layout-brush-toggle"');
    expect(empty).toContain('data-testid="layout-brush-size"');
    expect(empty).not.toContain('data-testid="layout-brush-undo"');
    const brushed = renderToStaticMarkup(
      <LayoutPanel doc={docWith({ whiteout_strokes: [WAVY, WAVY] })} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={true} onBrushModeChange={noop} brushRadius={40} onBrushRadiusChange={noop} />,
    );
    expect(brushed).toContain("已刷 2 笔");
    expect(brushed).toContain('data-testid="layout-brush-undo"');
    expect(brushed).toContain('data-testid="layout-brush-clear"');
    expect(brushed).toContain('data-testid="layout-brush-hint"');
    // Panel order per Lijian's workflow: brush FIRST, then event name.
    expect(brushed.indexOf("layout-brush-toggle")).toBeLessThan(brushed.indexOf("layout-event-name"));
    expect(brushed.indexOf("layout-event-name")).toBeLessThan(brushed.indexOf("layout-sponsor-add-name"));
  });

  it("panel inputs and the rendered sheet share one state (live generation)", () => {
    const noop = () => {};
    const doc = docWith({});
    const panel = renderToStaticMarkup(
      <LayoutPanel doc={doc} apply={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} onBrushRadiusChange={noop} />,
    );
    // The panel's controlled inputs carry the document values…
    expect(panel).toContain("Main Mall 南端广场");
    expect(panel).toContain("城市定向挑战赛");
    // …and the same document renders them into the sheet's info block.
    const svg = renderToStaticMarkup(<MapStatic map={doc} showLayout />);
    expect(svg).toContain("赛事信息");
    expect(svg).toContain("Main Mal"); // wrapped lines: 集合点：Main Mall 南端广场
  });

  it("preview inherits the whiteout + logo overlay stays available above it; drag handles at default geometry", () => {
    const noop = () => {};
    const doc = docWith({ whiteout_strokes: [WAVY] });
    const html = renderToStaticMarkup(
      <LayoutPreview doc={doc} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={false} onBrushModeChange={noop} brushRadius={26} />,
    );
    expect(html).toContain('data-testid="whiteout-layer"');
    expect(html).toContain('data-testid="layout-logo-sp1"');
    expect(html).toContain('data-testid="layout-title-handle"');
    expect(html).toContain('data-testid="layout-desc-handle"');
    // Default desc origin = 图四 composition (right column).
    const o = layoutDescOrigin(doc);
    expect(o).toEqual({ x: doc.width - 26 - 204, y: 116 });
    const leftPct = html.match(/data-testid="layout-desc-handle"[^>]*style="[^"]*left:([\d.]+)%/);
    expect(leftPct, "desc handle left%").not.toBeNull();
    expect(Math.abs(Number(leftPct![1]) - (o.x / doc.width) * 100)).toBeLessThan(0.01);
    // Brush mode swaps the handles for the brush overlay.
    const brush = renderToStaticMarkup(
      <LayoutPreview doc={doc} apply={noop} onBeginDrag={noop} selSponsor={null} onSelSponsor={noop} brushMode={true} onBrushModeChange={noop} brushRadius={26} />,
    );
    expect(brush).toContain('data-testid="whiteout-draw-overlay"');
  });

  it("dragged positions take effect in the SAME geometry the printer uses", () => {
    const moved = docWith({
      layout: { ...UBC_LAYOUT, desc_pos: { x: 0.04, y: 0.55 }, title_pos: { x: 0.3, y: 0.06 } },
    });
    expect(layoutDescOrigin(moved)).toEqual({ x: 42, y: 816.8 });
    expect(layoutTitleAnchor(moved)).toEqual({ x: 315, y: 89.1 });
    const svg = renderToStaticMarkup(<MapStatic map={moved} showLayout />);
    // Title text sits at the dragged anchor.
    expect(svg).toContain('x="315"');
    expect(svg).toContain('y="89.1"');
    // Desc table's first cells sit at the dragged origin.
    const seg = svg.slice(svg.indexOf('data-testid="layout-desc-table"'), svg.indexOf('data-testid="layout-desc-table"') + 600);
    expect(seg).toContain('x="42"');
    expect(seg).toContain('y="816.8"');
    // Event info follows the table to the dragged position.
    const info = svg.slice(svg.indexOf('data-testid="layout-event-info"'));
    expect(info.slice(0, 300)).toContain('x="42"');
    // Defaults stay exactly where Phase H put them.
    const plain = docWith({});
    expect(layoutTitleAnchor(plain)).toEqual({ x: 525, y: 58 });
    expect(layoutDescOrigin(plain)).toEqual({ x: 820, y: 116 });
  });

  it("writes the eyeball proof sheet (sample map, brushed corners, logo on whiteout)", () => {
    // Two overlapping wavy strokes per corner: the union reads as one
    // hand-brushed irregular edge cutting INTO the map (Seymour-style).
    const trInner: WhiteoutStroke = {
      points: [
        [700, 92],
        [850, 108],
        [972, 148],
        [1028, 260],
      ],
      radius: 42,
    };
    const blInner: WhiteoutStroke = {
      points: [
        [30, 1330],
        [118, 1382],
        [92, 1462],
      ],
      radius: 46,
    };
    const bottomLeft: WhiteoutStroke = {
      points: [
        [26, 1452],
        [150, 1436],
        [280, 1450],
        [420, 1438],
      ],
      radius: 62,
    };
    const trGreen: WhiteoutStroke = {
      points: [
        [738, 252],
        [828, 234],
        [912, 264],
      ],
      radius: 40,
    };
    const doc = docWith({
      whiteout_strokes: [WAVY, trInner, trGreen, bottomLeft, blInner],
      layout: {
        ...UBC_LAYOUT,
        sponsors: [{ id: "sp1", name: "山地户外", logo: LOGO_PNG, x: 0.13, y: 0.955, scale: 1.4, aspect: 2 }],
      },
    });
    const svg = renderToStaticMarkup(<MapStatic map={doc} showLayout />);
    writeFileSync(path.join(HERE, "proof-whiteout.svg"), svg);
    expect(svg).toContain('data-testid="whiteout-layer"');
  });

  it("writes the pixel fixture (deterministic sine band; python re-derives it)", () => {
    // Band: y = 150 + 12·sin((x−20)/45), x = 20..380 step 15, radius 20.
    const pts: [number, number][] = [];
    for (let x = 20; x <= 380; x += 15) pts.push([x, Math.round((150 + 12 * Math.sin((x - 20) / 45)) * 10) / 10]);
    const ctl = (id: string, x: number, y: number, code: number): Control => ({
      id,
      kind: "control",
      x,
      y,
      code,
      c: "",
      d: "",
      e: "",
      f: "",
      g: "",
      h: "",
    });
    const fixture: SheetData = {
      name: "像素证明",
      width: 400,
      height: 300,
      scale: 4000,
      contour_interval: 2.5,
      base_image: null,
      base_opacity: 0.6,
      base_visible: true,
      features: [{ id: "bg", symbol: "open_land", points: [[0, 0], [400, 0], [400, 300], [0, 300]], text: null }],
      controls: [ctl("c-on", 200, 150, 31), ctl("c-off", 330, 60, 32)],
      whiteout_strokes: [{ points: pts, radius: 20 }],
      layout: {
        ...UBC_LAYOUT,
        event_name: "像素证明赛",
        show_desc: false,
        event_info: { ...UBC_LAYOUT.event_info, show: false },
        sponsors: [{ id: "sp1", name: "徽标", logo: LOGO_PNG, x: 0.5, y: 0.5, scale: 1, aspect: 2 }],
      },
    };
    const svg = renderToStaticMarkup(<MapStatic map={fixture} showLayout />);
    writeFileSync(path.join(HERE, "proof-whiteout-fixture.svg"), svg);
    expect(svg).toContain('data-testid="whiteout-layer"');
  });
});
