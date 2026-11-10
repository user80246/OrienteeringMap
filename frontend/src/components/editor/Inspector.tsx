import { useRef } from "react";
import { ImagePlus, Loader2, Move, RotateCcw, Trash2 } from "lucide-react";
import DescriptionSheet from "@/components/DescriptionSheet";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { controlNumbers, courseLengthMeters, formatDistance, U_PER_MM } from "@/lib/course";
import { SCALES, SYMBOLS, SYMBOL_BY_CODE } from "@/lib/symbols";
import DescSymbolField from "./DescSymbolField";
import { IDENTITY_BASE_TRANSFORM, type Control, type MapDoc } from "@/lib/types";

export type Sel = { type: "feature" | "control"; id: string };
type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

const KIND_LABEL = { start: "起点", control: "检查点", finish: "终点" } as const;

interface Props {
  doc: MapDoc;
  selected: Sel | null;
  tab: string;
  onTab: (t: string) => void;
  apply: Apply;
  onSelect: (s: Sel | null) => void;
  onDeleteSelected: () => void;
  onMoveControl: (id: string, dir: -1 | 1) => void;
  onUploadBase: (f: File) => void;
  onRemoveBase: () => void;
  baseBusy: boolean;
  baseAdjust: boolean;
  onBaseAdjustChange: (v: boolean) => void;
}

export default function Inspector({
  doc,
  selected,
  tab,
  onTab,
  apply,
  onSelect,
  onDeleteSelected,
  onMoveControl,
  onUploadBase,
  onRemoveBase,
  baseBusy,
  baseAdjust,
  onBaseAdjustChange,
}: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const feature = selected?.type === "feature" ? doc.features.find((f) => f.id === selected.id) : undefined;
  const control = selected?.type === "control" ? doc.controls.find((c) => c.id === selected.id) : undefined;
  const nums = controlNumbers(doc.controls);
  // Defensive: docs served by an older backend may lack base_transform.
  const bt = doc.base_transform ?? IDENTITY_BASE_TRANSFORM;

  const setControl = (patch: Partial<Control>) =>
    control && apply((d) => ({ ...d, controls: d.controls.map((c) => (c.id === control.id ? { ...c, ...patch } : c)) }));

  return (
    <aside className="flex w-80 shrink-0 flex-col border-l border-slate-200 bg-white" data-testid="inspector-panel">
      <Tabs value={tab} onValueChange={(v) => onTab(String(v))} className="flex min-h-0 flex-1 flex-col gap-0">
        <div className="border-b border-slate-200 p-3">
          <TabsList className="w-full">
            <TabsTrigger value="props" data-testid="inspector-tab-props">属性</TabsTrigger>
            <TabsTrigger value="base" data-testid="inspector-tab-base">底图</TabsTrigger>
            <TabsTrigger value="desc" data-testid="inspector-tab-desc">说明表</TabsTrigger>
          </TabsList>
        </div>

        <TabsContent value="props" className="min-h-0 flex-1 overflow-y-auto p-4">
          {feature && (
            <div className="space-y-4" data-testid="feature-inspector">
              <div>
                <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">ISOM {SYMBOL_BY_CODE[feature.symbol]?.isom}</p>
                <h3 className="font-heading text-lg font-semibold">{SYMBOL_BY_CODE[feature.symbol]?.name ?? feature.symbol}</h3>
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
          )}

          {control && (
            <div className="space-y-4" data-testid="control-inspector">
              <div>
                <p className="font-mono text-[10px] tracking-widest text-[#BE185D] uppercase">Course</p>
                <h3 className="font-heading text-lg font-semibold">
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
                  <div className="grid grid-cols-2 gap-3">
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
          )}

          {!feature && !control && (
            <div className="space-y-4" data-testid="map-settings">
              <div>
                <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Map settings</p>
                <h3 className="font-heading text-lg font-semibold">地图设置</h3>
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">比例尺</Label>
                <Select value={String(doc.scale)} onValueChange={(v) => apply((d) => ({ ...d, scale: Number(v) }))}>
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
              <p className="text-xs leading-relaxed text-slate-500">
                提示：从左侧选择符号后在画布上绘制。线 / 面符号可逐点单击，也可按住鼠标自由手绘，双击或 Enter 完成。
              </p>
            </div>
          )}
        </TabsContent>

        <TabsContent value="base" className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          <div>
            <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Base layer</p>
            <h3 className="font-heading text-lg font-semibold">底图描绘</h3>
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
          {doc.base_image ? (
            <div className="space-y-4">
              <img src={doc.base_image} alt="底图" className="w-full rounded-md ring-1 ring-slate-200" data-testid="base-image-preview" />
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <Label className="text-slate-500">透明度</Label>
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
            </div>
          ) : (
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={baseBusy}
              data-testid="base-image-upload-button"
              className="flex w-full flex-col items-center gap-2 rounded-lg border-2 border-dashed border-slate-300 px-4 py-10 text-sm text-slate-600 transition-colors duration-200 hover:border-sky-500 hover:bg-sky-50/50"
            >
              {baseBusy ? <Loader2 className="size-6 animate-spin" /> : <ImagePlus className="size-6 text-sky-600" />}
              {baseBusy ? "上传中…" : "点击上传底图"}
            </button>
          )}
        </TabsContent>

        <TabsContent value="desc" className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          <div>
            <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">IOF control descriptions</p>
            <h3 className="font-heading text-lg font-semibold">检查点说明表</h3>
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
        </TabsContent>
      </Tabs>
    </aside>
  );
}
