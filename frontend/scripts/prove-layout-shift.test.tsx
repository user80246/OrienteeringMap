// Proofs for the 2026-11-10 layout shift (Lijian's on-device
// annotation): the selection editor moves from the right column to
// the bottom of the LEFT column at stations 2–3, so the right column
// keeps what it now owns — the survey overview (station 2) and the
// compact description sheet (station 3) — permanently, and the sheet
// updates live while editing.
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-layout-shift.test.tsx

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import DescriptionSheet from "../src/components/DescriptionSheet.tsx";
import Inspector, { SelectionDock } from "../src/components/editor/Inspector.tsx";
import SymbolPalette from "../src/components/editor/SymbolPalette.tsx";
import { controlNumbers } from "../src/lib/course.ts";
import { SAMPLE_MAP } from "../src/lib/sample.ts";
import { DEFAULT_LAYOUT, type Control, type MapDoc } from "../src/lib/types.ts";

const noop = () => {};

function docWith(patch: Partial<MapDoc>): MapDoc {
  return {
    id: "proof-shift",
    name: SAMPLE_MAP.name,
    description: "",
    scale: SAMPLE_MAP.scale,
    width: SAMPLE_MAP.width,
    height: SAMPLE_MAP.height,
    contour_interval: 5,
    base_image: null,
    base_opacity: 0.6,
    base_visible: true,
    base_transform: { dx: 0, dy: 0, scale: 1 },
    layout: DEFAULT_LAYOUT,
    whiteout_strokes: [],
    features: SAMPLE_MAP.features,
    controls: SAMPLE_MAP.controls,
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
    ...patch,
  } as MapDoc;
}

const inspector = (doc: MapDoc, station: 1 | 2 | 3, selected: { type: "feature" | "control"; id: string } | null) =>
  renderToStaticMarkup(
    <Inspector doc={doc} station={station} selected={selected} apply={noop} onSelect={noop} onDeleteSelected={noop} onMoveControl={noop} onUploadBase={noop} onReturnAlignBase={noop} onRemoveBase={noop} baseBusy={false} baseAdjust={false} onBaseAdjustChange={noop} />,
  );
const dock = (doc: MapDoc, selected: { type: "feature" | "control"; id: string } | null) =>
  renderToStaticMarkup(<SelectionDock doc={doc} selected={selected} apply={noop} onSelect={noop} onDeleteSelected={noop} />);

const selControl = SAMPLE_MAP.controls.find((c) => c.kind === "control")!;
const selCtlSel = { type: "control" as const, id: selControl.id };
const selFeature = SAMPLE_MAP.features[0];
const selFeatSel = { type: "feature" as const, id: selFeature.id };

describe("layout shift — station 3 (course design)", () => {
  it("selected control: editor docks at the left column bottom; the sheet stays in the right column", () => {
    const doc = docWith({});
    const d = dock(doc, selCtlSel);
    expect(d).toContain('data-testid="selection-dock"');
    expect(d).toContain('data-testid="control-inspector"');
    // All editing fields came along, incl. the Phase G symbol pickers.
    for (const id of ["control-code-input", "control-desc-c", "control-desc-d", "control-desc-e", "control-desc-f", "control-desc-g", "control-desc-h", "delete-selected-button"]) {
      expect(d, id).toContain(`data-testid="${id}"`);
    }
    // Left column composition: rail above, dock below (Editor's order).
    const column =
      renderToStaticMarkup(<SymbolPalette tool="select" onTool={noop} variant="course" />) + d;
    expect(column.indexOf('data-testid="symbol-palette"')).toBeLessThan(column.indexOf('data-testid="selection-dock"'));

    const insp = inspector(doc, 3, selCtlSel);
    expect(insp).toContain('data-testid="desc-panel"');
    expect(insp).toContain('data-testid="control-desc-table"');
    expect(insp).not.toContain('data-testid="control-inspector"');
  });

  it("editing D re-renders the sheet cell from the same state (no stale table)", () => {
    const target = SAMPLE_MAP.controls.find((c) => c.code === 33)!;
    const num = controlNumbers(SAMPLE_MAP.controls)[target.id];
    const rowOf = (controls: Control[]) => {
      const html = renderToStaticMarkup(<DescriptionSheet name="x" scale={5000} controls={controls} compact />);
      const start = html.indexOf(`data-testid="desc-row-${num}"`);
      expect(start, "row exists").toBeGreaterThan(-1);
      const rest = html.slice(start);
      const next = rest.indexOf('data-testid="desc-row-', 10);
      return next === -1 ? rest : rest.slice(0, next);
    };
    // Before: D = 巨石 -> pictorial symbol 2.4 in the row's D cell.
    expect(rowOf(SAMPLE_MAP.controls)).toContain('data-testid="iof-symbol-2.4"');
    // After the dock edit (vocab text + explicit symbol id, the
    // Phase G write-back pair): D = 壕沟 / 2.10 — the same render
    // now shows 2.10 and no longer shows 2.4 in that row.
    const edited = SAMPLE_MAP.controls.map((c) => (c.id === target.id ? { ...c, d: "壕沟", d_sym: "2.10" } : c));
    const after = rowOf(edited);
    expect(after).toContain('data-testid="iof-symbol-2.10"');
    expect(after).not.toContain('data-testid="iof-symbol-2.4"');
  });
});

describe("layout shift — station 2 (survey)", () => {
  it("selected feature: overview stays in the right column; the editor is in the dock", () => {
    const doc = docWith({});
    const insp = inspector(doc, 2, selFeatSel);
    expect(insp).toContain('data-testid="survey-panel"');
    expect(insp).toContain("全部地物");
    expect(insp).not.toContain('data-testid="feature-inspector"');
    const d = dock(doc, selFeatSel);
    expect(d).toContain('data-testid="feature-inspector"');
    expect(d).toContain('data-testid="feature-symbol-select"');
  });

  it("no (or stale) selection: the dock collapses to the one-line hint", () => {
    const doc = docWith({});
    const empty = dock(doc, null);
    expect(empty).toContain('data-testid="selection-dock-hint"');
    expect(empty).not.toContain('data-testid="feature-inspector"');
    expect(empty).not.toContain('data-testid="control-inspector"');
    const stale = dock(doc, { type: "feature", id: "no-such-id" });
    expect(stale).toContain('data-testid="selection-dock-hint"');
  });
});

describe("layout shift — station 1 unchanged", () => {
  it("selection editing still lives in the right Inspector at station 1", () => {
    const insp = inspector(docWith({}), 1, selCtlSel);
    expect(insp).toContain('data-testid="control-inspector"');
    expect(insp).toContain('data-testid="inspector-back-button"');
  });
});
