// Local edition v1.4 proof — 回程自动对齐 (OOM round-trip auto-align).
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-return-align.test.tsx
//
// The workflow: base map -> survey edits -> export .omap -> refine in
// OpenOrienteering Mapper -> export the whole sheet as an image ->
// import it back as the underlay for course design. The import must
// land the refined picture EXACTLY where the old underlay was, with
// no manual drag calibration. All the geometry lives in the pure
// lib/basePlacement.ts; this file pins its branches:
//   meet fit / placement rect (the renderer's own formula),
//   transform inversion (round-trip property),
//   inherit (aspect matches), width-anchor (aspect off by >1% —
//   the export was probably cropped; width + top-left anchoring,
//   never a non-uniform stretch), fallback (no old underlay ->
//   full paper width, centred).
// Plus SSR assertions that station 1's base panel exposes the
// 回程对齐 entry in both underlay states.

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  basePlacementRect,
  meetFitRect,
  planBaseReturn,
  transformForPlacement,
  type SheetRect,
} from "@/lib/basePlacement";
import { baseImageTransform } from "@/components/MapSheet";
import Inspector from "@/components/editor/Inspector";
import { DEFAULT_LAYOUT, type MapDoc, type SheetData } from "@/lib/types";

const noop = () => undefined;
// A4 landscape in sheet units (297 x 210 mm, U_PER_MM = 5).
const SHEET = { width: 1485, height: 1050 };

const close = (a: number, b: number) => expect(a).toBeCloseTo(b, 6);
function rectClose(r: SheetRect, x: number, y: number, w: number, h: number) {
  close(r.x, x);
  close(r.y, y);
  close(r.w, w);
  close(r.h, h);
}

describe("meetFitRect: the renderer's xMidYMid meet placement", () => {
  it("wide image spans the width, centred vertically", () => {
    rectClose(meetFitRect(SHEET, { w: 2000, h: 1000 }), 0, 153.75, 1485, 742.5);
  });
  it("tall image spans the height, centred horizontally", () => {
    rectClose(meetFitRect(SHEET, { w: 1000, h: 2000 }), 480, 0, 525, 1050);
  });
  it("sheet-aspect image fills the sheet exactly", () => {
    rectClose(meetFitRect(SHEET, { w: 2970, h: 2100 }), 0, 0, 1485, 1050);
  });
  it("only the aspect ratio matters, not the pixel size", () => {
    expect(meetFitRect(SHEET, { w: 200, h: 100 })).toEqual(meetFitRect(SHEET, { w: 2000, h: 1000 }));
  });
  it("degenerate natural size is rejected", () => {
    expect(() => meetFitRect(SHEET, { w: 0, h: 100 })).toThrow(RangeError);
  });
});

describe("basePlacementRect: meet fit + calibration transform", () => {
  it("identity transform reproduces the meet fit", () => {
    const nat = { w: 2000, h: 1000 };
    expect(basePlacementRect(SHEET, { dx: 0, dy: 0, scale: 1 }, nat)).toEqual(meetFitRect(SHEET, nat));
  });
  it("scale is about the sheet centre, translation outermost", () => {
    // fit rect (0, 153.75, 1485, 742.5); centre (742.5, 525).
    const r = basePlacementRect(SHEET, { dx: 50, dy: -30, scale: 2 }, { w: 2000, h: 1000 });
    rectClose(r, -692.5, -247.5, 2970, 1485);
  });
  it("agrees with the renderer's transform string convention", () => {
    // MapSheet emits translate(cx+dx cy+dy) scale(s) translate(-cx -cy):
    // a point p maps to (cx+dx) + s*(p-cx) — the formula above.
    const s = baseImageTransform({ width: 1485, height: 1050, base_transform: { dx: 50, dy: -30, scale: 2 } } as unknown as SheetData);
    expect(s).toBe("translate(792.5 495) scale(2) translate(-742.5 -525)");
  });
});

describe("transformForPlacement: the inverse, anchored top-left + width", () => {
  it("round-trips through basePlacementRect for assorted targets", () => {
    const cases = [
      { nat: { w: 2000, h: 1000 }, target: { x: 10, y: 20, w: 1200 } },
      { nat: { w: 1000, h: 2000 }, target: { x: -100, y: 0, w: 525 } },
      { nat: { w: 2970, h: 2100 }, target: { x: 0, y: 0, w: 1485 } },
      { nat: { w: 1600, h: 1600 }, target: { x: 300, y: -50, w: 900 } },
    ];
    for (const { nat, target } of cases) {
      const bt = transformForPlacement(SHEET, target, nat);
      const r = basePlacementRect(SHEET, bt, nat);
      rectClose(r, target.x, target.y, target.w, (target.w * nat.h) / nat.w);
    }
  });
  it("never stretches: rendered height always follows the image aspect", () => {
    const bt = transformForPlacement(SHEET, { x: 0, y: 0, w: 1000 }, { w: 2000, h: 1000 });
    close(basePlacementRect(SHEET, bt, { w: 2000, h: 1000 }).h, 500);
  });
});

describe("planBaseReturn: inherit / width-anchor / fallback", () => {
  // Old underlay: 2400x1600 photo (aspect 1.5), calibrated by hand.
  const oldNat = { w: 2400, h: 1600 };
  const oldRect = basePlacementRect(SHEET, { dx: 20, dy: 10, scale: 1.2 }, oldNat);

  it("inherit: same aspect at a different pixel size lands on the old rect exactly", () => {
    const newNat = { w: 3000, h: 2000 };
    const plan = planBaseReturn(SHEET, oldRect, newNat);
    expect(plan.mode).toBe("inherit");
    close(plan.aspectDelta ?? -1, 0);
    const r = basePlacementRect(SHEET, plan.transform, newNat);
    rectClose(r, oldRect.x, oldRect.y, oldRect.w, oldRect.h);
  });
  it("inherit: a sub-1% aspect wobble (0.5%) still counts as matching", () => {
    const plan = planBaseReturn(SHEET, oldRect, { w: 3015, h: 2000 }); // aspect 1.5075
    expect(plan.mode).toBe("inherit");
    close(plan.aspectDelta ?? -1, 0.005);
  });
  it("width-anchor: aspect off by 2% anchors width + top-left, height follows aspect", () => {
    const newNat = { w: 3060, h: 2000 }; // aspect 1.53, delta = 2%
    const plan = planBaseReturn(SHEET, oldRect, newNat);
    expect(plan.mode).toBe("width-anchor");
    close(plan.aspectDelta ?? -1, 0.02);
    const r = basePlacementRect(SHEET, plan.transform, newNat);
    close(r.x, oldRect.x);
    close(r.y, oldRect.y);
    close(r.w, oldRect.w);
    close(r.h, oldRect.w / 1.53);
    expect(Math.abs(r.h - oldRect.h)).toBeGreaterThan(1); // NOT forced onto the old height
  });
  it("width-anchor: a heavily cropped export (aspect 2.0 vs 1.5) never stretches", () => {
    const newNat = { w: 3000, h: 1500 };
    const plan = planBaseReturn(SHEET, oldRect, newNat);
    expect(plan.mode).toBe("width-anchor");
    const r = basePlacementRect(SHEET, plan.transform, newNat);
    close(r.w / r.h, 2.0); // rendered aspect == image aspect, always
  });
  it("fallback: no old underlay -> full paper width, vertically centred", () => {
    const plan = planBaseReturn(SHEET, null, { w: 2000, h: 1000 });
    expect(plan.mode).toBe("fallback");
    expect(plan.aspectDelta).toBeNull();
    rectClose(basePlacementRect(SHEET, plan.transform, { w: 2000, h: 1000 }), 0, 153.75, 1485, 742.5);
  });
  it("fallback: a tall image overflows top/bottom symmetrically rather than shrinking to fit", () => {
    const plan = planBaseReturn(SHEET, null, { w: 1000, h: 2000 });
    const r = basePlacementRect(SHEET, plan.transform, { w: 1000, h: 2000 });
    close(r.w, 1485);
    close(r.h, 2970);
    close(r.y, (1050 - 2970) / 2);
  });
  it("degenerate new image is rejected before anything is stored", () => {
    expect(() => planBaseReturn(SHEET, oldRect, { w: 0, h: 0 })).toThrow(RangeError);
    expect(() => planBaseReturn(SHEET, null, { w: -5, h: 10 })).toThrow(RangeError);
  });
});

function docWith(patch: Partial<MapDoc>): MapDoc {
  return {
    id: "proof-return-align",
    name: "回程对齐证明图",
    description: "",
    scale: 4000,
    width: 1485,
    height: 1050,
    contour_interval: 5,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: DEFAULT_LAYOUT,
    whiteout_strokes: [],
    features: [],
    controls: [],
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
    ...patch,
  };
}

describe("station 1 base panel: the 回程对齐 entry", () => {
  it("with an underlay: entry sits next to replace/remove and explains the inherit behaviour", () => {
    const html = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({ base_image: "data:image/png;base64,iVBORw0KGgo=" }),
        station: 1,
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
      }),
    );
    expect(html).toContain('data-testid="base-return-align-button"');
    expect(html).toContain('data-testid="base-return-file-input"');
    // v1.6: the button label is two lines （回程对齐 / 导入 OOM 精修图)
    // — the single-line "回程对齐：导入 OOM 精修图" overflowed the
    // 228px panel and clipped the last character (user photo).
    expect(html).toContain("回程对齐");
    expect(html).toContain("导入 OOM 精修图");
    expect(html).not.toContain("回程对齐：导入 OOM 精修图");
    expect(html).toContain("自动对齐到当前底图的位置与大小");
    // The ordinary upload path is untouched, side by side.
    expect(html).toContain('data-testid="base-image-replace-button"');
    expect(html).toContain('data-testid="base-image-file-input"');
  });
  it("without an underlay: the entry still exists and states the fallback placement", () => {
    const html = renderToStaticMarkup(
      createElement(Inspector, {
        doc: docWith({}),
        station: 1,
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
      }),
    );
    expect(html).toContain('data-testid="base-return-align-button"');
    expect(html).toContain("按纸面宽度居中放入");
    expect(html).toContain('data-testid="base-image-upload-button"');
  });
});
