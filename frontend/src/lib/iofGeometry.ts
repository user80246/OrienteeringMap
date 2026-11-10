// Pure geometry conversion for IOF description symbols: Purple Pen stroke
// data (see iof-symbols.ts) -> SVG path data. No imports, no DOM - safe to
// use from React components and from plain node scripts alike.
//
// Source coordinates are y-UP (box centred on 0,0); SVG is y-DOWN, so every
// y is negated here. Stroke widths stay in data units - callers scale via
// the <svg> viewBox, which keeps print output crisp at any size.

import type { IofStroke, IofSymbolEntry } from "./iof-symbols";

export interface SvgPathSpec {
  d: string;
  fill: boolean;
  /** stroke width in data units; 0 for filled shapes */
  width: number;
  cap?: "round" | "butt";
  join?: "round" | "miter";
}

const pt = (p: [number, number]): string => `${round(p[0])} ${round(-p[1])}`;
const round = (n: number): number => Math.round(n * 100) / 100;

function circlePath(cx: number, cy: number, r: number): string {
  // Full circle as two semicircle arcs with ABSOLUTE endpoints, in y-down
  // space (cy already negated by caller). Both arcs sweep=1 (clockwise on
  // screen), so the traversal is consistent and filled discs fill solid.
  return `M ${round(cx - r)} ${round(cy)} A ${r} ${r} 0 0 1 ${round(cx + r)} ${round(cy)} A ${r} ${r} 0 0 1 ${round(cx - r)} ${round(cy)} Z`;
}

const capOf = (ends?: string): "round" | "butt" => (ends === "flat" ? "butt" : "round");
const joinOf = (corners?: string): "round" | "miter" => (corners === "sharp" ? "miter" : "round");

export function strokeToPath(stroke: IofStroke): SvgPathSpec {
  const pts = stroke.points;
  switch (stroke.type) {
    case "disc": {
      const [x, y] = pts[0];
      return { d: circlePath(x, -y, stroke.radius ?? 0), fill: true, width: 0 };
    }
    case "circle": {
      const [x, y] = pts[0];
      return { d: circlePath(x, -y, stroke.radius ?? 0), fill: false, width: stroke.thickness ?? 10 };
    }
    case "polyline":
      return {
        d: `M ${pts.map(pt).join(" L ")}`,
        fill: false,
        width: stroke.thickness ?? 10,
        cap: capOf(stroke.ends),
        join: joinOf(stroke.corners),
      };
    case "polygon":
      return {
        d: `M ${pts.map(pt).join(" L ")} Z`,
        fill: false,
        width: stroke.thickness ?? 10,
        join: joinOf(stroke.corners),
      };
    case "filled-polygon":
      return { d: `M ${pts.map(pt).join(" L ")} Z`, fill: true, width: 0 };
    case "polybezier":
    case "filled-polybezier": {
      // GDI+ DrawBeziers layout: start point, then groups of
      // (control, control, end) - the census confirmed (n-1) % 3 == 0.
      let d = `M ${pt(pts[0])}`;
      for (let i = 1; i + 2 <= pts.length - 1; i += 3) {
        d += ` C ${pt(pts[i])} ${pt(pts[i + 1])} ${pt(pts[i + 2])}`;
      }
      const filled = stroke.type === "filled-polybezier";
      return {
        d: filled ? `${d} Z` : d,
        fill: filled,
        width: filled ? 0 : (stroke.thickness ?? 10),
        cap: capOf(stroke.ends),
      };
    }
  }
}

export function symbolPaths(sym: IofSymbolEntry): SvgPathSpec[] {
  return sym.strokes.map(strokeToPath);
}

/** viewBox string for a symbol: centred on (0,0), y-down after conversion. */
export function symbolViewBox(sym: IofSymbolEntry): string {
  const w = sym.box.width;
  const h = sym.box.height;
  return `${-w / 2} ${-h / 2} ${w} ${h}`;
}
