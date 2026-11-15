// Pure geometry helpers for the Phase K object-editing tools
// (node editing, snapping, line surgery, polygon booleans). All
// functions work in raw sheet units and never mutate their inputs;
// the Editor rounds results to its usual 0.1-unit grid when applying
// them, and scripts/prove-phase-k.test.tsx pins the math directly.

import { SYMBOL_BY_CODE } from "./symbols";
import type { Feature, Pt } from "./types";
import { tNow } from "@/lib/i18n";

/** Distance from p to segment a→b, with the closest point on the
 *  segment and the parameter t along it (0 at a, 1 at b). */
export function distPtSeg(p: Pt, a: Pt, b: Pt): { d: number; proj: Pt; t: number } {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  if (len2 === 0) return { d: Math.hypot(p[0] - a[0], p[1] - a[1]), proj: [a[0], a[1]], t: 0 };
  let t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2;
  t = Math.min(1, Math.max(0, t));
  const proj: Pt = [a[0] + dx * t, a[1] + dy * t];
  return { d: Math.hypot(p[0] - proj[0], p[1] - proj[1]), proj, t };
}

/**
 * Snap candidate for a point being placed or dragged (Phase K1):
 * the nearest vertex of, or the nearest point on any segment of,
 * every feature except `excludeId` (the feature being edited must
 * not snap onto itself). Point/text features contribute their single
 * point as a vertex candidate. Returns the snapped position plus the
 * exact target point (the editor draws its hint marker there), or
 * null when nothing is within `threshold` sheet units.
 */
export function snapPoint(
  p: Pt,
  features: Feature[],
  excludeId: string | null,
  threshold: number,
): { pt: Pt; target: Pt } | null {
  const best = { d: Infinity, target: p };
  const consider = (target: Pt, d: number) => {
    if (d <= threshold && d < best.d) {
      best.d = d;
      best.target = target;
    }
  };
  for (const f of features) {
    if (excludeId !== null && f.id === excludeId) continue;
    const pts = f.points;
    for (const v of pts) consider(v, Math.hypot(p[0] - v[0], p[1] - v[1]));
    for (let i = 0; i < pts.length - 1; i++) {
      const r = distPtSeg(p, pts[i], pts[i + 1]);
      consider(r.proj, r.d);
    }
    // Closed shapes (areas): the last→first segment is snappable too.
    if (pts.length >= 3 && SYMBOL_BY_CODE[f.symbol]?.kind === "area") {
      const r = distPtSeg(p, pts[pts.length - 1], pts[0]);
      consider(r.proj, r.d);
    }
  }
  return best.d <= threshold ? { pt: best.target, target: best.target } : null;
}

/**
 * Insert a vertex into a polyline/ring at the point of the ring
 * closest to p: the projection of p onto its nearest segment.
 * Returns the new point array (the inserted point sits at index
 * `idx`, between the segment's endpoints) or null for <2 points.
 * For a closed ring pass closed=true so the last→first segment also
 * competes (insertion then appends at the end, index = length).
 */
/**
 * One Chaikin corner-cutting pass over an OPEN polyline: endpoints
 * are kept, every segment contributes its 1/4 and 3/4 points.
 * Node count goes n -> 2n, so callers control the iteration count.
 */
export function chaikinPass(pts: Pt[]): Pt[] {
  if (pts.length < 3) return pts.map((p) => [...p] as Pt);
  const out: Pt[] = [[...pts[0]] as Pt];
  for (let i = 0; i < pts.length - 1; i++) {
    const [ax, ay] = pts[i];
    const [bx, by] = pts[i + 1];
    out.push([ax * 0.75 + bx * 0.25, ay * 0.75 + by * 0.25]);
    out.push([ax * 0.25 + bx * 0.75, ay * 0.25 + by * 0.75]);
  }
  out.push([...pts[pts.length - 1]] as Pt);
  return out;
}

/**
 * Smooth an open line with Chaikin passes (Phase K2 one-click
 * 平滑）. Iteration count is budgeted by input size so the node
 * count stays controlled: <=10 points get 2 passes (n -> ~4n),
 * longer lines 1 pass (n -> 2n). Lines under 3 points pass through.
 */
export function smoothLinePoints(pts: Pt[]): Pt[] {
  if (pts.length < 3) return pts;
  const passes = pts.length <= 10 ? 2 : 1;
  let out = pts;
  for (let i = 0; i < passes; i++) out = chaikinPass(out);
  return out;
}

/**
 * Split an open line at vertex `idx` (Phase K2 拆分）: the two
 * halves share the split vertex. Only interior vertices are valid
 * split points (splitting at an endpoint would leave a 1-point
 * stub); returns null otherwise.
 */
export function splitLineAt(pts: Pt[], idx: number): [Pt[], Pt[]] | null {
  if (idx <= 0 || idx >= pts.length - 1) return null;
  return [pts.slice(0, idx + 1).map((p) => [...p] as Pt), pts.slice(idx).map((p) => [...p] as Pt)];
}

/**
 * Join two open lines whose endpoints nearly touch (Phase K2 连接）.
 * All four endpoint pairings are tried (either line may need
 * reversing); the shared joint vertex is kept once. Returns the
 * merged polyline, or null when no pairing is within `tolerance`.
 */
export function joinLines(a: Pt[], b: Pt[], tolerance: number): Pt[] | null {
  if (a.length < 2 || b.length < 2) return null;
  const rev = (pts: Pt[]) => [...pts].reverse();
  const combos: { d: number; merged: Pt[] }[] = [
    { d: Math.hypot(a[a.length - 1][0] - b[0][0], a[a.length - 1][1] - b[0][1]), merged: [...a, ...b.slice(1)] },
    { d: Math.hypot(a[a.length - 1][0] - b[b.length - 1][0], a[a.length - 1][1] - b[b.length - 1][1]), merged: [...a, ...rev(b).slice(1)] },
    { d: Math.hypot(a[0][0] - b[b.length - 1][0], a[0][1] - b[b.length - 1][1]), merged: [...b, ...a.slice(1)] },
    { d: Math.hypot(a[0][0] - b[0][0], a[0][1] - b[0][1]), merged: [...rev(b), ...a.slice(1)] },
  ];
  combos.sort((x, y) => x.d - y.d);
  return combos[0].d <= tolerance ? combos[0].merged.map((p) => [...p] as Pt) : null;
}

// ---------------------------------------------------------------------------
// Polygon booleans (Phase K3): union / difference of two SIMPLE rings
// (no holes, no self-intersection) via Greiner–Hormann clipping.
//
// Robustness contract (honest limits): inputs are validated first —
// self-intersecting rings, duplicate/collinear-degenerate vertices
// and any vertex-on-edge or shared-edge contact between the two
// rings are REJECTED with a user-facing message instead of being
// fed to an algorithm that would silently produce garbage. A
// difference whose result would need a hole (B strictly inside A)
// is likewise rejected. Within those limits the results are exact
// for ordinary overlapping map polygons.
// ---------------------------------------------------------------------------

export type BooleanResult = { ok: true; rings: Pt[][] } | { ok: false; error: string };

function cross(o: Pt, a: Pt, b: Pt): number {
  return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
}

function signedArea(ring: Pt[]): number {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const [x1, y1] = ring[i];
    const [x2, y2] = ring[(i + 1) % ring.length];
    s += x1 * y2 - x2 * y1;
  }
  return s / 2;
}

/** Proper intersection of segments p1p2 / p3p4 (crossing in both
 *  interiors). Parallel or collinear pairs return null — callers
 *  treat those as degeneracies, never as crossings. */
function segCross(p1: Pt, p2: Pt, p3: Pt, p4: Pt): { pt: Pt; t: number; u: number } | null {
  const d1 = cross(p3, p4, p1);
  const d2 = cross(p3, p4, p2);
  const d3 = cross(p1, p2, p3);
  const d4 = cross(p1, p2, p4);
  if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) {
    const t = Math.abs(d1) / (Math.abs(d1) + Math.abs(d2));
    const u = Math.abs(d3) / (Math.abs(d3) + Math.abs(d4));
    return { pt: [p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t], t, u };
  }
  return null;
}

function pointOnSeg(p: Pt, a: Pt, b: Pt, eps: number): boolean {
  if (Math.abs(cross(a, b, p)) > eps) return false;
  const dot = (p[0] - a[0]) * (p[0] - b[0]) + (p[1] - a[1]) * (p[1] - b[1]);
  return dot <= eps;
}

function pointInRing(p: Pt, ring: Pt[]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Self-intersection test: any two non-adjacent edges crossing, or a
 *  vertex lying on a non-adjacent edge. O(n²) — fine for map rings. */
function ringSelfIntersects(ring: Pt[]): boolean {
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const a1 = ring[i];
    const a2 = ring[(i + 1) % n];
    for (let j = i + 1; j < n; j++) {
      if (j === i + 1 || (i === 0 && j === n - 1)) continue; // adjacent edges share a vertex
      const b1 = ring[j];
      const b2 = ring[(j + 1) % n];
      if (segCross(a1, a2, b1, b2)) return true;
      if (pointOnSeg(b1, a1, a2, 1e-7) || pointOnSeg(a1, b1, b2, 1e-7)) return true;
    }
  }
  return false;
}

/** Validate one input ring; returns a user-facing error or null. */
function validateRing(ring: Pt[]): string | null {
  if (ring.length < 3) return tNow("面地物至少需要 3 个节点");
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-6) return "面地物有重合的相邻节点，请先删掉重复节点";
  }
  // Self-intersection first: a bowtie's signed area cancels to ~0,
  // so the area check below would mask the real problem.
  if (ringSelfIntersects(ring)) return "面地物边界自交（不是简单多边形），请先修正形状再做布尔运算";
  if (Math.abs(signedArea(ring)) < 1e-6) return "面地物面积过小或已退化成一条线";
  return null;
}

/** Degenerate contact between the two rings (vertex on the other's
 *  edge, shared vertices, collinear overlapping edges) makes the
 *  clipping ambiguous — reject instead of guessing. */
function ringsTouchDegenerate(a: Pt[], b: Pt[]): boolean {
  for (const v of a) for (let i = 0; i < b.length; i++) if (pointOnSeg(v, b[i], b[(i + 1) % b.length], 1e-6)) return true;
  for (const v of b) for (let i = 0; i < a.length; i++) if (pointOnSeg(v, a[i], a[(i + 1) % a.length], 1e-6)) return true;
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      const a1 = a[i];
      const a2 = a[(i + 1) % a.length];
      const b1 = b[j];
      const b2 = b[(j + 1) % b.length];
      // Parallel + collinear edges: overlapping or not, treat shared
      // direction on the same line as degenerate for this tool.
      if (Math.abs(cross(a1, a2, b1)) < 1e-7 && Math.abs(cross(a1, a2, b2)) < 1e-7) {
        const overlap =
          Math.max(Math.min(a1[0], a2[0]), Math.min(b1[0], b2[0])) <= Math.min(Math.max(a1[0], a2[0]), Math.max(b1[0], b2[0])) + 1e-7 &&
          Math.max(Math.min(a1[1], a2[1]), Math.min(b1[1], b2[1])) <= Math.min(Math.max(a1[1], a2[1]), Math.max(b1[1], b2[1])) + 1e-7;
        if (overlap) return true;
      }
    }
  }
  return false;
}

interface GNode {
  p: Pt;
  next: GNode;
  prev: GNode;
  neighbour: GNode | null;
  intersect: boolean;
  entry: boolean;
  visited: boolean;
  alpha: number;
}

function buildLinked(pts: Pt[]): GNode[] {
  const nodes: GNode[] = pts.map((p) => ({ p: [...p] as Pt, next: null as unknown as GNode, prev: null as unknown as GNode, neighbour: null, intersect: false, entry: false, visited: false, alpha: 0 }));
  nodes.forEach((n, i) => {
    n.next = nodes[(i + 1) % nodes.length];
    n.prev = nodes[(i - 1 + nodes.length) % nodes.length];
  });
  return nodes;
}

function insertAfter(node: GNode, x: GNode) {
  x.next = node.next;
  x.prev = node;
  node.next.prev = x;
  node.next = x;
}

/** Mark entry flags: walk the ring keeping the inside/outside status
 *  w.r.t. the other ring; each crossing toggles it. */
function markEntries(nodes: GNode[], other: Pt[]) {
  let inside = pointInRing(nodes[0].p, other);
  // Start walking from vertex 0; its status is `inside`. Traverse a
  // full loop: at each intersection node record the crossing, then
  // flip the status.
  let cur: GNode = nodes[0];
  const start = cur;
  do {
    if (cur.intersect) {
      cur.entry = !inside;
      inside = !inside;
    }
    cur = cur.next;
  } while (cur !== start);
}

/**
 * Union (A∪B) or difference (A−B) of two simple rings.
 * Both rings keep their input winding internally normalised to CCW
 * (positive signed area in sheet coords) so the traversal rules are
 * orientation-independent. Returns one or more result rings.
 */
export function booleanOp(aIn: Pt[], bIn: Pt[], op: "union" | "difference"): BooleanResult {
  const errA = validateRing(aIn);
  if (errA) return { ok: false, error: tNow("第一个面：{e}", { e: errA }) };
  const errB = validateRing(bIn);
  if (errB) return { ok: false, error: tNow("第二个面：{e}", { e: errB }) };
  if (ringsTouchDegenerate(aIn, bIn)) {
    return { ok: false, error: "两个面的边界有顶点落在对方边上、共用顶点或共线重叠，布尔运算会出错；请先微调节点位置再试" };
  }
  const a = signedArea(aIn) < 0 ? [...aIn].reverse() : aIn;
  const b = signedArea(bIn) < 0 ? [...bIn].reverse() : bIn;

  // Collect every proper edge crossing first, then insert the twin
  // nodes into both linked rings grouped by edge and sorted along
  // the edge — deterministic and easy to reason about.
  const A = buildLinked(a);
  const B = buildLinked(b);
  interface XHit {
    i: number;
    t: number;
    j: number;
    u: number;
    na: GNode;
    nb: GNode;
  }
  const hits: XHit[] = [];
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      const hit = segCross(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length]);
      if (!hit) continue;
      const na: GNode = { p: hit.pt, next: null as unknown as GNode, prev: null as unknown as GNode, neighbour: null, intersect: true, entry: false, visited: false, alpha: hit.t };
      const nb: GNode = { p: hit.pt, next: null as unknown as GNode, prev: null as unknown as GNode, neighbour: na, intersect: true, entry: false, visited: false, alpha: hit.u };
      na.neighbour = nb;
      hits.push({ i, t: hit.t, j, u: hit.u, na, nb });
    }
  }
  const crossings = hits.length;
  for (let i = 0; i < a.length; i++) {
    let slot = A[i];
    for (const h of hits.filter((x) => x.i === i).sort((x, y) => x.t - y.t)) {
      insertAfter(slot, h.na);
      slot = h.na;
    }
  }
  for (let j = 0; j < b.length; j++) {
    let slot = B[j];
    for (const h of hits.filter((x) => x.j === j).sort((x, y) => x.u - y.u)) {
      insertAfter(slot, h.nb);
      slot = h.nb;
    }
  }

  if (crossings === 0) {
    const aInB = pointInRing(a[0], b);
    const bInA = pointInRing(b[0], a);
    if (op === "union") {
      if (aInB) return { ok: true, rings: [b.map((p) => [...p] as Pt)] };
      if (bInA) return { ok: true, rings: [a.map((p) => [...p] as Pt)] };
      return { ok: true, rings: [a.map((p) => [...p] as Pt), b.map((p) => [...p] as Pt)] };
    }
    // difference A−B
    if (aInB) return { ok: true, rings: [] };
    if (bInA) return { ok: false, error: "第二个面完全在第一个面内部，相减会打出一个孔洞——本工具不支持带孔的面，请改用拆分形状的方式处理" };
    return { ok: true, rings: [a.map((p) => [...p] as Pt)] };
  }

  markEntries(A, b);
  markEntries(B, a);

  // Traversal. Union: always walk forward, starting from an A-node
  // that EXITS B (entry=false). Difference: forward on A, backward
  // on B, same start rule. Start candidates are the inserted
  // crossing nodes (the A array itself holds only original vertices).
  const results: Pt[][] = [];
  const aCrossings = hits.map((h) => h.na);
  const startNodes = aCrossings.filter((n) => !n.entry);
  const allStarts = startNodes.length ? startNodes : aCrossings;
  for (const s of allStarts) {
    if (s.visited) continue;
    const ring: Pt[] = [];
    let cur: GNode = s;
    let onA = true;
    let guard = 0;
    do {
      cur.visited = true;
      if (cur.neighbour) cur.neighbour.visited = true;
      ring.push(cur.p);
      // Advance along the current ring (direction: forward on A;
      // on B forward for union, backward for difference) until the
      // next intersection node.
      let n = onA || op === "union" ? cur.next : cur.prev;
      while (!n.intersect) {
        ring.push(n.p);
        n = onA || op === "union" ? n.next : n.prev;
        if (++guard > 10000) return { ok: false, error: "布尔运算内部遍历异常，已取消（形状过于复杂）" };
      }
      ring.push(n.p);
      n.visited = true;
      if (n.neighbour) n.neighbour.visited = true;
      cur = n.neighbour as GNode;
      onA = !onA;
      if (++guard > 10000) return { ok: false, error: "布尔运算内部遍历异常，已取消（形状过于复杂）" };
    } while (cur !== s);
    // Clean up: drop a duplicated closing point and require a real ring.
    const cleaned: Pt[] = [];
    for (const p of ring) {
      const last = cleaned[cleaned.length - 1];
      if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 1e-7) cleaned.push(p);
    }
    if (cleaned.length > 1) {
      const first = cleaned[0];
      const last = cleaned[cleaned.length - 1];
      if (Math.hypot(first[0] - last[0], first[1] - last[1]) <= 1e-7) cleaned.pop();
    }
    if (cleaned.length >= 3 && Math.abs(signedArea(cleaned)) > 1e-6) results.push(cleaned);
  }
  if (!results.length) return { ok: false, error: "布尔运算没有产生有效的面（结果退化），已取消" };
  for (const r of results) {
    if (ringSelfIntersects(r)) return { ok: false, error: "布尔运算结果自交，已取消（输入形状过于复杂）" };
  }
  return { ok: true, rings: results };
}

export function insertVertexAt(pts: Pt[], p: Pt, closed: boolean): { pts: Pt[]; idx: number } | null {
  if (pts.length < 2) return null;
  const segs = closed ? pts.length : pts.length - 1;
  let bestI = -1;
  let bestD = Infinity;
  let bestProj: Pt = p;
  for (let i = 0; i < segs; i++) {
    const r = distPtSeg(p, pts[i], pts[(i + 1) % pts.length]);
    if (r.d < bestD) {
      bestD = r.d;
      bestI = i;
      bestProj = r.proj;
    }
  }
  if (bestI < 0) return null;
  const out = [...pts];
  out.splice(bestI + 1, 0, bestProj);
  return { pts: out, idx: bestI + 1 };
}
