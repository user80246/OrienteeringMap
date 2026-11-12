import { useRef, useState } from "react";
import { ArrowLeft, Crosshair, ImagePlus, Loader2, Merge, Move, RotateCcw, Scissors, Trash2, Waves } from "lucide-react";
import { toast } from "sonner";
import DescriptionSheet from "@/components/DescriptionSheet";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { controlNumbers, courseLengthMeters, formatDistance, U_PER_MM } from "@/lib/course";
import { booleanOp, joinLines, smoothLinePoints, splitLineAt } from "@/lib/geometry";
import { PAPERS, SCALES, SURVEY_GROUPS, SYMBOLS, SYMBOL_BY_CODE } from "@/lib/symbols";
import type { Station } from "./StationStepper";
import DescSymbolField from "./DescSymbolField";
import { resizePaper, rescaleMapBody } from "@/lib/sheetOps";
import { baseNaturalOf, IDENTITY_BASE_TRANSFORM, type Control, type Feature, type MapDoc, type Pt } from "@/lib/types";

export type Sel = { type: "feature" | "control"; id: string };
type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

const KIND_LABEL = { start: "起点", control: "检查点", finish: "终点" } as const;

interface Props {
  doc: MapDoc;
  station: Station;
  selected: Sel | null;
  apply: Apply;
  onSelect: (s: Sel | null) => void;
  onDeleteSelected: () => void;
  onMoveControl: (id: string, dir: -1 | 1) => void;
  onUploadBase: (f: File) => void;
  /** Local v1.4: import an OOM-refined export and auto-align it onto
   *  the current underlay's placement (see lib/basePlacement.ts). */
  onReturnAlignBase: (f: File) => void;
  onRemoveBase: () => void;
  baseBusy: boolean;
  baseAdjust: boolean;
  onBaseAdjustChange: (v: boolean) => void;
  /** Local v1.6: station-1 base mode. "generate" shows the in-editor
   *  generation panel (rendered by the Editor, which owns the job
   *  state) instead of the upload panel. Optional so existing callers
   *  and proofs keep the pre-v1.6 upload-only panel. */
  baseMode?: "generate" | "upload";
  onBaseModeChange?: (m: "generate" | "upload") => void;
  genAvailable?: boolean;
  genPanel?: React.ReactNode;
  /** Local v1.7: the field-photo panel （现场照片修图）, rendered by
   *  the Editor (which owns the photo selection + canvas markers)
   *  under the station-2 survey overview. Optional and only passed
   *  in local mode — absent means the pre-v1.7 panel exactly. */
  photoPanel?: React.ReactNode;
}

/**
 * Right-hand panel (Phase H; layout shift 2026-11-10). The pipeline
 * station decides what the panel shows — the old free-floating
 * 属性/底图/说明表 tabs are gone:
 *   station 1 制作地图 → base-map (upload / opacity / calibration) +
 *     map settings (scale / paper / contour interval); a selection
 *     still swaps in its editing panels here;
 *   station 2 实勘修图 → the survey overview, permanently;
 *   station 3 线路设计 → the compact pictorial description sheet,
 *     permanently.
 * At stations 2–3 the selection's editing panels (SelectionEditor)
 * live in SelectionDock at the bottom of the LEFT column instead, so
 * the overview / the sheet stay on screen while editing — and the
 * sheet re-renders from the same state on every field change.
 * Station 4 has its own panel (LayoutPanel). The panel is deliberately
 * narrow (~228px) and dense: the map canvas gets the space.
 */
type SelectionEditorProps = {
  doc: MapDoc;
  selected: Sel | null;
  apply: Apply;
  onDeleteSelected: () => void;
};

/**
 * The selected feature's / control's editing panels (symbol swap, text,
 * the Phase G description symbol pickers, code + dimension, delete).
 * One implementation, two homes: at station 1 it still sits in the
 * right Inspector; at stations 2–3 it renders inside SelectionDock at
 * the bottom of the left column (Lijian, 2026-11-10: the right column
 * belongs to the survey overview / the description sheet, which must
 * stay visible — and keep updating — while editing).
 */
function SelectionEditor({ doc, selected, apply, onDeleteSelected }: SelectionEditorProps) {
  const feature = selected?.type === "feature" ? doc.features.find((f) => f.id === selected.id) : undefined;
  const control = selected?.type === "control" ? doc.controls.find((c) => c.id === selected.id) : undefined;
  // Line surgery (Phase K2): which interior node the 拆分 button
  // splits at (1-based display, clamped to the interior range).
  const [splitAt, setSplitAt] = useState(2);

  if (feature) {
    return (
    <div className="space-y-3" data-testid="feature-inspector">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">ISOM {SYMBOL_BY_CODE[feature.symbol]?.isom}</p>
        <h3 className="font-heading text-base font-semibold">{SYMBOL_BY_CODE[feature.symbol]?.name ?? feature.symbol}</h3>
        <p className="text-xs text-slate-500">{feature.points.length} 个节点 · 拖动白色节点可调整形状</p>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">更换符号</Label>
        <Select
          value={feature.symbol}
          onValueChange={(v) =>
            apply((d) => ({ ...d, features: d.features.map((f) => (f.id === feature.id ? { ...f, symbol: v } : f)) }))
          }
        >
          <SelectTrigger className="w-full" data-testid="feature-symbol-select">
            <SelectValue>{(v) => SYMBOL_BY_CODE[v as string]?.name}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {SYMBOLS.filter((s) => s.kind === SYMBOL_BY_CODE[feature.symbol]?.kind).map((s) => (
              <SelectItem key={s.code} value={s.code}>
                {s.isom} {s.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <Checkbox
          checked={feature.surveyed === true}
          onCheckedChange={(v) =>
            apply((d) => ({ ...d, features: d.features.map((f) => (f.id === feature.id ? { ...f, surveyed: !!v } : f)) }))
          }
          data-testid="feature-surveyed-checkbox"
        />
        已核勘<span className="text-xs text-slate-400">（已在实地核对无误）</span>
      </label>
      {SYMBOL_BY_CODE[feature.symbol]?.kind === "line" && feature.points.length >= 3 && (
        <div className="space-y-1.5 rounded-md bg-slate-50 p-2" data-testid="line-ops">
          <p className="text-xs font-medium text-slate-500">线编辑（拆分 / 平滑）</p>
          <div className="flex items-center gap-1.5 text-xs text-slate-600">
            <span>在第</span>
            <Input
              type="number"
              className="h-7 w-14 px-1.5 text-xs"
              min={2}
              max={feature.points.length - 1}
              value={Math.min(Math.max(2, splitAt), feature.points.length - 1)}
              onChange={(e) => setSplitAt(Number(e.target.value))}
              data-testid="feature-split-index"
            />
            <span>个节点处</span>
            <Button
              size="sm"
              variant="outline"
              className="ml-auto h-7 gap-1 px-2 text-xs"
              data-testid="feature-split-line"
              onClick={() => {
                const idx = Math.min(Math.max(2, splitAt), feature.points.length - 1) - 1;
                const halves = splitLineAt(feature.points, idx);
                if (!halves) return;
                const second: Feature = { ...feature, id: crypto.randomUUID(), points: halves[1] };
                apply((d) => ({
                  ...d,
                  features: d.features.flatMap((f) => (f.id === feature.id ? [{ ...f, points: halves[0] }, second] : [f])),
                }));
                toast(`已拆为两条线（${halves[0].length} + ${halves[1].length} 个节点）`);
              }}
            >
              <Scissors className="size-3.5" /> 拆分
            </Button>
          </div>
          <Button
            size="sm"
            variant="outline"
            className="h-7 gap-1 px-2 text-xs"
            data-testid="feature-smooth-line"
            onClick={() => {
              const smoothed = smoothLinePoints(feature.points).map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10] as Pt);
              apply((d) => ({ ...d, features: d.features.map((f) => (f.id === feature.id ? { ...f, points: smoothed } : f)) }));
              toast(`已平滑（${feature.points.length} → ${smoothed.length} 个节点）`);
            }}
          >
            <Waves className="size-3.5" /> 一键平滑曲线
          </Button>
        </div>
      )}
      {SYMBOL_BY_CODE[feature.symbol]?.kind === "text" && (
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">注记文字</Label>
          <Input
            value={feature.text ?? ""}
            maxLength={40}
            data-testid="feature-text-input"
            onChange={(e) =>
              apply(
                (d) => ({ ...d, features: d.features.map((f) => (f.id === feature.id ? { ...f, text: e.target.value } : f)) }),
                false,
              )
            }
          />
        </div>
      )}
      <Button variant="destructive" className="w-full" onClick={onDeleteSelected} data-testid="delete-selected-button">
        <Trash2 className="size-4" /> 删除（Delete）
      </Button>
    </div>
    );
  }
  if (control) {
    const nums = controlNumbers(doc.controls);
    const setControl = (patch: Partial<Control>) =>
      apply((d) => ({ ...d, controls: d.controls.map((c) => (c.id === control.id ? { ...c, ...patch } : c)) }));
    return (
    <div className="space-y-3" data-testid="control-inspector">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-[#BE185D] uppercase">Course</p>
        <h3 className="font-heading text-base font-semibold">
          {KIND_LABEL[control.kind]}
          {control.kind === "control" && ` ${nums[control.id]}`}
        </h3>
      </div>
      {control.kind === "control" && (
        <>
          <div className="space-y-1">
            <Label className="text-xs text-slate-500">检查点编号（B 列）</Label>
            <Input
              type="number"
              min={31}
              max={999}
              value={control.code ?? ""}
              data-testid="control-code-input"
              onChange={(e) => setControl({ code: e.target.value === "" ? null : Number(e.target.value) })}
            />
          </div>
          <div className="space-y-2.5">
            <DescSymbolField label="C 哪一个" col="c" control={control} onChange={setControl} testId="control-desc-c" />
            <DescSymbolField label="D 特征物" col="d" control={control} onChange={setControl} testId="control-desc-d" />
            <DescSymbolField label="E 外形" col="e" control={control} onChange={setControl} testId="control-desc-e" />
            <div className="space-y-1">
              <Label className="text-xs text-slate-500">F 尺寸</Label>
              <Input value={control.f} maxLength={12} placeholder="如 2m" className="h-7" data-testid="control-desc-f" onChange={(e) => setControl({ f: e.target.value })} />
            </div>
            <DescSymbolField label="G 位置" col="g" control={control} onChange={setControl} testId="control-desc-g" />
            <DescSymbolField label="H 其他" col="h" control={control} onChange={setControl} testId="control-desc-h" />
          </div>
        </>
      )}
      <Button variant="destructive" className="w-full" onClick={onDeleteSelected} data-testid="delete-selected-button">
        <Trash2 className="size-4" /> 删除（Delete）
      </Button>
    </div>
    );
  }
  return null;
}

type SelectionDockProps = {
  doc: MapDoc;
  selected: Sel | null;
  apply: Apply;
  onSelect: (s: Sel | null) => void;
  onDeleteSelected: () => void;
  /** Multi-selection (Phase K2, optional): live member ids. With
   *  >= 2 members present in the document the dock switches to the
   *  batch panel; the set itself is UI state and never persisted. */
  multiSel?: Set<string>;
  onClearMulti?: () => void;
};

/**
 * Batch panel (Phase K2): shown in the dock while >= 2 features are
 * multi-selected. Symbol changes apply only within the same symbol
 * kind (a 2-point line must never become an area symbol); skipped
 * members are reported, never silently half-applied. With exactly
 * two lines selected, 连接 merges them when an endpoint pair is
 * close (joinLines, 30 units tolerance).
 */
function BatchPanel({
  members,
  primaryId,
  apply,
  onSelect,
  onClearMulti,
}: {
  members: Feature[];
  /** The primary (last-clicked) selection — boolean 相减 takes it
   *  as the minuend A in A−B. */
  primaryId?: string | null;
  apply: Apply;
  onSelect: (s: Sel | null) => void;
  onClearMulti?: () => void;
}) {
  const [target, setTarget] = useState("");
  const ids = new Set(members.map((f) => f.id));
  const targetDef = target ? SYMBOL_BY_CODE[target] : undefined;
  const applicable = targetDef ? members.filter((f) => SYMBOL_BY_CODE[f.symbol]?.kind === targetDef.kind) : [];
  const twoLines = members.length === 2 && members.every((f) => SYMBOL_BY_CODE[f.symbol]?.kind === "line");
  const twoAreas = members.length === 2 && members.every((f) => SYMBOL_BY_CODE[f.symbol]?.kind === "area");
  const boolA = twoAreas ? (members.find((f) => f.id === primaryId) ?? members[0]) : undefined;
  const boolB = twoAreas && boolA ? members.find((f) => f.id !== boolA.id) : undefined;

  /** Run a boolean op and replace both inputs with the result
   *  ring(s) — new features carrying A's symbol and check status,
   *  inserted at A's place in the drawing order. */
  const runBoolean = (op: "union" | "difference") => {
    if (!boolA || !boolB) return;
    const r = booleanOp(boolA.points, boolB.points, op);
    if (!r.ok) {
      toast(r.error);
      return;
    }
    const made: Feature[] = r.rings.map((ring) => ({
      id: crypto.randomUUID(),
      symbol: boolA.symbol,
      points: ring.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10] as Pt),
      text: null,
      surveyed: boolA.surveyed === true && boolB.surveyed === true,
    }));
    apply((d) => {
      const at = d.features.findIndex((f) => f.id === boolA.id);
      const rest = d.features.filter((f) => f.id !== boolA.id && f.id !== boolB.id);
      const out = [...rest];
      out.splice(Math.max(0, Math.min(at, rest.length)), 0, ...made);
      return { ...d, features: out };
    });
    onClearMulti?.();
    if (made.length) onSelect({ type: "feature", id: made[0].id });
    else onSelect(null);
    toast(
      op === "union"
        ? `已合并为 ${made.length} 个面`
        : made.length
          ? `相减完成，剩余 ${made.length} 个面`
          : "相减后无剩余，两个面已移除",
    );
  };

  const finish = () => {
    onClearMulti?.();
    onSelect(null);
  };

  return (
    <div className="space-y-3" data-testid="batch-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Multi-select</p>
        <h3 className="font-heading text-base font-semibold" data-testid="batch-count">
          已选 {members.length} 个地物
        </h3>
        <p className="text-xs text-slate-500">Shift+点选增减 · Shift+拖动框选</p>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">批量更换符号（仅同类地物）</Label>
        <div className="flex gap-1.5">
          <Select value={target} onValueChange={setTarget}>
            <SelectTrigger className="w-full" data-testid="batch-symbol-select">
              <SelectValue placeholder="选择新符号">{(v) => SYMBOL_BY_CODE[v as string]?.name ?? "选择新符号"}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {SYMBOLS.map((s) => (
                <SelectItem key={s.code} value={s.code}>
                  {s.isom} {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            size="sm"
            disabled={!targetDef || applicable.length === 0}
            data-testid="batch-symbol-apply"
            onClick={() => {
              apply((d) => ({
                ...d,
                features: d.features.map((f) => (ids.has(f.id) && SYMBOL_BY_CODE[f.symbol]?.kind === targetDef!.kind ? { ...f, symbol: target } : f)),
              }));
              toast(
                applicable.length === members.length
                  ? `已更换 ${applicable.length} 个地物的符号`
                  : `已更换 ${applicable.length} 个（另 ${members.length - applicable.length} 个类别不同，已跳过）`,
              );
            }}
          >
            应用
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Button
          size="sm"
          variant="outline"
          data-testid="batch-surveyed-on"
          onClick={() => apply((d) => ({ ...d, features: d.features.map((f) => (ids.has(f.id) ? { ...f, surveyed: true } : f)) }))}
        >
          设为已核勘
        </Button>
        <Button
          size="sm"
          variant="outline"
          data-testid="batch-surveyed-off"
          onClick={() => apply((d) => ({ ...d, features: d.features.map((f) => (ids.has(f.id) ? { ...f, surveyed: false } : f)) }))}
        >
          设为未核勘
        </Button>
        {twoLines && (
          <Button
            size="sm"
            variant="outline"
            data-testid="batch-join-lines"
            onClick={() => {
              const [a, b] = members;
              const merged = joinLines(a.points, b.points, 30);
              if (!merged) {
                toast("两条线的端点相距太远，无法连接（先拖近端点再试）");
                return;
              }
              const pts = merged.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10] as Pt);
              apply((d) => ({
                ...d,
                features: d.features
                  .filter((f) => f.id !== b.id)
                  .map((f) => (f.id === a.id ? { ...f, points: pts, surveyed: a.surveyed === true && b.surveyed === true } : f)),
              }));
              onClearMulti?.();
              onSelect({ type: "feature", id: a.id });
              toast(`已连接为一条线（${pts.length} 个节点）`);
            }}
          >
            <Merge className="size-3.5" /> 连接两线
          </Button>
        )}
      </div>
      {twoAreas && boolA && boolB && (
        <div className="space-y-1 rounded-md bg-slate-50 p-2" data-testid="batch-boolean">
          <p className="text-xs font-medium text-slate-500">
            面布尔（{SYMBOL_BY_CODE[boolA.symbol]?.name} 为主体 A，{SYMBOL_BY_CODE[boolB.symbol]?.name} 为 B）
          </p>
          <div className="flex gap-1.5">
            <Button size="sm" variant="outline" data-testid="batch-bool-union" onClick={() => runBoolean("union")}>
              合并 A∪B
            </Button>
            <Button size="sm" variant="outline" data-testid="batch-bool-diff" onClick={() => runBoolean("difference")}>
              相减 A−B
            </Button>
          </div>
          <p className="text-[11px] leading-snug text-slate-400">仅支持无自交、无孔的简单面；边界相切/共线会被拒绝并提示。</p>
        </div>
      )}
      <div className="flex gap-1.5">
        <Button
          size="sm"
          variant="destructive"
          data-testid="batch-delete"
          onClick={() => {
            apply((d) => ({ ...d, features: d.features.filter((f) => !ids.has(f.id)) }));
            finish();
          }}
        >
          <Trash2 className="size-3.5" /> 删除所选 {members.length} 个
        </Button>
        <Button size="sm" variant="ghost" data-testid="batch-clear" onClick={finish}>
          清除选择
        </Button>
      </div>
    </div>
  );
}

/**
 * Bottom section of the left column at stations 2–3 (layout shift,
 * 2026-11-10): the selection editor docks here, under the tool /
 * symbol rail, in its own scroll area capped at 55% of the column
 * height. With nothing selected it collapses to a one-line hint and
 * leaves the height to the rail.
 */
export function SelectionDock({ doc, selected, apply, onSelect, onDeleteSelected, multiSel, onClearMulti }: SelectionDockProps) {
  const members = multiSel ? doc.features.filter((f) => multiSel.has(f.id)) : [];
  const resolved = selected
    ? selected.type === "feature"
      ? doc.features.some((f) => f.id === selected.id)
      : doc.controls.some((c) => c.id === selected.id)
    : false;
  return (
    <section className="flex max-h-[55%] w-56 shrink-0 flex-col border-t border-slate-200 bg-white" data-testid="selection-dock">
      {members.length >= 2 ? (
        <div className="min-h-0 overflow-y-auto p-3">
          <BatchPanel
            members={members}
            primaryId={selected?.type === "feature" ? selected.id : null}
            apply={apply}
            onSelect={onSelect}
            onClearMulti={onClearMulti}
          />
        </div>
      ) : resolved ? (
        <div className="min-h-0 overflow-y-auto p-3">
          <div className="space-y-3">
            <Button variant="ghost" size="sm" className="-ml-2 text-slate-500" onClick={() => onSelect(null)} data-testid="inspector-back-button">
              <ArrowLeft className="size-4" /> 返回
            </Button>
            <SelectionEditor doc={doc} selected={selected} apply={apply} onDeleteSelected={onDeleteSelected} />
          </div>
        </div>
      ) : (
        <p className="px-3 py-2 text-[11px] leading-snug text-slate-400" data-testid="selection-dock-hint">
          在图上点选地物或检查点，在这里修改它的符号与说明
        </p>
      )}
    </section>
  );
}

export default function Inspector({
  doc,
  station,
  selected,
  apply,
  onSelect,
  onDeleteSelected,
  onMoveControl,
  onUploadBase,
  onReturnAlignBase,
  onRemoveBase,
  baseBusy,
  baseAdjust,
  onBaseAdjustChange,
  baseMode = "upload",
  onBaseModeChange,
  genAvailable = false,
  genPanel,
  photoPanel,
}: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const returnFileRef = useRef<HTMLInputElement>(null);
  // Only the control is needed here (description-sheet row highlight);
  // the selection's editing panels live in SelectionEditor below.
  const control = selected?.type === "control" ? doc.controls.find((c) => c.id === selected.id) : undefined;
  // Defensive: docs served by an older backend may lack base_transform.
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;
  const paperKey = PAPERS.find((p) => p.width === doc.width && p.height === doc.height)?.key ?? "custom";

  const backBtn = (
    <Button variant="ghost" size="sm" className="-ml-2 text-slate-500" onClick={() => onSelect(null)} data-testid="inspector-back-button">
      <ArrowLeft className="size-4" /> 返回
    </Button>
  );

  const settingsPanel = (
    <div className="space-y-3" data-testid="map-settings">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Map settings</p>
        <h3 className="font-heading text-base font-semibold">地图设置</h3>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">比例尺</Label>
        <Select value={String(doc.scale)} onValueChange={(v) => apply((d) => rescaleMapBody(d, Number(v), baseNaturalOf(d)))}>
          <SelectTrigger className="w-full" data-testid="map-scale-select">
            <SelectValue>{(v) => `1:${Number(v).toLocaleString()}`}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {Array.from(new Set([...SCALES, doc.scale])).sort((a, b) => a - b).map((s) => (
              <SelectItem key={s} value={String(s)}>
                1:{s.toLocaleString()}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">纸张</Label>
        <Select
          value={paperKey}
          onValueChange={(v) => {
            const p = PAPERS.find((pp) => pp.key === v);
            if (p) apply((d) => resizePaper(d, p.width, p.height, baseNaturalOf(d)));
          }}
        >
          <SelectTrigger className="w-full" data-testid="map-paper-select">
            <SelectValue>{(v) => PAPERS.find((p) => p.key === v)?.name ?? "自定义尺寸"}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {PAPERS.map((p) => (
              <SelectItem key={p.key} value={p.key}>
                {p.name}
              </SelectItem>
            ))}
            {paperKey === "custom" && (
              <SelectItem value="custom" disabled>
                自定义尺寸
              </SelectItem>
            )}
          </SelectContent>
        </Select>
        <p className="text-[11px] leading-snug text-slate-400">改纸张只改纸面大小，已画地物位置不变，超出部分会被裁剪。</p>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">等高距（米）</Label>
        <Input
          type="number"
          min={0.5}
          max={50}
          step={0.5}
          value={doc.contour_interval}
          data-testid="map-contour-input"
          onChange={(e) => {
            const v = Number(e.target.value);
            if (v > 0 && v <= 50) apply((d) => ({ ...d, contour_interval: v }), false);
          }}
        />
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">磁偏角（°，东偏为正）</Label>
        <Input
          type="number"
          min={-180}
          max={180}
          step={0.1}
          value={doc.declination ?? ""}
          placeholder="未填（如温哥华约 +15）"
          data-testid="map-declination-input"
          onChange={(e) => {
            const raw = e.target.value.trim();
            if (raw === "") {
              apply((d) => ({ ...d, declination: null }), false);
              return;
            }
            const v = Number(raw);
            if (Number.isFinite(v) && v >= -180 && v <= 180) apply((d) => ({ ...d, declination: v }), false);
          }}
        />
        <p className="text-[11px] leading-snug text-slate-400">仅作记录并注记在成品图上；本编辑器无地理参考，不会按它旋转图形。</p>
      </div>
      <div className="space-y-1">
        <Label className="text-xs text-slate-500">备注</Label>
        <Textarea
          value={doc.description}
          rows={3}
          data-testid="map-description-input"
          onChange={(e) => apply((d) => ({ ...d, description: e.target.value }), false)}
        />
      </div>
      <dl className="grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-3 text-xs">
        <div>
          <dt className="text-slate-500">地物</dt>
          <dd className="font-heading text-xl font-bold" data-testid="map-feature-count">{doc.features.length}</dd>
        </div>
        <div>
          <dt className="text-slate-500">路线长度</dt>
          <dd className="font-heading text-xl font-bold" data-testid="map-course-length">{formatDistance(courseLengthMeters(doc.controls, doc.scale))}</dd>
        </div>
      </dl>
    </div>
  );

  // v1.12: the base-opacity slider used to live ONLY inside the
  // upload-mode base panel, so with a generated base (or at the
  // survey station) it was unreachable — Lijian asked where it had
  // gone. One shared block, rendered by the base panel, the survey
  // panel and the generate panel whenever a base image exists.
  const baseOpacityBlock = doc.base_image ? (
    <div className="space-y-2" data-testid="base-opacity-block">
      <div className="flex items-center justify-between text-xs">
        <Label className="text-slate-500">底图透明度</Label>
        <span className="font-mono" data-testid="base-image-opacity-value">{Math.round(doc.base_opacity * 100)}%</span>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={Math.round(doc.base_opacity * 100)}
        onChange={(e) => apply((d) => ({ ...d, base_opacity: Number(e.target.value) / 100 }), false)}
        className="w-full accent-[#BE185D]"
        data-testid="base-image-opacity-slider"
      />
    </div>
  ) : null;

  const basePanel = (
    <div className="space-y-3" data-testid="base-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Base layer</p>
        <h3 className="font-heading text-base font-semibold">底图描绘</h3>
        <p className="mt-1 text-xs text-slate-500">上传扫描图、卫星影像或旧地图（JPG/PNG），默认铺满图纸；可调整透明度、位置与大小，对齐后在上方描绘。</p>
      </div>
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        className="hidden"
        data-testid="base-image-file-input"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onUploadBase(f);
          e.target.value = "";
        }}
      />
      <input
        ref={returnFileRef}
        type="file"
        accept="image/*"
        className="hidden"
        data-testid="base-return-file-input"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onReturnAlignBase(f);
          e.target.value = "";
        }}
      />
      {doc.base_image ? (
        <div className="space-y-3">
          <img src={doc.base_image} alt="底图" className="w-full rounded-md ring-1 ring-slate-200" data-testid="base-image-preview" />
          {baseOpacityBlock}
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={doc.base_visible}
              onCheckedChange={(v) => apply((d) => ({ ...d, base_visible: !!v }), false)}
              data-testid="base-image-visible-checkbox"
            />
            显示底图
          </label>
          <div className="space-y-3 border-t border-slate-100 pt-3">
            <div className="flex items-center justify-between">
              <Label className="text-slate-500">位置与大小</Label>
              <span className="font-mono text-xs text-slate-500" data-testid="base-transform-offset">
                偏移 {(bt.dx / U_PER_MM).toFixed(1)} / {(bt.dy / U_PER_MM).toFixed(1)} mm
              </span>
            </div>
            <Button
              variant={baseAdjust ? "default" : "outline"}
              className="w-full"
              onClick={() => onBaseAdjustChange(!baseAdjust)}
              data-testid="base-adjust-toggle"
            >
              <Move className="size-4" /> {baseAdjust ? "完成调整" : "调整位置（拖动底图）"}
            </Button>
            {baseAdjust && (
              <p className="text-xs leading-relaxed text-slate-500">调整模式已开启：在画布上按住拖动即可移动底图，描绘与选择暂时暂停；点「完成调整」或按 Esc 退出。</p>
            )}
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <Label className="text-slate-500">缩放（绕图纸中心）</Label>
                <span className="font-mono" data-testid="base-scale-value">{Math.round(bt.scale * 100)}%</span>
              </div>
              <input
                type="range"
                min={20}
                max={300}
                step={1}
                value={Math.round(bt.scale * 100)}
                onChange={(e) =>
                  apply(
                    (d) => ({
                      ...d,
                      base_transform: { ...(d.base_transform ?? IDENTITY_BASE_TRANSFORM), scale: Number(e.target.value) / 100 },
                    }),
                    false,
                  )
                }
                className="w-full accent-[#BE185D]"
                data-testid="base-scale-slider"
              />
            </div>
            <Button
              variant="outline"
              className="w-full"
              onClick={() => {
                onBaseAdjustChange(false);
                apply((d) => ({ ...d, base_transform: { ...IDENTITY_BASE_TRANSFORM } }), false);
              }}
              data-testid="base-transform-reset"
            >
              <RotateCcw className="size-4" /> 重置（铺满图纸）
            </Button>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" className="flex-1" disabled={baseBusy} onClick={() => fileRef.current?.click()} data-testid="base-image-replace-button">
              更换
            </Button>
            <Button variant="outline" className="flex-1 text-red-600" disabled={baseBusy} onClick={onRemoveBase} data-testid="base-image-remove-button">
              移除
            </Button>
          </div>
          <div className="space-y-1 border-t border-slate-100 pt-3">
            <Button variant="outline" className="h-auto w-full whitespace-normal py-1.5" disabled={baseBusy} onClick={() => returnFileRef.current?.click()} data-testid="base-return-align-button">
              <span className="flex w-full items-center gap-2">
                <Crosshair className="size-4 shrink-0" />
                <span className="flex min-w-0 flex-col items-start leading-tight">
                  <span>回程对齐</span>
                  <span className="text-[11px] font-normal text-slate-500">导入 OOM 精修图</span>
                </span>
              </span>
            </Button>
            <p className="text-[11px] leading-snug text-slate-400">
              把在 OOM 里精修后导出的整图从这里导入：自动对齐到当前底图的位置与大小并替换它，不用再手拖配准；之后仍可拖动、缩放微调。
            </p>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={baseBusy}
            data-testid="base-image-upload-button"
            className="flex w-full flex-col items-center gap-2 rounded-lg border-2 border-dashed border-slate-300 px-4 py-8 text-sm text-slate-600 transition-colors duration-200 hover:border-sky-500 hover:bg-sky-50/50"
          >
            {baseBusy ? <Loader2 className="size-6 animate-spin" /> : <ImagePlus className="size-6 text-sky-600" />}
            {baseBusy ? "上传中…" : "点击上传底图"}
          </button>
          <div className="space-y-1">
            <Button variant="outline" className="h-auto w-full whitespace-normal py-1.5" disabled={baseBusy} onClick={() => returnFileRef.current?.click()} data-testid="base-return-align-button">
              <span className="flex w-full items-center gap-2">
                <Crosshair className="size-4 shrink-0" />
                <span className="flex min-w-0 flex-col items-start leading-tight">
                  <span>回程对齐</span>
                  <span className="text-[11px] font-normal text-slate-500">导入 OOM 精修图</span>
                </span>
              </span>
            </Button>
            <p className="text-[11px] leading-snug text-slate-400">尚无底图时，精修图将按纸面宽度居中放入，之后可再拖动微调。</p>
          </div>
        </div>
      )}
    </div>
  );

  const descPanel = (
    <div className="space-y-3" data-testid="desc-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">IOF control descriptions</p>
        <h3 className="font-heading text-base font-semibold">检查点说明表</h3>
        <p className="mt-1 text-xs text-slate-500">点击行可选中检查点并编辑描述；箭头调整顺序。</p>
      </div>
      <DescriptionSheet
        name={doc.name}
        scale={doc.scale}
        controls={doc.controls}
        selectedId={control?.id}
        compact
        onSelect={(id) => onSelect({ type: "control", id })}
        onMove={onMoveControl}
      />
    </div>
  );

  const surveyPanel = (
    <div className="space-y-3" data-testid="survey-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Field survey</p>
        <h3 className="font-heading text-base font-semibold">实勘修图</h3>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">
          从左侧符号库选符号，在图上补画实勘发现的新小路、人工标志物等；点选已有地物可改符号或删除。
        </p>
      </div>
      {baseOpacityBlock}
      <dl className="space-y-1.5">
        {SURVEY_GROUPS.map((g) => {
          const n = doc.features.filter((f) => g.codes.includes(f.symbol)).length;
          return (
            <div key={g.key} className="flex items-center justify-between rounded-md bg-slate-50 px-2.5 py-1.5 text-xs">
              <dt className="flex items-center gap-1.5 text-slate-600">
                <span className="size-2 rounded-full" style={{ backgroundColor: g.color }} />
                {g.name}
              </dt>
              <dd className="font-mono font-semibold text-slate-800">{n}</dd>
            </div>
          );
        })}
        <div className="flex items-center justify-between rounded-md bg-emerald-50 px-2.5 py-1.5 text-xs" data-testid="survey-surveyed-row">
          <dt className="flex items-center gap-1.5 text-emerald-700">
            <span className="size-2 rounded-full bg-emerald-500" />
            已核勘
          </dt>
          <dd className="font-mono font-semibold text-emerald-800" data-testid="survey-surveyed-count">
            {doc.features.filter((f) => f.surveyed === true).length} / {doc.features.length}
          </dd>
        </div>
      </dl>
      <div>
        <p className="mb-1.5 text-xs font-medium text-slate-500">全部地物（{doc.features.length}）</p>
        <ul className="max-h-64 space-y-0.5 overflow-y-auto pr-0.5">
          {doc.features.map((f) => (
            <li key={f.id}>
              <button
                type="button"
                onClick={() => onSelect({ type: "feature", id: f.id })}
                data-testid={`survey-feature-${f.id}`}
                className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs text-slate-700 transition-colors hover:bg-slate-100"
              >
                <span className="truncate">{SYMBOL_BY_CODE[f.symbol]?.name ?? f.symbol}</span>
                {f.surveyed === true && (
                  <span className="shrink-0 text-[10px] font-semibold text-emerald-600" data-testid={`survey-feature-checked-${f.id}`}>
                    ✓ 核勘
                  </span>
                )}
                <span className="ml-auto font-mono text-[10px] text-slate-400">{SYMBOL_BY_CODE[f.symbol]?.isom}</span>
              </button>
            </li>
          ))}
          {doc.features.length === 0 && <li className="px-2 py-1 text-xs text-slate-400">还没有地物</li>}
        </ul>
      </div>
    </div>
  );

  let body: React.ReactNode;
  if (station === 1) {
    body = selected ? (
      <div className="space-y-3">
        {backBtn}
        <SelectionEditor doc={doc} selected={selected} apply={apply} onDeleteSelected={onDeleteSelected} />
      </div>
    ) : (
      <div className="space-y-5">
        {genAvailable && (
          <div className="flex rounded-lg bg-slate-100 p-1" data-testid="base-mode-switch" role="tablist" aria-label="底图方式">
            <button
              type="button"
              role="tab"
              aria-selected={baseMode === "generate"}
              onClick={() => onBaseModeChange?.("generate")}
              data-testid="base-mode-generate"
              className={`flex-1 rounded-md px-2 py-1.5 text-sm font-medium transition-colors ${
                baseMode === "generate" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-700"
              }`}
            >
              生成底图
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={baseMode === "upload"}
              onClick={() => onBaseModeChange?.("upload")}
              data-testid="base-mode-upload"
              className={`flex-1 rounded-md px-2 py-1.5 text-sm font-medium transition-colors ${
                baseMode === "upload" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-700"
              }`}
            >
              上传底图
            </button>
          </div>
        )}
        {genAvailable && baseMode === "generate" ? genPanel : basePanel}
        <div className="border-t border-slate-100 pt-4">{settingsPanel}</div>
      </div>
    );
  } else if (station === 2) {
    // Permanent survey overview — selecting a feature no longer swaps
    // it away; editing happens in the left column's SelectionDock.
    // Local v1.7 adds the field-photo panel below it (local mode
    // only; the Editor passes nothing online).
    body = photoPanel ? (
      <div className="space-y-5">
        {surveyPanel}
        <div className="border-t border-slate-100 pt-4">{photoPanel}</div>
      </div>
    ) : (
      surveyPanel
    );
  } else {
    // Station 3: the compact description sheet is permanent here. The
    // selected control is edited in the left dock, and because the
    // sheet renders from the same document state, every field edit
    // shows up in the table immediately.
    body = descPanel;
  }

  return (
    <aside className="flex w-[228px] shrink-0 flex-col border-l border-slate-200 bg-white" data-testid="inspector-panel">
      <div className="min-h-0 flex-1 overflow-y-auto p-3">{body}</div>
    </aside>
  );
}
