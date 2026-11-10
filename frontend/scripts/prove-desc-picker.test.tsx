// Proof for the Phase G symbol picker (Purple Pen-style palettes).
// Covers, against the app's REAL code (iofDesc resolution + palette
// builders, the real DescriptionSheet and DescSymbolField components):
//  - palette composition per column from the symbol data,
//  - vocab-twin write-back rules,
//  - regression: vocab-only controls resolve exactly as in Phase E,
//  - precedence: an explicit symbol id (2.10 壕沟, a D symbol with NO
//    vocab twin) wins over the vocab mapping; sym-only data falls back
//    to the symbol's Chinese name in text mode.
// Also writes standalone SVG renders (pictorial + text tables with
// 2.10 in rows 33/34, and the column-D palette grid) for eyeballing:
//   cairosvg /tmp/sample-desc-picker.svg -o /tmp/sample-desc-picker.png
//   cairosvg /tmp/palette-d.svg -o /tmp/palette-d.png
//
// Run:  yarn vitest run --config scripts/proof.vitest.config.mts

import { writeFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import DescriptionSheet from "../src/components/DescriptionSheet.tsx";
import DescSymbolField from "../src/components/editor/DescSymbolField.tsx";
import { controlNumbers, courseLengthMeters, courseSequence, formatDistance, unitsToMeters } from "../src/lib/course.ts";
import { setDescMode } from "../src/lib/descMode.ts";
import { symbolPaths } from "../src/lib/iofGeometry.ts";
import { cellSymbolId, cellTextValue, getIofSymbol, iofIdFor, paletteFor, vocabLabelForSymbol } from "../src/lib/iofDesc.ts";
import { SAMPLE_MAP } from "../src/lib/sample.ts";
import type { Control } from "../src/lib/types.ts";

const by33 = SAMPLE_MAP.controls.find((c) => c.code === 33) as Control;
const by34 = SAMPLE_MAP.controls.find((c) => c.code === 34) as Control;
/** Row 33: vocab stays 巨石 but d_sym points at 2.10 (explicit wins).
 *  Row 34: exactly what the picker writes for 2.10 (no twin): d = zh name. */
const controls: Control[] = SAMPLE_MAP.controls.map((c) =>
  c.code === 33 ? { ...c, d_sym: "2.10" } : c.code === 34 ? { ...c, d: "壕沟", d_sym: "2.10" } : c,
);

describe("palette composition (paletteFor, real symbol data)", () => {
  it("C = 11 kind-C tiles", () => {
    const p = paletteFor("c");
    expect(p).toHaveLength(1);
    expect(p[0].symbols).toHaveLength(11);
    expect(p[0].symbols.every((s) => s.kind === "C")).toBe(true);
  });
  it("D = 73 unique ids, 1.10 once and it is the 2018 entry", () => {
    const p = paletteFor("d");
    expect(p[0].symbols).toHaveLength(73);
    expect(p[0].symbols.every((s) => s.kind === "D")).toBe(true);
    const knolls = p[0].symbols.filter((s) => s.id === "1.10");
    expect(knolls).toHaveLength(1);
    expect(knolls[0].standard).toContain("2018");
  });
  it("E = 外形 kind E (11) + 第二特征 kind D (73)", () => {
    const p = paletteFor("e");
    expect(p.map((g) => g.symbols.length)).toEqual([11, 73]);
    expect(p[0].symbols.every((s) => s.kind === "E")).toBe(true);
    expect(p[1].symbols.every((s) => s.kind === "D")).toBe(true);
  });
  it("G = 72 kind-G tiles", () => {
    const p = paletteFor("g");
    expect(p[0].symbols).toHaveLength(72);
    expect(p[0].symbols.every((s) => s.kind === "G")).toBe(true);
  });
  it("H = exactly 12.1-12.4; no palette offers kind @ or A", () => {
    const p = paletteFor("h");
    expect(p[0].symbols.map((s) => s.id)).toEqual(["12.1", "12.2", "12.3", "12.4"]);
    const all = (["c", "d", "e", "g", "h"] as const).flatMap((col) => paletteFor(col).flatMap((g) => g.symbols));
    expect(all.every((s) => s.kind !== "@" && s.kind !== "A")).toBe(true);
  });
});

describe("write-back twins (vocabLabelForSymbol)", () => {
  it("resolves twins and non-twins as specified", () => {
    expect(vocabLabelForSymbol("d", "2.4")).toBe("巨石"); // first twin wins (also 石块）
    expect(vocabLabelForSymbol("d", "1.10")).toBe("土丘");
    expect(vocabLabelForSymbol("d", "2.10")).toBeUndefined(); // proof symbol: no twin
    expect(vocabLabelForSymbol("c", "0.5")).toBe("中");
    expect(vocabLabelForSymbol("e", "8.2")).toBe("浅");
    expect(vocabLabelForSymbol("e", "2.4")).toBe("巨石"); // D twin counts for E
    expect(vocabLabelForSymbol("g", "11.7")).toBe("弯处");
    expect(vocabLabelForSymbol("h", "12.2")).toBe("饮水站");
  });
});

describe("regression: untouched sample resolves exactly like Phase E", () => {
  it("every cell of every sample control matches the vocab-only path", () => {
    for (const c of SAMPLE_MAP.controls) {
      for (const col of ["c", "d", "e", "f", "g", "h"] as const) {
        expect(cellSymbolId(c, col)).toBe(iofIdFor(col, c[col]));
        expect(cellTextValue(c, col)).toBe(c[col]);
      }
    }
  });
});

describe("precedence: explicit symbol id wins", () => {
  it("d_sym=2.10 beats vocab 巨石->2.4; text stays truthful", () => {
    const symWins: Control = { ...by33, d_sym: "2.10" };
    expect(cellSymbolId(symWins, "d")).toBe("2.10");
    expect(cellTextValue(symWins, "d")).toBe("巨石");
  });
  it("sym-only data renders the symbol and its Chinese name", () => {
    const symOnly: Control = { ...by34, d: "", d_sym: "2.10" };
    expect(cellSymbolId(symOnly, "d")).toBe("2.10");
    expect(cellTextValue(symOnly, "d")).toBe("壕沟");
  });
  it("a stale explicit id falls back to the vocab mapping", () => {
    const stale: Control = { ...by33, d_sym: "9.99" };
    expect(cellSymbolId(stale, "d")).toBe("2.4");
  });
});

function rowSegment(html: string, rowTestId: string): string {
  const start = html.indexOf(`data-testid="${rowTestId}"`);
  expect(start).toBeGreaterThanOrEqual(0);
  const rest = html.slice(start);
  const next = rest.indexOf('data-testid="desc-row-', 10);
  return next === -1 ? rest : rest.slice(0, next);
}

describe("real components render the precedence", () => {
  it("DescriptionSheet pictorial: rows 33/34 D show 2.10, row 31 unchanged", () => {
    setDescMode("pictorial");
    const html = renderToStaticMarkup(
      <DescriptionSheet name={SAMPLE_MAP.name} scale={SAMPLE_MAP.scale} controls={controls} />,
    );
    const row3 = rowSegment(html, "desc-row-3");
    expect(row3).toContain('data-testid="iof-symbol-2.10"');
    expect(row3).not.toContain('data-testid="iof-symbol-2.4"');
    expect(rowSegment(html, "desc-row-4")).toContain('data-testid="iof-symbol-2.10"');
    expect(rowSegment(html, "desc-row-1")).toContain('data-testid="iof-symbol-1.10"');
  });
  it("DescriptionSheet text: row 33 keeps 巨石， row 34 shows 壕沟", () => {
    setDescMode("text");
    const html = renderToStaticMarkup(
      <DescriptionSheet name={SAMPLE_MAP.name} scale={SAMPLE_MAP.scale} controls={controls} />,
    );
    expect(rowSegment(html, "desc-row-3")).toContain("巨石");
    expect(rowSegment(html, "desc-row-4")).toContain("壕沟");
    setDescMode("pictorial");
  });
  it("DescSymbolField trigger shows the picked symbol + name", () => {
    const picked: Control = { ...by34, d: "壕沟", d_sym: "2.10" };
    const html = renderToStaticMarkup(
      <DescSymbolField label="D 特征物" col="d" control={picked} onChange={() => {}} testId="control-desc-d" />,
    );
    expect(html).toContain('data-testid="iof-symbol-2.10"');
    expect(html).toContain("壕沟");
  });
});

// ---- standalone visual renders (mirror layout, REAL resolution helpers) -----
const COLS = ["c", "d", "e", "f", "g", "h"] as const;
const colW = [64, 64, 104, 104, 104, 104, 104, 104];
const colX = [0];
colW.forEach((w) => colX.push(colX[colX.length - 1] + w));
const W = colX[8];
const seq = courseSequence(controls);
const nums = controlNumbers(controls);
const length = courseLengthMeters(controls, SAMPLE_MAP.scale);
const finish = seq.find((c) => c.kind === "finish");
const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
const finishLeg =
  finish && lastBeforeFinish
    ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), SAMPLE_MAP.scale)
    : null;

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
function symGroup(id: string, cx: number, cy: number, targetH: number): string {
  const sym = getIofSymbol(id);
  if (!sym) return "";
  const s = targetH / sym.box.height;
  const paths = symbolPaths(sym)
    .map((p) =>
      p.fill
        ? `<path d="${p.d}" fill="#111"/>`
        : `<path d="${p.d}" fill="none" stroke="#111" stroke-width="${p.width}" stroke-linecap="${p.cap ?? "round"}" stroke-linejoin="${p.join ?? "round"}"/>`,
    )
    .join("");
  return `<g transform="translate(${cx} ${cy}) scale(${s})">${paths}</g>`;
}
const textEl = (x: number, y: number, str: string, size = 22, anchor = "middle", fill = "#111", weight = 400) =>
  `<text x="${x}" y="${y}" font-family="sans-serif" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" dominant-baseline="central" fill="${fill}">${esc(str)}</text>`;
const rectEl = (x: number, y: number, w: number, h: number, fill = "white") =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" stroke="#0f172a" stroke-width="2"/>`;

function renderTable(mode: "pictorial" | "text", caption: string): { svg: string; height: number } {
  const parts: string[] = [];
  let y = 0;
  const rowTitle = 46, rowHead = 42, rowBody = 104, rowFinish = 58;
  parts.push(rectEl(0, y, W, rowTitle));
  parts.push(textEl(W / 2, y + rowTitle / 2, caption, 20, "middle", "#111", 700));
  y += rowTitle;
  parts.push(rectEl(0, y, colX[3], rowTitle), rectEl(colX[3], y, colX[6] - colX[3], rowTitle), rectEl(colX[6], y, W - colX[6], rowTitle));
  parts.push(textEl(colX[3] / 2, y + rowTitle / 2, "Course A", 20, "middle", "#111", 600));
  parts.push(textEl((colX[3] + colX[6]) / 2, y + rowTitle / 2, formatDistance(length), 20));
  parts.push(textEl((colX[6] + W) / 2, y + rowTitle / 2, `${seq.filter((c) => c.kind === "control").length} controls`, 18));
  y += rowTitle;
  for (let i = 0; i < 8; i++) parts.push(rectEl(colX[i], y, colW[i], rowHead, "#f1f5f9"));
  ["A", "B", "C", "D", "E", "F", "G", "H"].forEach((t, i) => parts.push(textEl(colX[i] + colW[i] / 2, y + rowHead / 2, t, 20, "middle", "#111", 600)));
  y += rowHead;
  for (const c of seq) {
    if (c.kind === "finish") continue;
    for (let i = 0; i < 8; i++) parts.push(rectEl(colX[i], y, colW[i], rowBody));
    const cy = y + rowBody / 2;
    if (c.kind === "start") {
      parts.push(mode === "pictorial" ? symGroup("start", colX[0] + colW[0] / 2, cy, 72) : textEl(colX[0] + colW[0] / 2, cy, "START", 20));
    } else {
      parts.push(textEl(colX[0] + colW[0] / 2, cy, String(nums[c.id]), 26, "middle", "#111", 700));
      parts.push(textEl(colX[1] + colW[1] / 2, cy, String(c.code ?? ""), 22));
      COLS.forEach((k, i) => {
        const cx = colX[i + 2] + colW[i + 2] / 2;
        if (mode === "text") {
          const t = cellTextValue(c, k);
          if (t) parts.push(textEl(cx, cy, t, 20));
          return;
        }
        const id = cellSymbolId(c, k);
        if (id) {
          parts.push(symGroup(id, cx, cy - 8, 68));
          parts.push(textEl(cx, y + rowBody - 13, id, 13, "middle", "#666"));
        } else {
          const t = cellTextValue(c, k);
          if (t) parts.push(textEl(cx, cy, t, 20));
        }
      });
    }
    y += rowBody;
  }
  if (finish) {
    parts.push(rectEl(0, y, W, rowFinish));
    if (mode === "pictorial") parts.push(symGroup("14.1", 190, y + rowFinish / 2, 34));
    parts.push(textEl(368, y + rowFinish / 2, `NAVIGATE TO FINISH ${finishLeg !== null ? Math.round(finishLeg) + " m" : ""}`, 20, "start", "#111", 500));
    y += rowFinish;
  }
  return { svg: parts.join("\n"), height: y };
}

it("writes the standalone proof SVGs", () => {
  const pic = renderTable("pictorial", "PICTORIAL - rows 3/4 D = 2.10 trench via d_sym");
  const txt = renderTable("text", "TEXT mode - same data (row 3 keeps vocab text, row 4 shows zh name)");
  const gap = 30;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${pic.height + gap + txt.height}" width="${W}" height="${pic.height + gap + txt.height}">\n` +
    `<g>${pic.svg}</g>\n<g transform="translate(0 ${pic.height + gap})">${txt.svg}</g>\n</svg>\n`;
  writeFileSync("/tmp/sample-desc-picker.svg", svg);
  expect(svg).toContain("2.10");

  const pal = paletteFor("d")[0].symbols;
  const cols = 8, tileW = 96, tileH = 92;
  const rows = Math.ceil(pal.length / cols);
  const pparts: string[] = [];
  pparts.push(`<rect x="0" y="0" width="${cols * tileW}" height="${rows * tileH + 44}" fill="white"/>`);
  pparts.push(textEl(cols * tileW / 2, 24, `Column D palette - ${pal.length} tiles (paletteFor)`, 20, "middle", "#111", 700));
  pal.forEach((entry, i) => {
    const tx = (i % cols) * tileW, ty = 44 + Math.floor(i / cols) * tileH;
    pparts.push(`<rect x="${tx + 2}" y="${ty + 2}" width="${tileW - 4}" height="${tileH - 4}" fill="${entry.id === "2.10" ? "#fce7f3" : "white"}" stroke="#cbd5e1" stroke-width="1"/>`);
    pparts.push(symGroup(entry.id, tx + tileW / 2, ty + 36, 44));
    pparts.push(textEl(tx + tileW / 2, ty + 66, entry.id, 13, "middle", "#334155", 600));
    pparts.push(textEl(tx + tileW / 2, ty + 82, entry.name_zh_cn, 12, "middle", "#64748b"));
  });
  writeFileSync(
    "/tmp/palette-d.svg",
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${cols * tileW} ${rows * tileH + 44}" width="${cols * tileW}" height="${rows * tileH + 44}">\n${pparts.join("\n")}\n</svg>\n`,
  );
});
