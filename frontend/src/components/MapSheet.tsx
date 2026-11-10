import { useId, type Ref } from "react";
import { IDENTITY_BASE_TRANSFORM, type BaseTransform, type Control, type Feature, type Pt, type SheetData } from "@/lib/types";
import { ISOM, SYMBOL_BY_CODE } from "@/lib/symbols";
import { controlNumbers, COURSE_RADIUS, courseLegs, courseSequence } from "@/lib/course";

const SMOOTH = new Set([
  "contour", "index_contour", "form_line", "stream", "track", "footpath", "road", "lake", "marsh",
  "open_land", "rough_open", "forest_slow", "forest_difficult", "vegetation_impassable", "stony_ground",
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
};

// Teeth/barbs for the two tagged line symbols (ISOM magnitudes, sheet units).
const CLIFF_TEETH = { spacing: 5, len: 3, w: 0.8 };
const FENCE_BARBS = { spacing: 7.5, len: 2.5, w: 0.7 };

const AREA_STYLE: Record<string, { fill: string; stroke?: string; w?: number }> = {
  open_land: { fill: ISOM.yellow },
  rough_open: { fill: ISOM.yellowLight },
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
}

export function FeatureShape({ f, uid, hit }: ShapeProps) {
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
        {f.text || "注记"}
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
    if (f.symbol === "marsh" || f.symbol === "stony_ground") {
      return <path d={d} fill={`url(#${uid}-${f.symbol === "marsh" ? "marsh" : "stony"})`} />;
    }
    const s = AREA_STYLE[f.symbol] ?? { fill: "#ccc" };
    return <path d={d} fill={s.fill} stroke={s.stroke ?? "none"} strokeWidth={s.w ?? 0} strokeLinejoin="round" />;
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

function Marginalia({ map }: { map: SheetData }) {
  const barMeters = Math.round(map.scale / 25); // always 40 mm = 200 units
  const by = map.height - 52;
  return (
    <g fontFamily="'Space Grotesk Variable', 'PingFang SC', sans-serif" pointerEvents="none">
      <g>
        <rect x={24} y={22} width={Math.min(map.width - 150, 40 + map.name.length * 24)} height={66} fill="#fff" fillOpacity={0.88} />
        <text x={36} y={56} fontSize={26} fontWeight={700} fill={ISOM.black}>
          {map.name}
        </text>
        <text x={36} y={78} fontSize={13} fill="#444">
          {`1:${map.scale.toLocaleString()}  ·  等高距 ${map.contour_interval ?? 5} m`}
        </text>
      </g>
      <g transform={`translate(${map.width - 60} 40)`}>
        <circle r={24} fill="#fff" fillOpacity={0.88} />
        <path d="M0 -18 L7 8 L0 3 L-7 8 Z" fill={ISOM.black} />
        <text y={21} fontSize={10} fontWeight={700} textAnchor="middle" fill={ISOM.black}>
          N
        </text>
      </g>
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
          ISOM 2017-2 · 定向制图室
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
  if (bt.dx === 0 && bt.dy === 0 && bt.scale === 1) return undefined;
  const cx = map.width / 2;
  const cy = map.height / 2;
  return `translate(${cx + bt.dx} ${cy + bt.dy}) scale(${bt.scale}) translate(${-cx} ${-cy})`;
}

interface LayersProps {
  map: SheetData;
  uid: string;
  interactive?: boolean;
  hit?: number;
  showCourse?: boolean;
  showMarginalia?: boolean;
}

export function MapLayers({ map, uid, interactive, hit, showCourse = true, showMarginalia = true }: LayersProps) {
  const sorted = [...map.features].sort(
    (a, b) => (SYMBOL_BY_CODE[a.symbol]?.z ?? 50) - (SYMBOL_BY_CODE[b.symbol]?.z ?? 50),
  );
  const northLines = [];
  for (let x = 150; x < map.width; x += 150) northLines.push(x);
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
            <FeatureShape f={f} uid={uid} hit={interactive ? hit : undefined} />
          </g>
        ))}
        {northLines.map((x) => (
          <line key={x} x1={x} y1={0} x2={x} y2={map.height} stroke={ISOM.blue} strokeWidth={0.5} opacity={0.55} pointerEvents="none" />
        ))}
        {showCourse && <CourseLayer controls={map.controls} interactive={interactive} />}
      </g>
      {showMarginalia && <Marginalia map={map} />}
      <rect width={map.width} height={map.height} fill="none" stroke="#1A1A1A" strokeWidth={1} pointerEvents="none" />
    </g>
  );
}

interface StaticProps {
  map: SheetData;
  className?: string;
  svgRef?: Ref<SVGSVGElement>;
  showMarginalia?: boolean;
  testId?: string;
}

export function MapStatic({ map, className, svgRef, showMarginalia = true, testId }: StaticProps) {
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
      <MapLayers map={map} uid={uid} showMarginalia={showMarginalia} />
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
