// Visual proof for the pictorial description table (gap #8).
// Renders the SAMPLE course's description table to a standalone SVG using
// the app's real data + mapping + geometry code (iof-symbols, iofVocab,
// iofGeometry, sample, course), then prints mapping coverage and asserts
// the expected symbols land in the expected cells.
//
// Run:  node scripts/prove-desc-table.mts [out.svg]
// Then: cairosvg out.svg -o out.png   (or any SVG rasteriser)

import { writeFileSync } from "node:fs";
import { IOF_SYMBOLS, type IofSymbolEntry } from "../src/lib/iof-symbols.ts";
import { symbolPaths } from "../src/lib/iofGeometry.ts";
import { VOCAB_IOF } from "../src/lib/iofVocab.ts";
import { DESC_C, DESC_D, DESC_E, DESC_G, DESC_H } from "../src/lib/symbols.ts";
import { SAMPLE_MAP } from "../src/lib/sample.ts";
import { courseSequence, controlNumbers, courseLengthMeters, formatDistance, unitsToMeters } from "../src/lib/course.ts";

// Same standard preference as iofDesc.getIofSymbol: 2018 > unversioned > any.
const groups = new Map<string, IofSymbolEntry[]>();
for (const s of IOF_SYMBOLS) {
  const g = groups.get(s.id);
  if (g) g.push(s);
  else groups.set(s.id, [s]);
}
const BY_ID = new Map<string, IofSymbolEntry>();
for (const [id, g] of groups) {
  BY_ID.set(id, g.find((e) => e.standard?.includes("2018")) ?? g.find((e) => e.standard == null) ?? g[0]);
}
const getSym = (id: string) => BY_ID.get(id);
const iofIdFor = (col: string, label?: string) =>
  label && col !== "f" ? VOCAB_IOF[col as keyof typeof VOCAB_IOF]?.[label] : undefined;

// ---- coverage report -------------------------------------------------------
let failures = 0;
const check = (ok: boolean, msg: string) => {
  console.log(`${ok ? "  ok " : "FAIL "} ${msg}`);
  if (!ok) failures++;
};
console.log("== mapping coverage (vocab option -> IOF pictorial symbol) ==");
const VOCABS = { c: DESC_C, d: DESC_D, e: DESC_E, g: DESC_G, h: DESC_H } as const;
for (const col of ["c", "d", "e", "g", "h"] as const) {
  const labels = VOCABS[col];
  const mapped = labels.filter((l) => VOCAB_IOF[col][l]);
  const fallback = labels.filter((l) => !VOCAB_IOF[col][l]);
  console.log(`  ${col.toUpperCase()}  ${mapped.length}/${labels.length} mapped` + (fallback.length ? `; text fallback: ${fallback.join(", ")}` : ""));
  for (const l of mapped) check(!!getSym(VOCAB_IOF[col][l]), `${col}:${l} -> ${VOCAB_IOF[col][l]} resolves to a symbol`);
}

// ---- render the sample table ----------------------------------------------
const COLS = ["c", "d", "e", "f", "g", "h"] as const;
const colW = [64, 64, 104, 104, 104, 104, 104, 104];
const colX = [0];
colW.forEach((w) => colX.push(colX[colX.length - 1] + w));
const W = colX[8];
const seq = courseSequence(SAMPLE_MAP.controls);
const nums = controlNumbers(SAMPLE_MAP.controls);
const length = courseLengthMeters(SAMPLE_MAP.controls, SAMPLE_MAP.scale);
const finish = seq.find((c) => c.kind === "finish");
const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
const finishLeg = finish && lastBeforeFinish ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), SAMPLE_MAP.scale) : null;

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
function symGroup(id: string, cx: number, cy: number, targetH: number): string {
  const sym = getSym(id);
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
const text = (x: number, y: number, str: string, size = 22, anchor = "middle", fill = "#111", weight = 400) =>
  `<text x="${x}" y="${y}" font-family="sans-serif" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" dominant-baseline="central" fill="${fill}">${esc(str)}</text>`;
const rect = (x: number, y: number, w: number, h: number, fill = "white") =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" stroke="#0f172a" stroke-width="2"/>`;

const parts: string[] = [];
let y = 0;
const rowTitle = 46, rowHead = 42, rowBody = 104, rowFinish = 58;
parts.push(rect(0, y, W, rowTitle));
parts.push(text(W / 2, y + rowTitle / 2, "SAMPLE pictorial description table - proof render", 20, "middle", "#111", 700));
y += rowTitle;
parts.push(rect(0, y, colX[3], rowTitle), rect(colX[3], y, colX[6] - colX[3], rowTitle), rect(colX[6], y, W - colX[6], rowTitle));
parts.push(text(colX[3] / 2, y + rowTitle / 2, "Course A", 20, "middle", "#111", 600));
parts.push(text((colX[3] + colX[6]) / 2, y + rowTitle / 2, formatDistance(length), 20));
parts.push(text((colX[6] + W) / 2, y + rowTitle / 2, `${seq.filter((c) => c.kind === "control").length} controls`, 18));
y += rowTitle;
for (let i = 0; i < 8; i++) parts.push(rect(colX[i], y, colW[i], rowHead, "#f1f5f9"));
["A", "B", "C", "D", "E", "F", "G", "H"].forEach((t, i) => parts.push(text(colX[i] + colW[i] / 2, y + rowHead / 2, t, 20, "middle", "#111", 600)));
y += rowHead;

const rendered: Record<string, Record<string, string>> = {};
for (const c of seq) {
  if (c.kind === "finish") continue;
  for (let i = 0; i < 8; i++) parts.push(rect(colX[i], y, colW[i], rowBody));
  const cy = y + rowBody / 2;
  if (c.kind === "start") {
    parts.push(symGroup("start", colX[0] + colW[0] / 2, cy, 72));
    parts.push(text(colX[1] + 8, cy, "START", 22, "start", "#111", 600));
  } else {
    const n = String(nums[c.id]);
    rendered[n] = {};
    parts.push(text(colX[0] + colW[0] / 2, cy, n, 26, "middle", "#111", 700));
    parts.push(text(colX[1] + colW[1] / 2, cy, String(c.code ?? ""), 22));
    COLS.forEach((k, i) => {
      const value = c[k];
      const cx = colX[i + 2] + colW[i + 2] / 2;
      if (!value) return;
      if (k === "f") {
        rendered[n][k] = `text:${value}`;
        parts.push(text(cx, cy, value, 22));
        return;
      }
      const id = iofIdFor(k, value);
      if (id) {
        rendered[n][k] = id;
        parts.push(symGroup(id, cx, cy - 8, 68));
        parts.push(text(cx, y + rowBody - 13, id, 13, "middle", "#666"));
      } else {
        rendered[n][k] = `text:${value}`;
        parts.push(text(cx, cy, value, 20));
      }
    });
  }
  y += rowBody;
}
if (finish) {
  parts.push(rect(0, y, W, rowFinish));
  parts.push(symGroup("14.1", 190, y + rowFinish / 2, 34));
  parts.push(text(368, y + rowFinish / 2, `NAVIGATE TO FINISH ${finishLeg !== null ? Math.round(finishLeg) + " m" : ""}`, 20, "start", "#111", 500));
  y += rowFinish;
}

const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${y}" width="${W}" height="${y}">\n${parts.join("\n")}\n</svg>\n`;
const out = process.argv[2] ?? "/tmp/sample-desc-pictorial.svg";
writeFileSync(out, svg);
console.log(`\nwrote ${out} (${W}x${y})`);

// ---- assertions on the sample rows -----------------------------------------
console.log("\n== sample row expectations ==");
check(rendered["1"]?.d === "1.10", `row 1 D 土丘 -> 1.10 (got ${rendered["1"]?.d})`);
check(getSym(rendered["1"]?.d ?? "")?.standard?.includes("2018") ?? false, "row 1 D uses the 2018 knoll entry");
check(rendered["1"]?.g === "11.1N", `row 1 G 北侧 -> 11.1N (got ${rendered["1"]?.g})`);
check(rendered["2"]?.d === "1.10" && rendered["2"]?.g === "11.11", `row 2 D/G -> 1.10 / 11.11 顶部 (got ${rendered["2"]?.d} / ${rendered["2"]?.g})`);
check(rendered["3"]?.d === "2.4", `row 3 D 巨石 -> 2.4 boulder (got ${rendered["3"]?.d})`);
check(rendered["3"]?.f === "text:1.5m", `row 3 F stays text "1.5m" (got ${rendered["3"]?.f})`);
check(rendered["3"]?.g === "11.1E", `row 3 G 东侧 -> 11.1E (got ${rendered["3"]?.g})`);
check(rendered["4"]?.d === "2.4" && rendered["4"]?.g === "11.1W", `row 4 D/G -> 2.4 / 11.1W 西侧 (got ${rendered["4"]?.d} / ${rendered["4"]?.g})`);
check(rendered["5"]?.d === "3.3" && !rendered["5"]?.g, `row 5 D 水坑 -> 3.3, G empty (got ${rendered["5"]?.d} / ${rendered["5"]?.g})`);
check(!!getSym("start") && !!getSym("14.1"), "start triangle + 14.1 finish-line symbols exist");
console.log(failures === 0 ? "\nALL CHECKS PASSED" : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
