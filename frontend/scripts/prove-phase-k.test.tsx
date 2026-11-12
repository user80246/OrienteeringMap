// Phase K proofs (external-review follow-up, approved 2026-11-10):
// K0 paper-size persistence · K1 node editing + snapping + field-check
// status · K2 line surgery + multi-select · K3 polygon booleans,
// version snapshots, print preflight, declination. Each phase's
// section lands with the phase; the whole file runs at every gate.

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LayoutLayer } from "@/components/MapSheet";
import Inspector, { SelectionDock } from "@/components/editor/Inspector";
import SymbolPalette from "@/components/editor/SymbolPalette";
import { preflight } from "@/lib/preflight";
import { snapshotOf } from "@/lib/types";
import { diffLine, diffSummary } from "@/lib/versions";
import { parseMapFile, serializeMapFile } from "@/lib/fileIo";
import { booleanOp, chaikinPass, distPtSeg, insertVertexAt, joinLines, smoothLinePoints, snapPoint, splitLineAt } from "@/lib/geometry";
import type { Feature, MapDoc } from "@/lib/types";

const noop = () => {};

function mkDoc(features: Feature[], extra: Partial<MapDoc> = {}): MapDoc {
  return {
    id: "m1",
    owner_id: "u1",
    name: "K期测试图",
    description: "",
    scale: 4000,
    width: 1050,
    height: 1485,
    contour_interval: 5,
    has_base_image: false,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: {
      event_name: "",
      organizer: "",
      show_desc: true,
      sponsors: [],
      event_info: { show: true, meeting_point: "", start_interval: "", closing_time: "", safety: "" },
      title_pos: null,
      desc_pos: null,
      org_pos: null,
    },
    whiteout_strokes: [],
    base_image: null,
    features,
    controls: [],
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
    ...extra,
  };
}

const line: Feature = { id: "L1", symbol: "footpath", points: [[100, 100], [300, 100], [300, 300]], text: null };
const lake: Feature = {
  id: "A1",
  symbol: "lake",
  points: [[500, 500], [700, 500], [700, 700], [500, 700]],
  text: null,
  surveyed: true,
};

describe("K1 geometry: insert / snap primitives", () => {
  it("distPtSeg projects onto the segment and clamps at the ends", () => {
    const mid = distPtSeg([150, 130], [100, 100], [200, 100]);
    expect(mid.proj).toEqual([150, 100]);
    expect(mid.d).toBeCloseTo(30);
    const end = distPtSeg([260, 100], [100, 100], [200, 100]);
    expect(end.proj).toEqual([200, 100]);
    expect(end.t).toBe(1);
  });

  it("insertVertexAt lands on the nearest segment, in order", () => {
    const r = insertVertexAt(line.points, [200, 108], false);
    expect(r).not.toBeNull();
    expect(r!.idx).toBe(1);
    expect(r!.pts).toEqual([[100, 100], [200, 100], [300, 100], [300, 300]]);
    // Near the second segment it inserts there instead.
    const r2 = insertVertexAt(line.points, [292, 200], false);
    expect(r2!.idx).toBe(2);
    expect(r2!.pts[2]).toEqual([300, 200]);
  });

  it("insertVertexAt on a closed ring can use the closing segment", () => {
    const r = insertVertexAt(lake.points, [492, 600], true);
    expect(r).not.toBeNull();
    expect(r!.pts[r!.pts.length - 1]).toEqual([500, 600]);
    expect(r!.idx).toBe(4);
    expect(insertVertexAt([[0, 0]], [1, 1], false)).toBeNull();
  });

  it("snapPoint snaps to vertices first-class and to edges by projection", () => {
    const feats = [line, lake];
    // Beyond the corner, both adjoining segments clamp onto the
    // vertex itself -> vertex snap.
    expect(snapPoint([310, 90], feats, null, 20)?.target).toEqual([300, 100]);
    // Beside a straight edge, the projection is nearer than any
    // vertex -> edge snap.
    expect(snapPoint([306, 104], feats, null, 10)?.target).toEqual([300, 104]);
    // 5 units above the lake's top edge -> projection on the edge.
    expect(snapPoint([600, 495], feats, null, 10)?.target).toEqual([600, 500]);
    // Outside the threshold: no snap.
    expect(snapPoint([310, 90], feats, null, 10)).toBeNull();
    // The feature being edited is excluded (a node never snaps onto
    // its own line).
    expect(snapPoint([310, 90], feats, "L1", 20)).toBeNull();
  });
});

describe("K1 UI: nodes tool, snap toggle, surveyed wiring", () => {
  it("survey rail carries 节点编辑 + the snap toggle; course rail does not", () => {
    const survey = renderToStaticMarkup(<SymbolPalette tool="nodes" onTool={noop} variant="survey" snapOn onSnapChange={noop} />);
    expect(survey).toContain('data-testid="tool-nodes"');
    expect(survey).toContain("节点编辑");
    expect(survey).toContain('data-testid="snap-toggle"');
    expect(survey).toContain("对象吸附");
    const course = renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="course" />);
    expect(course).not.toContain('data-testid="tool-nodes"');
    expect(course).not.toContain('data-testid="snap-toggle"');
  });

  it("the editing dock shows the 已核勘 checkbox for a feature", () => {
    const doc = mkDoc([line, lake]);
    const html = renderToStaticMarkup(
      <SelectionDock doc={doc} selected={{ type: "feature", id: "L1" }} apply={noop} onSelect={noop} onDeleteSelected={noop} />,
    );
    expect(html).toContain('data-testid="feature-surveyed-checkbox"');
    expect(html).toContain("已核勘");
  });

  it("the survey overview counts checked features", () => {
    const doc = mkDoc([line, lake]);
    const html = renderToStaticMarkup(
      <Inspector
        doc={doc}
        station={2}
        selected={null}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        onMoveControl={noop}
        onUploadBase={noop} onReturnAlignBase={noop}
        onRemoveBase={noop}
        baseBusy={false}
        baseAdjust={false}
        onBaseAdjustChange={noop}
      />,
    );
    expect(html).toContain('data-testid="survey-surveyed-count"');
    expect(html).toContain("1 / 2");
    expect(html).toContain('data-testid="survey-feature-checked-A1"');
  });

  it("a feature's surveyed flag survives the save/open-file format", () => {
    const doc = mkDoc([line, lake]);
    const parsed = parseMapFile(serializeMapFile(doc));
    expect(parsed.update.features.find((f) => f.id === "A1")?.surveyed).toBe(true);
    expect(parsed.update.features.find((f) => f.id === "L1")?.surveyed).toBeUndefined();
    // K0 rides along: the file round trip carries the paper size too.
    expect(parsed.update.width).toBe(1050);
    expect(parsed.update.height).toBe(1485);
  });
});

const path2: Feature = { id: "L2", symbol: "footpath", points: [[300, 306], [300, 500], [520, 500]], text: null };
const contour: Feature = { id: "L3", symbol: "contour", points: [[80, 800], [300, 860], [560, 820], [820, 880]], text: null };

describe("K2 geometry: split / join / smooth", () => {
  it("splitLineAt shares the joint vertex and rejects endpoints", () => {
    const halves = splitLineAt(contour.points, 2);
    expect(halves).not.toBeNull();
    expect(halves![0]).toEqual([[80, 800], [300, 860], [560, 820]]);
    expect(halves![1]).toEqual([[560, 820], [820, 880]]);
    expect(splitLineAt(contour.points, 0)).toBeNull();
    expect(splitLineAt(contour.points, contour.points.length - 1)).toBeNull();
  });

  it("joinLines merges across orientations and refuses distant ends", () => {
    // a's end (300,300) ~ b's start (300,306): plain continuation,
    // the shared joint is kept once.
    const merged = joinLines(line.points, path2.points, 30);
    expect(merged).toEqual([[100, 100], [300, 100], [300, 300], [300, 500], [520, 500]]);
    // Reversed b (end-to-end pairing) merges the same way.
    const merged2 = joinLines(line.points, [...path2.points].reverse(), 30);
    expect(merged2).toEqual([[100, 100], [300, 100], [300, 300], [300, 500], [520, 500]]);
    // Start-to-start pairing reverses b.
    const merged3 = joinLines([[300, 306], [300, 100], [100, 100]], path2.points, 30);
    expect(merged3).toEqual([[520, 500], [300, 500], [300, 306], [300, 100], [100, 100]]);
    expect(joinLines(line.points, contour.points, 30)).toBeNull();
  });

  it("chaikin smoothing keeps endpoints and controls node growth", () => {
    const one = chaikinPass([[0, 0], [100, 0], [100, 100]]);
    expect(one[0]).toEqual([0, 0]);
    expect(one[one.length - 1]).toEqual([100, 100]);
    expect(one).toContainEqual([100, 25]); // 1/4 point of the second segment
    expect(one).toContainEqual([75, 0]); // 3/4 point of the first segment
    expect(one.length).toBe(6); // 3 -> 2n
    const smooth = smoothLinePoints(contour.points); // 4 pts -> 2 passes -> 16
    expect(smooth.length).toBe(16);
    expect(smooth[0]).toEqual([80, 800]);
    expect(smooth[smooth.length - 1]).toEqual([820, 880]);
    expect(smoothLinePoints([[0, 0], [10, 10]])).toEqual([[0, 0], [10, 10]]);
  });
});

describe("K2 UI: line ops in the dock, batch panel for multi-select", () => {
  it("a selected line offers 拆分 + 平滑； an area does not", () => {
    const doc = mkDoc([line, lake]);
    const lineHtml = renderToStaticMarkup(
      <SelectionDock doc={doc} selected={{ type: "feature", id: "L1" }} apply={noop} onSelect={noop} onDeleteSelected={noop} />,
    );
    expect(lineHtml).toContain('data-testid="line-ops"');
    expect(lineHtml).toContain('data-testid="feature-split-line"');
    expect(lineHtml).toContain('data-testid="feature-smooth-line"');
    const areaHtml = renderToStaticMarkup(
      <SelectionDock doc={doc} selected={{ type: "feature", id: "A1" }} apply={noop} onSelect={noop} onDeleteSelected={noop} />,
    );
    expect(areaHtml).not.toContain('data-testid="line-ops"');
  });

  it("the dock switches to the batch panel at >= 2 members", () => {
    const doc = mkDoc([line, path2, lake]);
    const html = renderToStaticMarkup(
      <SelectionDock
        doc={doc}
        selected={{ type: "feature", id: "L1" }}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        multiSel={new Set(["L1", "A1"])}
        onClearMulti={noop}
      />,
    );
    expect(html).toContain('data-testid="batch-panel"');
    expect(html).toContain("已选 2 个地物");
    expect(html).toContain('data-testid="batch-symbol-select"');
    expect(html).toContain('data-testid="batch-surveyed-on"');
    expect(html).toContain('data-testid="batch-delete"');
    // One line + one area: no join offer.
    expect(html).not.toContain('data-testid="batch-join-lines"');
  });

  it("exactly two lines in the set unlock 连接两线", () => {
    const doc = mkDoc([line, path2, lake]);
    const html = renderToStaticMarkup(
      <SelectionDock
        doc={doc}
        selected={{ type: "feature", id: "L2" }}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        multiSel={new Set(["L1", "L2"])}
        onClearMulti={noop}
      />,
    );
    expect(html).toContain('data-testid="batch-join-lines"');
    expect(html).toContain("连接两线");
  });
});

describe("K3 geometry: polygon booleans (Greiner-Hormann, simple rings)", () => {
  const sq = (x: number, y: number, s: number): [number, number][] => [
    [x, y],
    [x + s, y],
    [x + s, y + s],
    [x, y + s],
  ];
  const area = (ring: [number, number][]) => {
    let s2 = 0;
    ring.forEach(([x1, y1], i) => {
      const [x2, y2] = ring[(i + 1) % ring.length];
      s2 += x1 * y2 - x2 * y1;
    });
    return Math.abs(s2) / 2;
  };
  const A = sq(0, 0, 100);
  const B = sq(50, 50, 100);

  it("union of two overlapping squares: one ring, area = sum - overlap", () => {
    const r = booleanOp(A, B, "union");
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.rings.length).toBe(1);
    expect(area(r.rings[0] as [number, number][])).toBeCloseTo(17500, 6);
    expect(r.rings[0].length).toBe(8);
    expect(r.rings[0]).toContainEqual([100, 50]);
    expect(r.rings[0]).toContainEqual([50, 100]);
  });

  it("difference A-B keeps A's remainder with the notch vertices", () => {
    const r = booleanOp(A, B, "difference");
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.rings.length).toBe(1);
    expect(area(r.rings[0] as [number, number][])).toBeCloseTo(7500, 6);
    expect(r.rings[0].length).toBe(6);
    expect(r.rings[0]).toContainEqual([50, 50]);
  });

  it("input winding does not matter", () => {
    const r = booleanOp([...A].reverse(), [...B].reverse(), "union");
    expect(r.ok).toBe(true);
    if (r.ok) expect(area(r.rings[0] as [number, number][])).toBeCloseTo(17500, 6);
  });

  it("disjoint squares: union returns both, difference returns A untouched", () => {
    const C = sq(500, 500, 100);
    const u = booleanOp(A, C, "union");
    expect(u.ok && u.rings.length).toBe(2);
    const d = booleanOp(A, C, "difference");
    expect(d.ok).toBe(true);
    if (d.ok) {
      expect(d.rings.length).toBe(1);
      expect(area(d.rings[0] as [number, number][])).toBeCloseTo(10000, 6);
    }
  });

  it("containment: union takes the outer ring; A inside B differences to empty", () => {
    const inner = sq(25, 25, 50);
    const u = booleanOp(A, inner, "union");
    expect(u.ok).toBe(true);
    if (u.ok) {
      expect(u.rings.length).toBe(1);
      expect(area(u.rings[0] as [number, number][])).toBeCloseTo(10000, 6);
    }
    const d = booleanOp(inner, A, "difference");
    expect(d.ok).toBe(true);
    if (d.ok) expect(d.rings).toEqual([]);
  });

  it("difference that would punch a hole is rejected with a message", () => {
    const r = booleanOp(A, sq(25, 25, 50), "difference");
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error).toContain("孔洞");
  });

  it("a bar cutting A in two yields two difference rings", () => {
    const bar: [number, number][] = [
      [120, -50],
      [180, -50],
      [180, 150],
      [120, 150],
    ];
    const wide: [number, number][] = [
      [0, 0],
      [300, 0],
      [300, 100],
      [0, 100],
    ];
    const r = booleanOp(wide, bar, "difference");
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.rings.length).toBe(2);
    const total = r.rings.reduce((s, ring) => s + area(ring as [number, number][]), 0);
    expect(total).toBeCloseTo(24000, 6);
  });

  it("self-intersecting input is rejected, never silently mangled", () => {
    const bowtie: [number, number][] = [
      [0, 0],
      [100, 100],
      [100, 0],
      [0, 100],
    ];
    const r = booleanOp(bowtie, B, "union");
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error).toContain("自交");
  });

  it("a vertex resting exactly on the other's edge is rejected as degenerate", () => {
    const tri: [number, number][] = [
      [50, 0],
      [80, 40],
      [20, 40],
    ];
    const r = booleanOp(A, tri, "union");
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error).toContain("微调节点");
  });

  it("the batch panel offers booleans for exactly two areas only", () => {
    const lake2: Feature = {
      id: "A2",
      symbol: "lake",
      points: [[600, 600], [800, 600], [800, 800], [600, 800]],
      text: null,
    };
    const doc = mkDoc([lake, lake2, line]);
    const html = renderToStaticMarkup(
      <SelectionDock
        doc={doc}
        selected={{ type: "feature", id: "A1" }}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        multiSel={new Set(["A1", "A2"])}
        onClearMulti={noop}
      />,
    );
    expect(html).toContain('data-testid="batch-boolean"');
    expect(html).toContain('data-testid="batch-bool-union"');
    expect(html).toContain('data-testid="batch-bool-diff"');
    const mixed = renderToStaticMarkup(
      <SelectionDock
        doc={doc}
        selected={{ type: "feature", id: "A1" }}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        multiSel={new Set(["A1", "L1"])}
        onClearMulti={noop}
      />,
    );
    expect(mixed).not.toContain('data-testid="batch-boolean"');
  });
});

describe("K3 versions: snapshot diff summary", () => {
  it("counts added / removed / modified features and controls, with names", () => {
    const before = mkDoc([line, lake], {
      controls: [
        { id: "c1", kind: "control", x: 200, y: 200, code: 31, c: "", d: "湖", d_sym: "6.01", e: "", f: "", g: "", h: "" },
        { id: "c2", kind: "control", x: 400, y: 400, code: 32, c: "", d: "", e: "", f: "", g: "", h: "" },
      ],
    });
    const snap = snapshotOf(before);
    const after: MapDoc = {
      ...before,
      scale: 5000,
      features: [
        { ...line, points: [[100, 100], [320, 100], [300, 300]] }, // moved node = modified
        { id: "L9", symbol: "boulder", points: [[900, 900]], text: null }, // added; lake removed
      ],
      controls: [
        { id: "c1", kind: "control", x: 200, y: 200, code: 31, c: "", d: "湖", d_sym: "6.01", e: "", f: "", g: "", h: "" },
        { id: "c3", kind: "finish", x: 950, y: 1300, code: null, c: "", d: "", e: "", f: "", g: "", h: "" }, // added; c2 removed
      ],
    };
    const d = diffSummary(after, snap);
    expect(d.featuresAdded).toBe(1);
    expect(d.featuresRemoved).toBe(1);
    expect(d.featuresModified).toBe(1);
    expect(d.controlsAdded).toBe(1);
    expect(d.controlsRemoved).toBe(1);
    expect(d.controlsModified).toBe(0);
    expect(d.settingsChanged).toContain("比例尺");
    expect(d.changedNames.join(" ")).toContain("小径");
    expect(diffLine(d)).toContain("地物 +1 －1 改1");
    // Identical content diffs to zero.
    expect(diffSummary(before, snap).totalChanges).toBe(0);
    expect(diffLine(diffSummary(before, snap))).toBe("与当前内容相同");
  });
});

describe("K3 preflight: three tiers, hints only", () => {
  const goodControl = { id: "c1", kind: "control" as const, x: 200, y: 200, code: 31, c: "", d: "湖", d_sym: "6.01", e: "", f: "", g: "", h: "" };

  it("a complete map reaches 可正式出图", () => {
    const doc = mkDoc([{ ...line, surveyed: true }, lake], {
      controls: [
        { id: "s", kind: "start", x: 100, y: 1300, code: null, c: "", d: "", e: "", f: "", g: "", h: "" },
        goodControl,
        { id: "f", kind: "finish", x: 300, y: 1300, code: null, c: "", d: "", e: "", f: "", g: "", h: "" },
      ],
    });
    doc.layout.event_name = "城市定向赛";
    const r = preflight(doc);
    expect(r.level).toBe(2);
    expect(r.levelLabel).toBe("可正式出图");
    expect(r.items.every((i) => i.state === "ok")).toBe(true);
  });

  it("unsurveyed features / missing event name stay 有待完善 (warnings, not blocks)", () => {
    const doc = mkDoc([line, lake], { controls: [goodControl] });
    const r = preflight(doc);
    expect(r.level).toBe(1);
    expect(r.items.find((i) => i.key === "surveyed")?.label).toContain("未核勘地物 1 项");
    expect(r.items.find((i) => i.key === "event-name")?.state).toBe("warn");
  });

  it("duplicate codes and missing D drop to 草稿级", () => {
    const doc = mkDoc([lake], {
      controls: [
        goodControl,
        { ...goodControl, id: "c2", d: "", d_sym: null },
        { id: "c3", kind: "control", x: 1, y: 1, code: 12, c: "", d: "", e: "", f: "", g: "", h: "" },
      ],
    });
    const r = preflight(doc);
    expect(r.level).toBe(0);
    expect(r.items.find((i) => i.key === "codes")?.state).toBe("bad");
    expect(r.items.find((i) => i.key === "codes")?.label).toContain("代码重复");
    expect(r.items.find((i) => i.key === "desc-d")?.state).toBe("warn");
    const empty = preflight(mkDoc([]));
    expect(empty.level).toBe(0);
    expect(empty.items.find((i) => i.key === "codes")?.label).toContain("尚无检查点");
  });
});

describe("K3 declination: settings field + finished-sheet annotation", () => {
  it("the settings panel carries the 磁偏角 input with the no-rotation note", () => {
    const doc = mkDoc([line], { declination: 15 });
    const html = renderToStaticMarkup(
      <Inspector
        doc={doc}
        station={1}
        selected={null}
        apply={noop}
        onSelect={noop}
        onDeleteSelected={noop}
        onMoveControl={noop}
        onUploadBase={noop} onReturnAlignBase={noop}
        onRemoveBase={noop}
        baseBusy={false}
        baseAdjust={false}
        onBaseAdjustChange={noop}
      />,
    );
    expect(html).toContain('data-testid="map-declination-input"');
    expect(html).toContain("磁偏角");
    expect(html).toContain("不会按它旋转图形");
  });

  it("the finished sheet annotates 磁偏角 +15.0° only when set", () => {
    const base = mkDoc([line], {
      layout: {
        event_name: "城市定向赛",
        organizer: "市定向协会",
        show_desc: true,
        sponsors: [],
        event_info: { show: false, meeting_point: "", start_interval: "", closing_time: "", safety: "" },
        title_pos: null,
        desc_pos: null,
        org_pos: null,
      },
    });
    const withDec = renderToStaticMarkup(<LayoutLayer map={{ ...base, declination: 15 }} />);
    expect(withDec).toContain("磁偏角 +15.0°");
    const without = renderToStaticMarkup(<LayoutLayer map={{ ...base, declination: null }} />);
    expect(without).not.toContain("磁偏角");
    const negative = renderToStaticMarkup(<LayoutLayer map={{ ...base, declination: -3.5 }} />);
    expect(negative).toContain("磁偏角 -3.5°");
  });

  it("declination rides the save/open-file format", () => {
    const doc = mkDoc([line], { declination: -3.5 });
    const parsed = parseMapFile(serializeMapFile(doc));
    expect(parsed.create.declination).toBe(-3.5);
    expect(parsed.update.declination).toBe(-3.5);
    expect(() => parseMapFile(serializeMapFile(doc).replace('"declination": -3.5', '"declination": 999'))).toThrow("磁偏角超出范围");
  });
});


