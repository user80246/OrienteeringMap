// Pictorial IOF control descriptions (audit gap #8): symbol lookup plus the
// mapping from this editor's Chinese vocab options (symbols.ts, columns
// C-H) to IOF pictorial symbol ids in iof-symbols.ts.
//
// Symbol data derived from Purple Pen by Peter Golde
// <https://github.com/petergolde/PurplePen>, Copyright (c) 2006-2008,
// BSD 3-Clause-style terms - see the attribution header in iof-symbols.ts.

import { getLang, tNow } from "@/lib/i18n";
import { IOF_SYMBOLS, type IofSymbolEntry } from "./iof-symbols";
import { DESC_C, DESC_D, DESC_E, DESC_G, DESC_H } from "./symbols";
import type { Control } from "./types";

// Index by IOF id. Two ids exist in two standard versions (1.10 knoll and
// 11.7 bend: 2004 + 2018); prefer the current (2018) entry, then an
// unversioned one, then any. Ids that exist only in 2004 (e.g. 12.3) still
// resolve - they are the only version there is.
function pickEntry(entries: IofSymbolEntry[]): IofSymbolEntry {
  return (
    entries.find((e) => e.standard?.includes("2018")) ??
    entries.find((e) => e.standard == null) ??
    entries[0]
  );
}

const BY_ID = new Map<string, IofSymbolEntry>();
{
  const groups = new Map<string, IofSymbolEntry[]>();
  for (const s of IOF_SYMBOLS) {
    const g = groups.get(s.id);
    if (g) g.push(s);
    else groups.set(s.id, [s]);
  }
  for (const [id, g] of groups) BY_ID.set(id, pickEntry(g));
}

export function getIofSymbol(id: string): IofSymbolEntry | undefined {
  return BY_ID.get(id);
}

/**
 * Localised display name for an IOF description symbol (v1.18): the
 * English name in en mode, the Chinese name otherwise; an unknown id
 * falls back to the id itself. (Defined here, beside the canonical
 * BY_ID lookup, rather than in the generated iof-symbols.ts.)
 */
export function iofSymbolName(id: string | undefined): string {
  if (!id) return "";
  const entry = getIofSymbol(id);
  if (!entry) return id;
  return getLang() === "en" ? entry.name_en : entry.name_zh_cn;
}

export type DescColumn = "c" | "d" | "e" | "f" | "g" | "h";

// The mapping itself lives in iofVocab.ts (pure data); re-exported here so
// callers have one import site. Column F is the free-text dimension and
// never maps.
export { VOCAB_IOF } from "./iofVocab";
import { VOCAB_IOF } from "./iofVocab";

const VOCAB_BY_COL: Record<"c" | "d" | "e" | "g" | "h", string[]> = {
  c: DESC_C, d: DESC_D, e: DESC_E, g: DESC_G, h: DESC_H,
};

/** Vocab options per column that render as text in pictorial mode. */
export const DESC_TEXT_FALLBACK: Record<"c" | "d" | "e" | "g" | "h", string[]> =
  Object.fromEntries(
    (Object.keys(VOCAB_BY_COL) as ("c" | "d" | "e" | "g" | "h")[]).map((col) => [
      col,
      VOCAB_BY_COL[col].filter((label) => !(label in VOCAB_IOF[col])),
    ]),
  ) as Record<"c" | "d" | "e" | "g" | "h", string[]>;

/** IOF symbol id for a vocab value in a column, or undefined (text fallback). */
export function iofIdFor(col: DescColumn, label: string | undefined): string | undefined {
  if (!label || col === "f") return undefined;
  return VOCAB_IOF[col][label];
}

// ---- Phase G: explicit symbol ids (picker) + cell resolution --------------
// Controls may carry an explicit palette-picked symbol id per pictorial
// column (c_sym..h_sym on the Control type). Precedence everywhere the
// table renders: explicit id > vocab mapping > text.

export type PictorialColumn = "c" | "d" | "e" | "g" | "h";

/** Control field holding the explicit symbol id for a column. */
export const SYM_FIELD = {
  c: "c_sym",
  d: "d_sym",
  e: "e_sym",
  g: "g_sym",
  h: "h_sym",
} as const satisfies Record<PictorialColumn, keyof Control>;

/**
 * Pictorial symbol id a cell renders. An explicit id that no longer
 * resolves (stale data) falls through to the vocab mapping instead of
 * blanking the cell.
 */
export function cellSymbolId(control: Control, col: DescColumn): string | undefined {
  if (col === "f") return undefined;
  const explicit = control[SYM_FIELD[col]];
  if (explicit && getIofSymbol(explicit)) return explicit;
  return iofIdFor(col, control[col]);
}

/**
 * Text a cell shows in text mode (and as the pictorial cell's tooltip):
 * the vocab text; when only a symbol id is stored, the symbol's Chinese
 * name; else "".
 */
export function cellTextValue(control: Control, col: DescColumn): string {
  const v = control[col];
  if (v) return v;
  const id = cellSymbolId(control, col);
  return id ? iofSymbolName(id) : "";
}

/**
 * Vocab label whose mapped symbol is `id` in this column (first match
 * in VOCAB_IOF order — D's 2.4 is shared by 巨石/石块 and resolves to
 * 巨石）. Column E may also hold a second feature, so D twins count too.
 */
export function vocabLabelForSymbol(col: PictorialColumn, id: string): string | undefined {
  for (const [label, sym] of Object.entries(VOCAB_IOF[col])) if (sym === id) return label;
  if (col === "e") {
    for (const [label, sym] of Object.entries(VOCAB_IOF.d)) if (sym === id) return label;
  }
  return undefined;
}

// Natural id ordering: numeric segments compare numerically (1.9 <
// 1.10), direction suffixes alphabetically (0.1E < 0.1N).
function compareIds(a: string, b: string): number {
  const pa = a.split(".");
  const pb = b.split(".");
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const sa = pa[i] ?? "";
    const sb = pb[i] ?? "";
    const na = parseInt(sa, 10);
    const nb = parseInt(sb, 10);
    if (!Number.isNaN(na) && !Number.isNaN(nb) && na !== nb) return na - nb;
    if (sa !== sb) return sa < sb ? -1 : 1;
  }
  return 0;
}

/** One entry per id for a symbol kind, 2018-preferred (same rule as
 *  getIofSymbol), in IOF id order — a palette's tile list. */
export function uniqueSymbolsByKind(kind: string): IofSymbolEntry[] {
  const groups = new Map<string, IofSymbolEntry[]>();
  for (const s of IOF_SYMBOLS) {
    if (s.kind !== kind) continue;
    const g = groups.get(s.id);
    if (g) g.push(s);
    else groups.set(s.id, [s]);
  }
  return [...groups.values()].map(pickEntry).sort((x, y) => compareIds(x.id, y.id));
}

export interface PaletteGroup {
  title?: string;
  symbols: IofSymbolEntry[];
}

/**
 * Picker palette per column, built from the symbol data itself (not
 * the vocab lists):
 * - C: kind C （方位， 11 tiles).
 * - D: kind D features, one tile per id, 2018 version winning (1.10).
 * - E: kind E (8.x appearance qualifiers) PLUS the full D set — column
 *   E may carry a second feature, as in Purple Pen.
 * - G: kind G positions (72 tiles).
 * - H: kind H only (12.1–12.4). The kind "@" glyphs (all_controls,
 *   course_length, basic_combo…) are table header/combination
 *   furniture, not "other features", so they are not offered here;
 *   neither are kind A / 14.x start & navigation specials.
 */
export function paletteFor(col: PictorialColumn): PaletteGroup[] {
  switch (col) {
    case "c":
      return [{ symbols: uniqueSymbolsByKind("C") }];
    case "d":
      return [{ symbols: uniqueSymbolsByKind("D") }];
    case "e":
      return [
        { title: tNow("外形"), symbols: uniqueSymbolsByKind("E") },
        { title: tNow("第二特征"), symbols: uniqueSymbolsByKind("D") },
      ];
    case "g":
      return [{ symbols: uniqueSymbolsByKind("G") }];
    case "h":
      return [{ symbols: uniqueSymbolsByKind("H") }];
  }
}
