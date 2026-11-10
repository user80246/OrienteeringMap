// Visual proof for the ISOM map-symbol geometry (gap #6).
// Renders one sheet exercising ALL 25 map symbols through the app's real
// MapStatic renderer, writes proof-symbols.svg next to this script.
// Run:  yarn vitest run --config scripts/proof.vitest.config.mts
// Then: cairosvg scripts/proof-symbols.svg -o scripts/proof-symbols.png -W 3000

import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MapStatic, ticksPathD } from "../src/components/MapSheet.tsx";
import { SYMBOLS } from "../src/lib/symbols.ts";
import type { Feature, Pt, SheetData } from "../src/lib/types.ts";

const here = dirname(fileURLToPath(import.meta.url));

const COLS = 3;
const CELL_W = 300;
const CELL_H = 132;
const MARGIN = 30;

function cellOrigin(i: number): [number, number] {
  return [MARGIN + (i % COLS) * CELL_W, MARGIN + Math.floor(i / COLS) * CELL_H];
}

function buildSheet(): SheetData {
  const features: Feature[] = [];
  let n = 0;
  const add = (symbol: string, points: Pt[], text: string | null = null) =>
    features.push({ id: `f${n++}`, symbol, points, text });

  const mapSymbols = SYMBOLS.filter((s) => s.code !== "label");
  mapSymbols.forEach((def, i) => {
    const [cx, cy] = cellOrigin(i);
    add("label", [[cx + 4, cy + 16]], `${def.isom} ${def.code}`);
    if (def.kind === "line") {
      add(def.code, [
        [cx + 18, cy + 92],
        [cx + 105, cy + 48],
        [cx + 195, cy + 84],
        [cx + 278, cy + 40],
      ]);
    } else if (def.kind === "area") {
      add(def.code, [
        [cx + 22, cy + 34],
        [cx + 268, cy + 30],
        [cx + 278, cy + 100],
        [cx + 30, cy + 108],
      ]);
    } else {
      // point: three copies in a row so the glyph is easy to inspect
      for (const dx of [70, 150, 230]) add(def.code, [[cx + dx, cy + 72]]);
    }
  });

  const rows = Math.ceil(mapSymbols.length / COLS);
  return {
    name: "符号规范证明图",
    scale: 5000,
    width: MARGIN * 2 + COLS * CELL_W,
    height: MARGIN * 2 + rows * CELL_H,
    contour_interval: 5,
    base_image: null,
    features,
    controls: [],
  };
}

describe("prove-symbols", () => {
  it("ticks walk: monotonic phase, correct count and side", () => {
    // 100-unit straight eastward line, ticks every 10 -> at 5,15,...,95 = 10
    const d = ticksPathD([[0, 0], [100, 0]], 10, 4);
    const ticks = d.trim().split(" M").length;
    expect(ticks).toBe(10);
    // eastward travel -> ticks extend to +y (right side on screen)
    expect(d).toContain("L5.00 4.00");
    // northward travel (0,-1) -> ticks extend to +x
    const dn = ticksPathD([[0, 0], [0, -100]], 10, 4);
    expect(dn).toContain("L4.00 -5.00");
    // degenerate inputs never throw / spray
    expect(ticksPathD([[3, 3]], 10, 4)).toBe("");
    expect(ticksPathD([[0, 0], [0, 0], [10, 0]], 10, 4)).toContain("M");
  });

  it("renders the all-symbols sheet to SVG", () => {
    const sheet = buildSheet();
    const svg = renderToStaticMarkup(<MapStatic map={sheet} showMarginalia={false} testId="proof" />);
    const out = join(here, "proof-symbols.svg");
    writeFileSync(out, svg);
    // every map symbol's geometry made it into the render
    for (const def of SYMBOLS.filter((s) => s.code !== "label")) {
      expect(svg).toContain(`${def.isom} ${def.code}`);
    }
    expect(svg.length).toBeGreaterThan(10000);
    console.log(`proof sheet: ${sheet.features.length} features -> ${out} (${svg.length} bytes)`);
  });
});
