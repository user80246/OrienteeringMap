import { useId, type Ref } from "react";
import { placementQuad, rotationOf } from "@/lib/basePlacement";
import { baseNaturalOf, baseStandardOf, IDENTITY_BASE_TRANSFORM, layoutOf, whiteoutStrokesOf, type BaseTransform, type Control, type Feature, type Pt, type SheetData } from "@/lib/types";
import { ISOM, SYMBOL_BY_CODE } from "@/lib/symbols";
import { controlNumbers, COURSE_RADIUS, courseLegs, courseLengthMeters, courseSequence, formatDistance, unitsToMeters } from "@/lib/course";
import { cellSymbolId, cellTextValue, getIofSymbol } from "@/lib/iofDesc";
import IofSymbol from "@/components/IofSymbol";
import { tNow, useLang } from "@/lib/i18n";

const SMOOTH = new Set([
  "contour", "index_contour", "form_line", "stream", "track", "footpath", "road", "lake", "marsh",
  "open_land", "rough_open", "forest_runnable", "forest_slow", "undergrowth_slow", "forest_difficult",
  "undergrowth_difficult", "vegetation_impassable", "stony_ground",
]);

export function pathD(pts: Pt[], closed: boolean, smooth: boolean): string {
  if (pts.length === 0) return "";
  if (!smooth || pts.length < 3) {
    return `M${pts.map((p) => `${p[0]} ${p[1]}`).join(" L")}${closed ? " Z" : ""}`;
  }
  const n = pts.length;
  const p = closed ? [pts[n - 1], ...pts, pts[0], pts[1]] : [pts[0], ...pts, pts[n - 1]];
  let d = `M${pts[0][0]} ${pts[0][1]}`;
  const segs = closed ? n : n - 1;
  for (let i = 0; i < segs; i++) {
    const [p0, p1, p2, p3] = [p[i], p[i + 1], p[i + 2], p[i + 3]];
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C${c1x} ${c1y} ${c2x} ${c2y} ${p2[0]} ${p2[1]}`;
  }
  return closed ? `${d} Z` : d;
}

/**
 * Ticks along a polyline (cliff teeth, fence barbs): one tick every
 * `spacing` units of arc length, the first at spacing/2, each tick starting
 * on the line and extending `len` units to the RIGHT of the direction of
 * travel (screen coords, y down) — the mapper draws the line so the ticks
 * fall on the downhill / inside side, per ISOM convention. `nextAt` only
 * ever increases, so ticks can never spray backwards along the line.
 * Returns one path `d` string with all ticks as subpaths.
 */
export function ticksPathD(pts: Pt[], spacing: number, len: number): string {
  if (pts.length < 2 || spacing <= 0 || len <= 0) return "";
  let d = "";
  let nextAt = spacing / 2;
  let acc = 0;
  for (let i = 0; i < pts.length - 1; i++) {
    const [ax, ay] = pts[i];
    const [bx, by] = pts[i + 1];
    const dx = bx - ax;
    const dy = by - ay;
    const seg = Math.hypot(dx, dy);
    if (seg === 0) continue;
    while (acc + seg >= nextAt) {
      const t = (nextAt - acc) / seg;
      const x = ax + dx * t;
      const y = ay + dy * t;
      const ux = dx / seg;
      const uy = dy / seg;
      // right-hand normal in y-down screen coords: (-uy, ux)
      d += ` M${x.toFixed(2)} ${y.toFixed(2)} L${(x - uy * len).toFixed(2)} ${(y + ux * len).toFixed(2)}`;
      nextAt += spacing;
    }
    acc += seg;
  }
  return d;
}

export function MapDefs({ uid }: { uid: string }) {
  return (
    <defs>
      <pattern id={`${uid}-marsh`} width="12" height="3.5" patternUnits="userSpaceOnUse">
        <line x1="0" y1="1.75" x2="12" y2="1.75" stroke={ISOM.blue} strokeWidth="0.7" />
      </pattern>
      <pattern id={`${uid}-stony`} width="6.5" height="6.5" patternUnits="userSpaceOnUse">
        <circle cx="1.6" cy="1.6" r="0.75" fill={ISOM.black} />
        <circle cx="4.9" cy="4.9" r="0.75" fill={ISOM.black} />
      </pattern>
      {/* Undergrowth screens (ISOM 407/409, local v1.7): green
          vertical stripes over white — 407 sparse, 409 denser. The
          white tile shows through between stripes, exactly like the
          printed screen over runnable ground. */}
      <pattern id={`${uid}-ug1`} width="3.5" height="4" patternUnits="userSpaceOnUse">
        <rect width="3.5" height="4" fill="#fff" />
        <line x1="0.6" y1="0" x2="0.6" y2="4" stroke={ISOM.green2} strokeWidth="1.1" />
      </pattern>
      <pattern id={`${uid}-ug2`} width="2.2" height="4" patternUnits="userSpaceOnUse">
        <rect width="2.2" height="4" fill="#fff" />
        <line x1="0.55" y1="0" x2="0.55" y2="4" stroke={ISOM.green3} strokeWidth="1.1" />
      </pattern>
    </defs>
  );
}

// Line widths in sheet units (5 units = 1 mm), per ISOM 2017-2 magnitudes:
// contours 0.14 / index 0.25, cliff carrier 0.30, stream 0.18, track 0.32,
// footpath 0.25, power line & fence 0.14.
const LINE_STYLE: Record<string, { stroke: string; w: number; dash?: string }> = {
  contour: { stroke: ISOM.brown, w: 0.7 },
  index_contour: { stroke: ISOM.brown, w: 1.25 },
  form_line: { stroke: ISOM.brown, w: 0.7, dash: "7.5 1.25" },
  cliff: { stroke: ISOM.black, w: 1.5 },
  stream: { stroke: ISOM.blue, w: 0.9 },
  track: { stroke: ISOM.black, w: 1.6, dash: "15 2" },
  footpath: { stroke: ISOM.black, w: 1.25, dash: "6 1.5" },
  powerline: { stroke: ISOM.black, w: 0.7 },
  fence: { stroke: ISOM.black, w: 0.7 },
  // Phase H survey additions: wall (513) is a plain 0.18 mm black line —
  // the fence's barbs are what tell the two apart. Vegetation boundary
  // (416) is a row of green dots: a zero-length dash with round caps
  // renders as dots of the line width (Ø 0.36 mm), spaced 1 mm.
  wall: { stroke: ISOM.black, w: 0.9 },
  vegetation_boundary: { stroke: ISOM.green3, w: 1.8, dash: "0.1 5" },
};

// Teeth/barbs for the two tagged line symbols (ISOM magnitudes, sheet units).
const CLIFF_TEETH = { spacing: 5, len: 3, w: 0.8 };
const FENCE_BARBS = { spacing: 7.5, len: 2.5, w: 0.7 };

/**
 * Fill rendering rule (local v1.26 — supersedes the v1.18 multiply
 * regime for AREA FILLS; Lijian 2026-11-17 17:42): an area fill is a
 * surface assertion — the colour drawn must BE the colour specified.
 * Under multiply, every non-black fill shifted on a coloured ground
 * (measured: paved #F2C9AA over 406 green → greenish-yellow, over
 * 408 → nearly pure green), and the white 405 fill was an identity
 * no-op (multiply by white changes nothing),
 * so a surveyed "runnable" correction could not be drawn at all.
 * Area fills therefore render OPAQUE, in true colour, on the screen
 * and in every export (all render this same SVG). The trade-off is
 * explicit: a user-drawn area covers the base linework inside it —
 * the same semantics as the two deliberate erasers (the white-out
 * brush and the 405 correction below); symbols that must survive are
 * re-drawn as objects at station 2. What remains of the v1.18
 * non-covering rule is its intent — user line/point symbols stay
 * visible — now carried by paint order instead of blending: user
 * areas paint above the base image, user lines/points above areas
 * (the z-order in symbols.ts), and course symbols keep their
 * standard purple overprint in CourseLayer (not an area fill).
 */

const AREA_STYLE: Record<string, { fill: string; stroke?: string; w?: number }> = {
  open_land: { fill: ISOM.yellow },
  rough_open: { fill: ISOM.yellowLight },
  // ISOM 405 (v1.7, rendering fixed v1.26): runnable forest is WHITE
  // on the sheet — an opaque white assertion that erases wrongly
  // drawn green beneath it (deliberate-eraser class, like the
  // white-out brush), with no boundary line, per ISOM. The editing
  // canvas adds a screen-only dashed edge so the area can be seen,
  // selected and reshaped (FeatureShape, editOverlay).
  forest_runnable: { fill: "#FFFFFF" },
  forest_slow: { fill: ISOM.green1 },
  forest_difficult: { fill: ISOM.green2 },
  vegetation_impassable: { fill: ISOM.green3 },
  lake: { fill: ISOM.blue, stroke: ISOM.black, w: 0.7 },
  paved_area: { fill: ISOM.paved, stroke: ISOM.black, w: 0.7 },
  building: { fill: ISOM.black },
};

interface ShapeProps {
  f: Feature;
  uid: string;
  hit?: number;
  /** Editing-canvas only (local v1.26): enables screen-only edit
   *  aids (the 405 dashed edge). Never set on print/export/preview
   *  renders, so the aids can never reach paper. */
  editOverlay?: boolean;
}

export function FeatureShape({ f, uid, hit, editOverlay }: ShapeProps) {
  const { t } = useLang();
  const def = SYMBOL_BY_CODE[f.symbol];
  if (!def || f.points.length === 0) return null;
  const [x, y] = f.points[0];
  const smooth = SMOOTH.has(f.symbol);

  if (def.kind === "text") {
    return (
      <text
        x={x}
        y={y}
        fontSize={16}
        fontWeight={600}
        fontStyle="italic"
        fill={ISOM.black}
        dominantBaseline="middle"
        fontFamily="'Plus Jakarta Sans Variable', 'PingFang SC', 'Microsoft YaHei', sans-serif"
      >
        {f.text || t("注记")}
      </text>
    );
  }

  if (def.kind === "point") {
    const hitEl = hit ? <circle cx={x} cy={y} r={Math.max(hit, 5)} fill="transparent" /> : null;
    let shape;
    switch (f.symbol) {
      case "knoll":
        // ISOM knoll: solid brown ellipse, ~0.95 x 0.8 mm.
        shape = <ellipse cx={x} cy={y} rx={2.4} ry={2} fill={ISOM.brown} />;
        break;
      case "depression":
        // ISOM small depression: open brown bowl arc, ~1.05 mm wide, 0.14 mm line.
        shape = (
          <path
            d={`M${x - 2.6} ${y - 1} A2.6 2.1 0 0 0 ${x + 2.6} ${y - 1}`}
            fill="none"
            stroke={ISOM.brown}
            strokeWidth={0.7}
            strokeLinecap="round"
          />
        );
        break;
      case "boulder":
        // ISOM boulder: solid black disc, Ø 0.8 mm.
        shape = <circle cx={x} cy={y} r={2} fill={ISOM.black} />;
        break;
      case "boulder_field": {
        // ISOM boulder field: cluster of small filled triangles (~0.65 mm),
        // pointing in varied directions, spanning ~1.8 mm.
        const tris: { dx: number; dy: number; rot: number }[] = [
          { dx: 0, dy: -2.7, rot: 15 },
          { dx: 3.3, dy: 0.9, rot: 135 },
          { dx: -3.3, dy: 1.1, rot: 255 },
          { dx: 1.1, dy: 3.6, rot: 300 },
          { dx: -1.5, dy: -0.4, rot: 70 },
        ];
        shape = (
          <g fill={ISOM.black}>
            {tris.map((t, i) => (
              <path
                key={i}
                d="M0 -1.9 L1.7 1.3 L-1.7 1.3 Z"
                transform={`translate(${x + t.dx} ${y + t.dy}) rotate(${t.rot})`}
              />
            ))}
          </g>
        );
        break;
      }
      case "water_hole":
        // ISOM waterhole: solid blue downward triangle, ~1.0 mm wide.
        shape = <path d={`M${x - 2.5} ${y - 1.8} L${x + 2.5} ${y - 1.8} L${x} ${y + 2.6} Z`} fill={ISOM.blue} />;
        break;
      case "spring":
        // ISOM spring (309): open blue ring with a short downward spout.
        // Doubles as the well glyph for survey purposes (approximation —
        // ISOM has no separate well point symbol in this set).
        shape = (
          <g fill="none" stroke={ISOM.blue} strokeWidth={0.8}>
            <circle cx={x} cy={y} r={2.3} fill="#fff" />
            <path d={`M${x} ${y + 2.3} L${x} ${y + 4.8}`} strokeLinecap="round" />
          </g>
        );
        break;
      case "cairn":
        // ISOM cairn (526), the surveyor's stone marker / memorial stone:
        // open triangle ≈1.2 mm wide with a centre dot (approximation in
        // the ISOM style — the standard glyph is a plain open triangle;
        // the dot keeps it distinct from the tower at small sizes).
        shape = (
          <g>
            <path d={`M${x} ${y - 3.4} L${x + 3} ${y + 2.8} L${x - 3} ${y + 2.8} Z`} fill="#fff" stroke={ISOM.black} strokeWidth={0.7} strokeLinejoin="round" />
            <circle cx={x} cy={y + 0.8} r={0.7} fill={ISOM.black} />
          </g>
        );
        break;
      case "tower":
        // ISOM high tower (535): taller open triangle with a crossbar —
        // reads as a pylon/tower silhouette at map scale (approximation).
        shape = (
          <g stroke={ISOM.black} strokeWidth={0.7}>
            <path d={`M${x} ${y - 4.4} L${x + 3.4} ${y + 3.6} L${x - 3.4} ${y + 3.6} Z`} fill="#fff" strokeLinejoin="round" />
            <path d={`M${x - 2.1} ${y + 1.4} L${x + 2.1} ${y + 1.4}`} fill="none" />
          </g>
        );
        break;
      case "monument":
        // ISOM prominent man-made feature (530): a plain × ≈1.6 mm.
        shape = (
          <path
            d={`M${x - 2.8} ${y - 2.8} L${x + 2.8} ${y + 2.8} M${x + 2.8} ${y - 2.8} L${x - 2.8} ${y + 2.8}`}
            stroke={ISOM.black}
            strokeWidth={0.9}
            strokeLinecap="round"
          />
        );
        break;
      default:
        shape = <circle cx={x} cy={y} r={2} fill={ISOM.black} />;
    }
    return (
      <>
        {shape}
        {hitEl}
      </>
    );
  }

  if (def.kind === "area") {
    const d = pathD(f.points, true, smooth);
    // Area fills render opaque, in true colour (local v1.26 — see
    // the fill rendering rule above). Pattern screens keep their own
    // tiles: ug1/ug2 are opaque white-based screens by design; the
    // marsh/stony screens are line/dot marks whose colour now stays
    // true over whatever surface lies beneath.
    if (f.symbol === "marsh" || f.symbol === "stony_ground") {
      return <path d={d} fill={`url(#${uid}-${f.symbol === "marsh" ? "marsh" : "stony"})`} />;
    }
    if (f.symbol === "undergrowth_slow" || f.symbol === "undergrowth_difficult") {
      return <path d={d} fill={`url(#${uid}-${f.symbol === "undergrowth_slow" ? "ug1" : "ug2"})`} />;
    }
    const s = AREA_STYLE[f.symbol] ?? { fill: "#ccc" };
    const fillPath = (
      <path d={d} fill={s.fill} stroke={s.stroke ?? "none"} strokeWidth={s.w ?? 0} strokeLinejoin="round" />
    );
    if (f.symbol === "forest_runnable" && editOverlay) {
      // 405 is invisible by design (opaque white, no boundary per
      // ISOM): on the editing canvas only, outline it with a dashed
      // grey edge so it can be seen / selected / reshaped. This path
      // exists solely under editOverlay, so print and the PNG/SVG/
      // PDF exports never carry it.
      return (
        <>
          {fillPath}
          <path
            d={d}
            fill="none"
            stroke="#666666"
            strokeWidth={0.9}
            strokeDasharray="4 2.5"
            strokeLinejoin="round"
            pointerEvents="none"
            data-testid="veg-405-edit-edge"
          />
        </>
      );
    }
    return fillPath;
  }

  // line
  const d = pathD(f.points, false, smooth);
  const hitEl = hit ? <path d={d} fill="none" stroke="transparent" strokeWidth={hit} pointerEvents="stroke" /> : null;
  if (f.symbol === "road") {
    return (
      <>
        <path d={d} fill="none" stroke={ISOM.black} strokeWidth={3.6} strokeLinecap="butt" strokeLinejoin="round" />
        <path d={d} fill="none" stroke={ISOM.paved} strokeWidth={2.2} strokeLinecap="butt" strokeLinejoin="round" />
        {hitEl}
      </>
    );
  }
  const s = LINE_STYLE[f.symbol] ?? { stroke: ISOM.black, w: 1 };
  // Tagged lines (cliff teeth / fence barbs) are computed from the same raw
  // points as the carrier path — neither symbol is smoothed, so ticks sit
  // exactly on the drawn line.
  const ticks =
    f.symbol === "cliff"
      ? ticksPathD(f.points, CLIFF_TEETH.spacing, CLIFF_TEETH.len)
      : f.symbol === "fence"
        ? ticksPathD(f.points, FENCE_BARBS.spacing, FENCE_BARBS.len)
        : "";
  const tickW = f.symbol === "cliff" ? CLIFF_TEETH.w : FENCE_BARBS.w;
  return (
    <>
      <path d={d} fill="none" stroke={s.stroke} strokeWidth={s.w} strokeDasharray={s.dash} strokeLinecap="round" strokeLinejoin="round" />
      {ticks && <path d={ticks} fill="none" stroke={ISOM.black} strokeWidth={tickW} strokeLinecap="round" />}
      {f.symbol === "powerline" &&
        f.points.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={1.8} fill={ISOM.black} />)}
      {hitEl}
    </>
  );
}

export function startTriangle(c: Control, next?: Control): string {
  const a = next ? Math.atan2(next.y - c.y, next.x - c.x) : -Math.PI / 2;
  const r = COURSE_RADIUS.start;
  const pts = [0, 1, 2].map((i) => {
    const t = a + (i * 2 * Math.PI) / 3;
    return `${c.x + r * Math.cos(t)} ${c.y + r * Math.sin(t)}`;
  });
  return `M${pts.join(" L")} Z`;
}

interface CourseProps {
  controls: Control[];
  interactive?: boolean;
}

export function CourseLayer({ controls, interactive }: CourseProps) {
  const seq = courseSequence(controls);
  const nums = controlNumbers(controls);
  const legs = courseLegs(controls);
  return (
    <g style={{ mixBlendMode: "multiply" }} data-testid="course-layer">
      {legs.map((l, i) =>
        l.visible ? (
          <line key={i} x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2} stroke={ISOM.course} strokeWidth={1.6} />
        ) : null,
      )}
      {seq.map((c, i) => (
        <g key={c.id} data-cid={interactive ? c.id : undefined} data-testid={`course-${c.kind}-${c.id}`}>
          {interactive && <circle cx={c.x} cy={c.y} r={COURSE_RADIUS[c.kind] + 6} fill="transparent" />}
          {c.kind === "start" && (
            <path d={startTriangle(c, seq[i + 1])} fill="none" stroke={ISOM.course} strokeWidth={1.75} strokeLinejoin="round" />
          )}
          {c.kind === "control" && (
            <>
              <circle cx={c.x} cy={c.y} r={COURSE_RADIUS.control} fill="none" stroke={ISOM.course} strokeWidth={1.75} />
              <circle cx={c.x} cy={c.y} r={0.9} fill={ISOM.course} />
              <text
                x={c.x + 19}
                y={c.y - 17}
                fontSize={22}
                fontWeight={700}
                fill={ISOM.course}
                fontFamily="'Space Grotesk Variable', sans-serif"
              >
                {nums[c.id]}
              </text>
            </>
          )}
          {c.kind === "finish" && (
            <>
              <circle cx={c.x} cy={c.y} r={12.5} fill="none" stroke={ISOM.course} strokeWidth={1.75} />
              <circle cx={c.x} cy={c.y} r={COURSE_RADIUS.finish} fill="none" stroke={ISOM.course} strokeWidth={1.75} />
            </>
          )}
        </g>
      ))}
    </g>
  );
}

/* ---- Finished-sheet layout (Phase H, station 4 版面设计) ------------------
   When a map's layout is configured (lib/types hasLayoutContent), the
   printed sheet is composed instead of the plain marginalia: event name
   across the top, the pictorial description table in a right-hand
   column, optional event-info block under it, scale bar bottom-left and
   the organizer / sponsor credit row along the bottom edge — the
   arrangement Lijian approved on the mockups （图四样张）. The table is
   drawn natively in SVG (not the HTML DescriptionSheet) so it lives
   inside the sheet for print/PNG/SVG/PDF alike, reusing the exact same
   cell resolution (Phase G precedence) as the screen table. */

const LAYOUT_MARGIN = 26;
const DESC_COL_W = [24, 30, 24, 30, 20, 30, 26, 20]; // A..H, sheet units
export const DESC_TABLE_W = DESC_COL_W.reduce((a, b) => a + b, 0); // 204
const DESC_ROW = { title: 32, info: 24, head: 20, body: 23, finish: 22 };
const SHEET_INK = "#0f172a";

/** Height of the on-sheet description table for a control set. */
export function descTableHeight(controls: Control[]): number {
  const seq = courseSequence(controls);
  const body = seq.filter((c) => c.kind !== "finish").length;
  const empty = seq.length === 0 ? 1 : 0;
  const fin = seq.some((c) => c.kind === "finish") ? 1 : 0;
  return DESC_ROW.title + DESC_ROW.info + DESC_ROW.head + (body + empty) * DESC_ROW.body + fin * DESC_ROW.finish;
}

/** Hard-wrap text to lines of at most `per` characters (CJK-safe: the
 *  sheet fonts render CJK at ~1 em per character, so character count is
 *  a fair width estimate for the info-block column). */
function wrapChars(text: string, per: number): string[] {
  const out: string[] = [];
  for (const para of text.split("\n")) {
    if (para.length === 0) {
      out.push("");
      continue;
    }
    for (let i = 0; i < para.length; i += per) out.push(para.slice(i, i + per));
  }
  return out;
}

function DescTableSvg({ map, x, y }: { map: SheetData; x: number; y: number }) {
  const { t: tr } = useLang();
  const layout = layoutOf(map);
  const controls = map.controls;
  const seq = courseSequence(controls);
  const nums = controlNumbers(controls);
  const length = courseLengthMeters(controls, map.scale);
  const finish = seq.find((c) => c.kind === "finish");
  const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
  const finishLeg =
    finish && lastBeforeFinish
      ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), map.scale)
      : null;
  const mids = seq.filter((c) => c.kind === "control");
  const title = layout.event_name.trim() || map.name;

  const colX: number[] = [x];
  DESC_COL_W.forEach((w) => colX.push(colX[colX.length - 1] + w));
  const right = colX[8];
  const nodes: React.ReactNode[] = [];
  let ry = y;
  let key = 0;
  const rect = (i0: number, i1: number, h: number, fill = "#fff") => {
    nodes.push(
      <rect key={key++} x={colX[i0]} y={ry} width={colX[i1] - colX[i0]} height={h} fill={fill} stroke={SHEET_INK} strokeWidth={0.8} />,
    );
  };
  const gridRow = (h: number, fill = "#fff") => {
    for (let i = 0; i < 8; i++) rect(i, i + 1, h, fill);
  };
  const text = (
    tx: number,
    t: string,
    size: number,
    weight: number,
    anchor: "middle" | "start" = "middle",
    mono = false,
  ) => {
    nodes.push(
      <text
        key={key++}
        x={tx}
        y={ry + DESC_ROW.body / 2}
        fontSize={size}
        fontWeight={weight}
        textAnchor={anchor}
        dominantBaseline="central"
        fill={SHEET_INK}
        fontFamily={mono ? "'Geist Mono Variable', monospace" : "'Geist Variable', 'PingFang SC', 'Microsoft YaHei', sans-serif"}
      >
        {t}
      </text>,
    );
  };
  /** One pictorial cell: symbol if one resolves (Phase G precedence),
   *  else the vocab text — never a silently blank cell with data. */
  const symCell = (c: Control, colIdx: number, col: "c" | "d" | "e" | "f" | "g" | "h", rowH: number) => {
    const cx = (colX[colIdx] + colX[colIdx + 1]) / 2;
    const cy = ry + rowH / 2;
    if (col !== "f") {
      const id = cellSymbolId(c, col);
      if (id) {
        const sym = getIofSymbol(id);
        const h = 16;
        const w = sym ? (h * sym.box.width) / sym.box.height : h;
        nodes.push(
          <g key={key++} transform={`translate(${cx - w / 2} ${cy - h / 2})`} color={SHEET_INK}>
            <IofSymbol id={id} height={h} />
          </g>,
        );
        return;
      }
    }
    const t = cellTextValue(c, col);
    if (t) {
      nodes.push(
        <text key={key++} x={cx} y={cy} fontSize={11.5} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK}>
          {t}
        </text>,
      );
    }
  };

  // Title row (event name) + course summary row + A–H header row.
  rect(0, 8, DESC_ROW.title);
  nodes.push(
    <text key={key++} x={(x + right) / 2} y={ry + DESC_ROW.title / 2} fontSize={16} fontWeight={700} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK} fontFamily="'Geist Variable', 'PingFang SC', 'Microsoft YaHei', sans-serif">
      {title}
    </text>,
  );
  ry += DESC_ROW.title;
  rect(0, 3, DESC_ROW.info);
  rect(3, 6, DESC_ROW.info);
  rect(6, 8, DESC_ROW.info);
  nodes.push(
    <text key={key++} x={(colX[0] + colX[3]) / 2} y={ry + DESC_ROW.info / 2} fontSize={12.5} fontWeight={600} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK}>
      {tr("路线 A")}
    </text>,
    <text key={key++} x={(colX[3] + colX[6]) / 2} y={ry + DESC_ROW.info / 2} fontSize={12.5} fontWeight={600} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK} fontFamily="'Geist Mono Variable', monospace">
      {formatDistance(length)}
    </text>,
    <text key={key++} x={(colX[6] + colX[8]) / 2} y={ry + DESC_ROW.info / 2} fontSize={12.5} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK} fontFamily="'Geist Mono Variable', monospace">
      {tr("{n} 点", { n: mids.length })}
    </text>,
  );
  ry += DESC_ROW.info;
  gridRow(DESC_ROW.head, "#f1f5f9");
  ["A", "B", "C", "D", "E", "F", "G", "H"].forEach((t, i) => {
    nodes.push(
      <text key={key++} x={(colX[i] + colX[i + 1]) / 2} y={ry + DESC_ROW.head / 2} fontSize={11.5} fontWeight={600} textAnchor="middle" dominantBaseline="central" fill={SHEET_INK}>
        {t}
      </text>,
    );
  });
  ry += DESC_ROW.head;

  if (seq.length === 0) {
    rect(0, 8, DESC_ROW.body);
    nodes.push(
      <text key={key++} x={(x + right) / 2} y={ry + DESC_ROW.body / 2} fontSize={11.5} textAnchor="middle" dominantBaseline="central" fill="#64748b">
        {tr("在画布上放置起点、检查点和终点后自动生成")}
      </text>,
    );
    ry += DESC_ROW.body;
  }
  for (const c of seq) {
    if (c.kind === "finish") continue;
    gridRow(DESC_ROW.body);
    if (c.kind === "start") {
      const cx = (colX[0] + colX[1]) / 2;
      const cy = ry + DESC_ROW.body / 2;
      const sym = getIofSymbol("start");
      const h = 15;
      const w = sym ? (h * sym.box.width) / sym.box.height : h;
      nodes.push(
        <g key={key++} transform={`translate(${cx - w / 2} ${cy - h / 2})`} color={SHEET_INK}>
          <IofSymbol id="start" height={h} />
        </g>,
        <text key={key++} x={colX[1] + 8} y={cy} fontSize={12.5} fontWeight={500} dominantBaseline="central" fill={SHEET_INK}>
          {tr("起点")}
        </text>,
      );
    } else {
      text((colX[0] + colX[1]) / 2, String(nums[c.id] ?? ""), 13, 700);
      text((colX[1] + colX[2]) / 2, c.code != null ? String(c.code) : "", 12.5, 400, "middle", true);
      (["c", "d", "e", "f", "g", "h"] as const).forEach((col, i) => symCell(c, i + 2, col, DESC_ROW.body));
    }
    ry += DESC_ROW.body;
  }
  if (finish) {
    rect(0, 8, DESC_ROW.finish);
    const cy = ry + DESC_ROW.finish / 2;
    const sym = getIofSymbol("14.1");
    const h = 10;
    const w = sym ? (h * sym.box.width) / sym.box.height : 60;
    nodes.push(
      <g key={key++} transform={`translate(${x + 10} ${cy - h / 2})`} color={SHEET_INK}>
        <IofSymbol id="14.1" height={h} />
      </g>,
      <text key={key++} x={x + 18 + w} y={cy} fontSize={12} fontWeight={500} dominantBaseline="central" fill={SHEET_INK}>
        {tr("导航至终点{leg}", { leg: finishLeg !== null ? ` ${Math.round(finishLeg)} m` : "" })}
      </text>,
    );
    ry += DESC_ROW.finish;
  }

  return <g data-testid="layout-desc-table">{nodes}</g>;
}

/** The composed finished sheet: layout furniture replacing Marginalia. */
/**
 * Drag-and-drop layout geometry (Phase J) — the single source shared
 * by LayoutLayer (which renders the finished sheet for screen, print
 * and every export) and LayoutPreview (whose drag handles sit at
 * exactly these coordinates), so what you drag is what prints.
 * Positions are stored on the layout as sheet fractions; null falls
 * back to the approved default composition （图四）.
 */
/** Title block centre anchor (event-name baseline), sheet units. */
export function layoutTitleAnchor(map: SheetData): { x: number; y: number } {
  const layout = layoutOf(map);
  if (layout.title_pos)
    return { x: Math.round(layout.title_pos.x * map.width * 10) / 10, y: Math.round(layout.title_pos.y * map.height * 10) / 10 };
  return { x: map.width / 2, y: 58 };
}

/** Description-table top-left corner, sheet units. The event-info
 *  block hangs below the table and follows it when dragged. */
export function layoutDescOrigin(map: SheetData): { x: number; y: number } {
  const layout = layoutOf(map);
  if (layout.desc_pos)
    return { x: Math.round(layout.desc_pos.x * map.width * 10) / 10, y: Math.round(layout.desc_pos.y * map.height * 10) / 10 };
  return { x: map.width - LAYOUT_MARGIN - DESC_TABLE_W, y: 116 };
}

/** Organizer block centre anchor, sheet units. org_pos set → that
 *  centre, and LayoutLayer renders the organizer as a standalone
 *  block there. org_pos null → the centre of the organizer text in
 *  the bottom credit row (where LayoutLayer still renders it), so
 *  the station-4 drag handle overlays exactly what is on the sheet
 *  and grabbing it pins org_pos on the first drag. */
export function layoutOrgAnchor(map: SheetData): { x: number; y: number } {
  const layout = layoutOf(map);
  if (layout.org_pos)
    return { x: Math.round(layout.org_pos.x * map.width * 10) / 10, y: Math.round(layout.org_pos.y * map.height * 10) / 10 };
  const labelW = tNow("主办单位：{name}", { name: layout.organizer.trim() }).length * 14; // credit row fontSize 14
  return { x: LAYOUT_MARGIN + labelW / 2, y: map.height - 21 };
}

/** Wrapped event-info lines (shared by the renderer and the block
 *  height the drag handle needs). Content comes from the station-4
 *  panel inputs and re-renders live on every keystroke. */
export function layoutInfoLines(map: SheetData): string[] {
  const ei = layoutOf(map).event_info;
  const lines: string[] = [];
  if (ei.show) {
    const per = Math.max(8, Math.floor(DESC_TABLE_W / 12.5));
    const fields: [string, string][] = [
      ["集合点", ei.meeting_point],
      ["出发间隔", ei.start_interval],
      ["关门时间", ei.closing_time],
      ["安全提示", ei.safety],
    ];
    for (const [label, v] of fields) {
      if (v.trim()) lines.push(...wrapChars(tNow("{label}：{v}", { label: tNow(label), v: v.trim() }), per));
    }
  }
  return lines;
}

/** Total height of the description block (table + following info). */
export function layoutDescBlockH(map: SheetData): number {
  const layout = layoutOf(map);
  let h = layout.show_desc ? descTableHeight(map.controls) : 0;
  const info = layoutInfoLines(map);
  if (info.length) h += 18 + 20 + info.length * 17;
  return h;
}

export function LayoutLayer({ map, hideSponsorLogos = false }: { map: SheetData; hideSponsorLogos?: boolean }) {
  const { t } = useLang();
  // Footer credit (local v1.26): the standard named here follows the
  // base map's own standard (ISSprOM for sprint bases, ISOM for
  // forest) — it hardcoded "ISOM 2017-2" before, mislabelling every
  // sprint sheet. No recorded standard → no standard claimed.
  const std = baseStandardOf(map);
  const credit = std ? t("{std} · 定向制图室", { std }) : t("定向制图室");
  // The title block's own standard segment follows the same rule
  // (it hardcoded "ISOM 2017" — a third mislabelling spot next to
  // the two footer lines). Short form drops the "-2" revision tag.
  const stdSeg = std ? t(" · 制图标准 {std}", { std: std.replace(/-2$/, "") }) : "";
  const layout = layoutOf(map);
  const W = map.width;
  const H = map.height;
  const bodyRot = rotationOf(baseTransformOf(map));
  const title = layout.event_name.trim() || map.name;
  const barMeters = Math.round(map.scale / 25);
  const ta = layoutTitleAnchor(map);
  const descO = layoutDescOrigin(map);
  const descX = descO.x;
  const descY = descO.y;
  const orgA = layoutOrgAnchor(map);
  const orgFree = layout.org_pos != null && layout.organizer.trim() !== "";
  const infoLines = layoutInfoLines(map);
  const infoY = descY + (layout.show_desc ? descTableHeight(map.controls) : 0) + 18;
  const logoSponsors = hideSponsorLogos ? [] : layout.sponsors.filter((s) => s.logo);
  const nameSponsors = layout.sponsors.filter((s) => !s.logo && s.name.trim());
  const font = "'Geist Variable', 'PingFang SC', 'Microsoft YaHei', sans-serif";

  return (
    <g pointerEvents="none" data-testid="layout-layer" fontFamily={font}>
      {/* Title band: event name + scale/standards line, anchored at
          layoutTitleAnchor (draggable in station 4 via title_pos;
          default = top centre). The north arrow is NOT part of this
          paper furniture — it belongs to the map body (see below). */}
      <g data-testid="layout-title-block">
        <text
          x={ta.x}
          y={ta.y}
          fontSize={31}
          fontWeight={700}
          textAnchor="middle"
          fill={ISOM.black}
          style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 4 }}
        >
          {title}
        </text>
        <text x={ta.x} y={ta.y + 30} fontSize={13.5} textAnchor="middle" fill="#444" style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
          {t("比例尺 1:{scale} · 等高距 {interval} m{stdseg} · 说明标准 IOF 2018/2024{decl}", {
            scale: map.scale.toLocaleString(),
            interval: map.contour_interval ?? 5,
            stdseg: stdSeg,
            decl:
              map.declination !== null && map.declination !== undefined
                ? t(" · 磁偏角 {d}°", { d: `${map.declination >= 0 ? "+" : ""}${map.declination.toFixed(1)}` })
                : "",
          })}
        </text>
      </g>
      {/* Standalone organizer block (Phase J completion): rendered
          only when org_pos pins it — the mapper dragged it out of
          the credit row to a chosen spot on the sheet. Styled like
          the title block's sub-line. When org_pos is null the
          organizer stays in the bottom credit row below, unchanged. */}
      {orgFree && (
        <g data-testid="layout-org-block">
          <text x={orgA.x} y={orgA.y} fontSize={13.5} textAnchor="middle" fill="#444" style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
            {t("主办：{name}", { name: layout.organizer.trim() })}
          </text>
        </g>
      )}
      {/* North arrow (local v1.13): bound to the MAP BODY, not the
          paper. The group rotates by the stored body rotation about
          the sheet centre, so when the body is turned to fit the
          paper the arrow turns with it — staying at the body's
          top-right corner and pointing to magnetic north. At
          rotation 0 it renders exactly where it always did.
          v1.17: NOT rendered when the map has a visible base image —
          a generated base already carries the generator's baked
          north emblem (red/grey dart + green N) inside the map
          frame, and drawing this black arrow too put TWO different
          north arrows on the finished sheet (Lijian: 有两个指北针；
          north elements belong to the base map). Base-less
          (editor-native) maps keep this arrow — it is their only
          north reference. */}
      {!map.base_image || map.base_visible === false ? (
        <g transform={bodyRot ? `rotate(${bodyRot} ${W / 2} ${H / 2})` : undefined} data-testid="layout-north-arrow">
          <g transform={`translate(${W - 56} 44)`}>
            <circle r={23} fill="#fff" fillOpacity={0.88} />
            <path d="M0 -17 L6.5 7.5 L0 2.8 L-6.5 7.5 Z" fill={ISOM.black} />
            <text y={20} fontSize={10} fontWeight={700} textAnchor="middle" fill={ISOM.black}>
              N
            </text>
          </g>
        </g>
      ) : null}

      {layout.show_desc && (
        <g data-testid="layout-desc-block">
          <DescTableSvg map={map} x={descX} y={descY} />
        </g>
      )}

      {infoLines.length > 0 && (
        <g data-testid="layout-event-info">
          <text x={descX} y={infoY} fontSize={13.5} fontWeight={700} fill={ISOM.black} style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
            {t("赛事信息")}
          </text>
          {infoLines.map((line, i) => (
            <text key={i} x={descX} y={infoY + 20 + i * 17} fontSize={12.5} fill="#333" style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
              {line}
            </text>
          ))}
        </g>
      )}

      {/* Freely placed sponsor logos (station 4 drags these). */}
      {logoSponsors.map((s) => {
        const h = 0.055 * H * s.scale;
        const w = h * s.aspect;
        const cx = s.x * W;
        const cy = s.y * H;
        return (
          <g key={s.id} data-testid={`layout-sponsor-${s.id}`}>
            <image href={s.logo as string} x={cx - w / 2} y={cy - h / 2} width={w} height={h} preserveAspectRatio="xMidYMid meet" />
            {s.name.trim() && (
              <text x={cx} y={cy + h / 2 + 15} fontSize={11} textAnchor="middle" fill="#333" style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
                {s.name}
              </text>
            )}
          </g>
        );
      })}

      {/* Scale bar, bottom-left above the credit row. */}
      <g transform={`translate(28 ${H - 92})`}>
        <rect x={-6} y={-20} width={226} height={44} fill="#fff" fillOpacity={0.88} />
        {[0, 1, 2, 3].map((i) => (
          <rect key={i} x={i * 50} y={0} width={50} height={6} fill={i % 2 ? "#fff" : ISOM.black} stroke={ISOM.black} strokeWidth={0.6} />
        ))}
        <text x={0} y={-6} fontSize={10} fill={ISOM.black}>
          0
        </text>
        <text x={200} y={-6} fontSize={10} textAnchor="end" fill={ISOM.black}>
          {`${barMeters} m`}
        </text>
        <text x={0} y={19} fontSize={9} fill="#555">
          {credit}
        </text>
      </g>

      {/* Credit row along the bottom edge: organizer left (only
          while org_pos is null — once pinned it renders as the
          standalone block above), name-only sponsors right. */}
      {!layout.org_pos && layout.organizer.trim() && (
        <text x={LAYOUT_MARGIN} y={H - 16} fontSize={14} fontWeight={600} fill={ISOM.black} style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
          {t("主办单位：{name}", { name: layout.organizer.trim() })}
        </text>
      )}
      {nameSponsors.length > 0 && (
        <text x={W - LAYOUT_MARGIN} y={H - 16} fontSize={13} textAnchor="end" fill="#333" style={{ paintOrder: "stroke", stroke: "#fff", strokeWidth: 3 }}>
          {t("赞助单位：{names}", { names: nameSponsors.map((s) => s.name.trim()).join(" · ") })}
        </text>
      )}
    </g>
  );
}

function Marginalia({ map }: { map: SheetData }) {
  const { t } = useLang();
  // Footer credit follows the base's standard (local v1.26 — see
  // LayoutLayer).
  const std = baseStandardOf(map);
  const credit = std ? t("{std} · 定向制图室", { std }) : t("定向制图室");
  const barMeters = Math.round(map.scale / 25); // always 40 mm = 200 units
  const by = map.height - 52;
  const bodyRot = rotationOf(baseTransformOf(map));
  return (
    <g fontFamily="'Space Grotesk Variable', 'PingFang SC', sans-serif" pointerEvents="none">
      <g>
        <rect x={24} y={22} width={Math.min(map.width - 150, 40 + map.name.length * 24)} height={66} fill="#fff" fillOpacity={0.88} />
        <text x={36} y={56} fontSize={26} fontWeight={700} fill={ISOM.black}>
          {map.name}
        </text>
        <text x={36} y={78} fontSize={13} fill="#444">
          {t("1:{scale}  ·  等高距 {interval} m", { scale: map.scale.toLocaleString(), interval: map.contour_interval ?? 5 })}
        </text>
      </g>
      {/* North arrow (local v1.13): rotates with the map body like
          the layout layer's arrow — never fixed to the paper.
          v1.17: suppressed when a base image is visible, same rule
          as the layout arrow — the base's baked emblem is the one
          north arrow (see LayoutLayer). */}
      {!map.base_image || map.base_visible === false ? (
        <g transform={bodyRot ? `rotate(${bodyRot} ${map.width / 2} ${map.height / 2})` : undefined} data-testid="marginalia-north-arrow">
          <g transform={`translate(${map.width - 60} 40)`}>
            <circle r={24} fill="#fff" fillOpacity={0.88} />
            <path d="M0 -18 L7 8 L0 3 L-7 8 Z" fill={ISOM.black} />
            <text y={21} fontSize={10} fontWeight={700} textAnchor="middle" fill={ISOM.black}>
              N
            </text>
          </g>
        </g>
      ) : null}
      <g transform={`translate(28 ${by})`}>
        <rect x={-6} y={-20} width={226} height={44} fill="#fff" fillOpacity={0.88} />
        {[0, 1, 2, 3].map((i) => (
          <rect key={i} x={i * 50} y={0} width={50} height={6} fill={i % 2 ? "#fff" : ISOM.black} stroke={ISOM.black} strokeWidth={0.6} />
        ))}
        <text x={0} y={-6} fontSize={10} fill={ISOM.black}>
          0
        </text>
        <text x={200} y={-6} fontSize={10} textAnchor="end" fill={ISOM.black}>
          {`${barMeters} m`}
        </text>
        <text x={0} y={19} fontSize={9} fill="#555">
          {credit}
        </text>
      </g>
    </g>
  );
}

/** The map's base-map calibration, defaulting to identity for old data. */
export function baseTransformOf(map: SheetData): BaseTransform {
  return map.base_transform ?? IDENTITY_BASE_TRANSFORM;
}

/**
 * SVG transform for the underlay image (gap #2). The image keeps its legacy
 * full-sheet meet fit; calibration applies T(dx, dy) ∘ S(scale about the
 * sheet centre) on top of it. Because the translation is outermost, a
 * pointer delta in sheet units moves the image by exactly that delta —
 * the editor's drag uses the same formula. Identity renders no transform.
 */
export function baseImageTransform(map: SheetData): string | undefined {
  const bt = baseTransformOf(map);
  const rot = bt.rotation ?? 0;
  if (bt.dx === 0 && bt.dy === 0 && bt.scale === 1 && rot === 0) return undefined;
  const cx = map.width / 2;
  const cy = map.height / 2;
  const calib = `translate(${cx + bt.dx} ${cy + bt.dy}) scale(${bt.scale}) translate(${-cx} ${-cy})`;
  // Map-body rotation (local v1.9): outermost, about the sheet
  // centre — the same centre lib/sheetOps bakes the vector layers
  // around, so image and vectors turn as one rigid body. Rotation
  // is rigid: the rendered size (and thus the scale) never changes.
  return rot === 0 ? calib : `rotate(${rot} ${cx} ${cy}) ${calib}`;
}

/**
 * 图白 (local v1.9): the even-odd path that whitens everything
 * outside the base image's placement quad — the sheet rect minus
 * the (possibly rotated) underlay quad. Rendered in the whiteout
 * paint slot (after all map content, before layout furniture), so
 * the finished sheet's map body sits on clean white and furniture
 * is never whitened. Needs the stored natural size; without it the
 * quad cannot be computed and no mask is drawn.
 */
export function frameWhiteoutD(map: SheetData): string | null {
  const nat = baseNaturalOf(map);
  if (!map.base_image || !nat) return null;
  const quad = placementQuad({ width: map.width, height: map.height }, baseTransformOf(map), nat);
  const inner = quad.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ") + " Z";
  return `M0 0 H${map.width} V${map.height} H0 Z ${inner}`;
}

interface LayersProps {
  map: SheetData;
  uid: string;
  interactive?: boolean;
  hit?: number;
  showCourse?: boolean;
  showMarginalia?: boolean;
  /** Phase H: render the composed finished-sheet layout instead of the
   *  plain marginalia (print/export/preview only — never the edit canvas). */
  showLayout?: boolean;
  /** Phase H preview only: the layout station draws sponsor logos as
   *  draggable HTML overlays, so the SVG layer must skip them there. */
  hideSponsorLogos?: boolean;
}

export function MapLayers({ map, uid, interactive, hit, showCourse = true, showMarginalia = true, showLayout = false, hideSponsorLogos = false }: LayersProps) {
  const sorted = [...map.features].sort(
    (a, b) => (SYMBOL_BY_CODE[a.symbol]?.z ?? 50) - (SYMBOL_BY_CODE[b.symbol]?.z ?? 50),
  );
  // Local v1.13: the magnetic north lines belong to the MAP BODY, not
  // the paper (Lijian: 磁北线和指北箭头不应附着在纸上，应该和底图固定
  // 在一起). They render in a group rotated by the stored map-body
  // rotation about the sheet centre — the same pivot rotateMapBody
  // and baseImageTransform use — so lines, base image, features and
  // course always turn as one rigid body and the lines keep pointing
  // to magnetic north. The grid is drawn oversize so a rotated sheet
  // stays covered corner to corner (the sheet clip trims the excess).
  const bodyRot = rotationOf(baseTransformOf(map));
  const northLines = [];
  for (let x = 150 - Math.ceil(map.height / 150) * 150; x < map.width + map.height; x += 150) northLines.push(x);
  const whiteout = whiteoutStrokesOf(map);
  return (
    <g>
      <clipPath id={`${uid}-clip`}>
        <rect width={map.width} height={map.height} />
      </clipPath>
      <rect width={map.width} height={map.height} fill="#fff" data-sheet="1" />
      <g clipPath={`url(#${uid}-clip)`}>
        {map.base_image && map.base_visible !== false && (
          <g transform={baseImageTransform(map)} data-testid="base-image-transform">
            <image
              href={map.base_image}
              width={map.width}
              height={map.height}
              preserveAspectRatio="xMidYMid meet"
              opacity={map.base_opacity ?? 0.6}
              pointerEvents="none"
              data-testid="base-image-layer"
            />
          </g>
        )}
        {sorted.map((f) => (
          <g key={f.id} data-fid={interactive ? f.id : undefined}>
            <FeatureShape f={f} uid={uid} hit={interactive ? hit : undefined} editOverlay={!!interactive} />
          </g>
        ))}
        {/* v1.17 audit: this editor-drawn grid (fixed 150-unit
            spacing, ISOM blue) renders ON TOP of everything,
            including a generated base image — which already has
            the generator's (red) north lines baked in at its own
            spacing. Two grids on one map = visible doubling, so
            the lines follow the same rule as the north arrows:
            suppressed while a base image is visible; kept for
            base-less maps, where they are the only north lines. */}
        {!map.base_image || map.base_visible === false ? (
          <g transform={bodyRot ? `rotate(${bodyRot} ${map.width / 2} ${map.height / 2})` : undefined} data-testid="north-lines">
            {northLines.map((x) => (
              <line key={x} x1={x} y1={-map.height} x2={x} y2={map.height * 2} stroke={ISOM.blue} strokeWidth={0.5} opacity={0.55} pointerEvents="none" />
            ))}
          </g>
        ) : null}
        {showCourse && <CourseLayer controls={map.controls} interactive={interactive} />}
        {/* Whiteout brush (Phase I) — paint order is the contract:
            ALL map content (base image, features, labels, north lines,
            course) → whiteout strokes → layout furniture (rendered
            after this clip group, never whitened: the cleared corners
            are where sponsor logos go). Each stroke is a white smooth
            path (pathD's Catmull-Rom mode) with round caps/joins, so a
            brushed edge reads as one continuous silky band — no
            polyline zigzag, no dot strings. A one-point stroke is a
            round dab (circle). The strokes are map state: every
            station, the layout preview, print and the PNG/SVG/PDF
            exports all render this same layer. */}
        {layoutOf(map).frame_whiteout === true && frameWhiteoutD(map) && (
          <path d={frameWhiteoutD(map)!} fill="#fff" fillRule="evenodd" pointerEvents="none" data-testid="frame-whiteout" />
        )}
        {whiteout.length > 0 && (
          <g data-testid="whiteout-layer" pointerEvents="none">
            {whiteout.map((s, i) =>
              s.points.length === 1 ? (
                <circle key={i} cx={s.points[0][0]} cy={s.points[0][1]} r={s.radius} fill="#fff" data-testid="whiteout-dab" />
              ) : (
                <path
                  key={i}
                  d={pathD(s.points, false, true)}
                  fill="none"
                  stroke="#fff"
                  strokeWidth={s.radius * 2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  data-testid="whiteout-stroke"
                />
              ),
            )}
          </g>
        )}
      </g>
      {showLayout ? <LayoutLayer map={map} hideSponsorLogos={hideSponsorLogos} /> : showMarginalia && <Marginalia map={map} />}
      <rect width={map.width} height={map.height} fill="none" stroke="#1A1A1A" strokeWidth={1} pointerEvents="none" />
    </g>
  );
}

interface StaticProps {
  map: SheetData;
  className?: string;
  svgRef?: Ref<SVGSVGElement>;
  showMarginalia?: boolean;
  showLayout?: boolean;
  hideSponsorLogos?: boolean;
  testId?: string;
}

export function MapStatic({ map, className, svgRef, showMarginalia = true, showLayout = false, hideSponsorLogos = false, testId }: StaticProps) {
  const uid = `m${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <svg
      ref={svgRef}
      viewBox={`0 0 ${map.width} ${map.height}`}
      className={className}
      data-testid={testId}
      xmlns="http://www.w3.org/2000/svg"
    >
      <MapDefs uid={uid} />
      <MapLayers map={map} uid={uid} showMarginalia={showMarginalia} showLayout={showLayout} hideSponsorLogos={hideSponsorLogos} />
    </svg>
  );
}

const SWATCH_LINE: Pt[] = [
  [5, 22],
  [16, 11],
  [30, 20],
  [43, 8],
];
const SWATCH_AREA: Pt[] = [
  [6, 5],
  [42, 5],
  [42, 25],
  [6, 25],
];

export function SymbolSwatch({ code }: { code: string }) {
  const uid = `w${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const def = SYMBOL_BY_CODE[code];
  if (!def) return null;
  let body;
  if (def.kind === "text") {
    body = (
      <text x={24} y={20} fontSize={14} fontStyle="italic" fontWeight={700} textAnchor="middle" fill={ISOM.black}>
        Aa
      </text>
    );
  } else if (def.kind === "point") {
    body = (
      <g transform="translate(24 15) scale(2.4) translate(-24 -15)">
        <FeatureShape f={{ id: "s", symbol: code, points: [[24, 15]], text: null }} uid={uid} />
      </g>
    );
  } else {
    const pts = def.kind === "area" ? SWATCH_AREA : SWATCH_LINE;
    body = (
      <g transform={def.kind === "line" ? "translate(24 15) scale(1.4) translate(-24 -15)" : undefined}>
        <FeatureShape f={{ id: "s", symbol: code, points: pts, text: null }} uid={uid} />
      </g>
    );
  }
  return (
    <svg viewBox="0 0 48 30" className="h-7 w-11 shrink-0 rounded-sm bg-white ring-1 ring-slate-200">
      <MapDefs uid={uid} />
      {body}
    </svg>
  );
}

export function CourseSwatch({ kind }: { kind: Control["kind"] }) {
  const c: Control = { id: "x", kind, x: 24, y: 24, code: null, c: "", d: "", e: "", f: "", g: "", h: "" };
  return (
    <svg viewBox="0 0 48 48" className="h-7 w-7 shrink-0">
      {kind === "start" && <path d={startTriangle(c)} fill="none" stroke={ISOM.course} strokeWidth={3} />}
      {kind === "control" && <circle cx={24} cy={24} r={15} fill="none" stroke={ISOM.course} strokeWidth={3} />}
      {kind === "finish" && (
        <>
          <circle cx={24} cy={24} r={11} fill="none" stroke={ISOM.course} strokeWidth={3} />
          <circle cx={24} cy={24} r={18} fill="none" stroke={ISOM.course} strokeWidth={3} />
        </>
      )}
    </svg>
  );
}
