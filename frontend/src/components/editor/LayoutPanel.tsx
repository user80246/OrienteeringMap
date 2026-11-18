import { useRef, useState } from "react";
import { Expand, ImagePlus, Paintbrush, Plus, RectangleHorizontal, RectangleVertical, RotateCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { rotationOf } from "@/lib/basePlacement";
import { fileToDataUrl } from "@/lib/exportImage";
import { fitMapBodyToPaper, fitScaleForPaper, overflowOf, resizePaper, rotateMapBody, STANDARD_SCALES, swapPaperOrientation } from "@/lib/sheetOps";
import { PAPERS } from "@/lib/symbols";
import { baseNaturalOf, hasLayoutContent, IDENTITY_BASE_TRANSFORM, layoutOf, whiteoutStrokesOf, type BaseNatural, type MapDoc, type MapLayout, type SponsorMark } from "@/lib/types";
import { useLang } from "@/lib/i18n";
import { cn } from "@/lib/utils";

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

interface Props {
  doc: MapDoc;
  apply: Apply;
  /** Whole-sheet geometry ops (local v1.9): paper swap / map-body
   *  rotation. Routed through the editor's sheet-op path, which
   *  clears the undo history (it snapshots layers only). */
  onSheetOp: (fn: (d: MapDoc) => MapDoc) => void;
  /** The underlay's live natural size, for placement maths. */
  baseNatural: BaseNatural | null;
  /** Drag-resize snap toggle (local v1.25): owned by the Editor,
   *  consumed by the LayoutPreview corner drag. */
  snapScale: boolean;
  onSnapScaleChange: (v: boolean) => void;
  selSponsor: string | null;
  onSelSponsor: (id: string | null) => void;
  /** Whiteout brush (Phase I): mode toggle + size slider live here,
   *  the brushing itself happens on the LayoutPreview overlay. */
  brushMode: boolean;
  onBrushModeChange: (v: boolean) => void;
  brushRadius: number;
  onBrushRadiusChange: (v: number) => void;
}

const newSponsor = (patch: Partial<SponsorMark>): SponsorMark => ({
  id: crypto.randomUUID(),
  name: "",
  logo: null,
  x: 0.5,
  y: 0.93,
  scale: 1,
  aspect: 2,
  ...patch,
});

/**
 * Station 4 （版面设计） panel. Section order follows the mapper's
 * workflow as settled 2026-11-11 (local v1.9): ① paper first
 * （选纸 — orientation, then 图面旋转 only when the area's shape
 * demands it; both rigid, scale never changes), ② 图白 (frame
 * whiteout + brush touch-ups), THEN the furniture — event name /
 * organizer / event info, sponsor marks, and the remaining
 * switches — placed once, on the final geometry. Everything is
 * stored on the map document (layout / whiteout_strokes) and
 * autosaved with it. While the layout is empty the print path stays
 * the legacy one; the note at the bottom says which mode will print.
 */
export default function LayoutPanel({ doc, apply, onSheetOp, baseNatural, snapScale, onSnapScaleChange, selSponsor, onSelSponsor, brushMode, onBrushModeChange, brushRadius, onBrushRadiusChange }: Props) {
  const { t } = useLang();
  const layout = layoutOf(doc);
  const strokes = whiteoutStrokesOf(doc);
  const nat = baseNatural ?? baseNaturalOf(doc);
  const curRot = rotationOf(doc.base_transform ?? IDENTITY_BASE_TRANSFORM);
  const [angleDraft, setAngleDraft] = useState<string | null>(null);
  const angleShown = angleDraft ?? String(Math.round(curRot * 10) / 10);
  const overflow = overflowOf(doc, nat);
  const isLandscape = doc.width > doc.height;
  const mm = (u: number) => Math.round(u / 5);

  const applyAngle = (target: number) => {
    const targetDeg = Math.max(-90, Math.min(90, Math.round(target * 10) / 10));
    const delta = Math.round((targetDeg - curRot) * 10) / 10;
    setAngleDraft(null);
    if (delta === 0) return;
    onSheetOp((d) => rotateMapBody(d, delta, nat));
    toast.success(t("图面已整体旋转到 {deg}°（底图＋实勘＋线路一起转，比例尺不变）", { deg: targetDeg }));
  };
  const fileRef = useRef<HTMLInputElement>(null);
  const logoTarget = useRef<string | "__new__">("__new__");

  const setLayout = (patch: Partial<MapLayout>, record = true) =>
    apply((d) => ({ ...d, layout: { ...layoutOf(d), ...patch } }), record);
  const setSponsor = (id: string, patch: Partial<SponsorMark>, record = true) =>
    apply((d) => {
      const l = layoutOf(d);
      return { ...d, layout: { ...l, sponsors: l.sponsors.map((s) => (s.id === id ? { ...s, ...patch } : s)) } };
    }, record);
  const setInfo = (patch: Partial<MapLayout["event_info"]>, record = true) =>
    apply((d) => {
      const l = layoutOf(d);
      return { ...d, layout: { ...l, event_info: { ...l.event_info, ...patch } } };
    }, record);

  const pickLogo = (target: string | "__new__") => {
    logoTarget.current = target;
    fileRef.current?.click();
  };

  const onLogoFile = async (file: File) => {
    const target = logoTarget.current;
    try {
      const logo = await fileToDataUrl(file, 800);
      const aspect = await new Promise<number>((resolve) => {
        const img = new Image();
        img.onload = () => resolve(img.naturalHeight > 0 ? img.naturalWidth / img.naturalHeight : 2);
        img.onerror = () => resolve(2);
        img.src = logo;
      });
      if (target === "__new__") {
        const s = newSponsor({ logo, aspect });
        setLayout({ sponsors: [...layout.sponsors, s] });
        onSelSponsor(s.id);
      } else {
        setSponsor(target, { logo, aspect });
      }
    } catch {
      // fileToDataUrl rejects with a readable Error; the upload simply
      // does not happen (same failure surface as the base-image upload).
    }
  };

  const ei = layout.event_info;

  return (
    <aside className="flex w-[228px] shrink-0 flex-col border-l border-slate-200 bg-white max-md:min-h-0 max-md:w-full max-md:flex-1 max-md:border-t max-md:border-l-0" data-testid="layout-panel">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        <div>
          <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Finished sheet</p>
          <h3 className="font-heading text-base font-semibold">{t("版面设计")}</h3>
          <p className="prose-hint mt-1 text-xs leading-relaxed text-slate-500">
            {t("顺序：先选纸、转图，再图白修边，最后放名称、主办与徽标。中间是真实纸面比例预览，徽标、标题块、说明表都可直接拖动。")}
          </p>
        </div>

        {/* v1.14: base-opacity control at the layout station too,
            same pattern as the other stations — always visible,
            greyed out with a 「本图无底图」 hint when this map has
            no base image. */}
        <div className={`space-y-2 border-t border-slate-100 pt-3 ${doc.base_image ? "" : "opacity-60"}`} data-testid="base-opacity-block">
          <div className="flex items-center justify-between text-xs">
            <Label className="text-slate-500">{t("底图透明度")}</Label>
            <span className="font-mono" data-testid="base-image-opacity-value">
              {doc.base_image ? `${Math.round(doc.base_opacity * 100)}%` : "—"}
            </span>
          </div>
          <input
            type="range"
            min={0}
            max={100}
            value={Math.round(doc.base_opacity * 100)}
            disabled={!doc.base_image}
            onChange={(e) => apply((d) => ({ ...d, base_opacity: Number(e.target.value) / 100 }), false)}
            className="w-full accent-[#BE185D] disabled:cursor-not-allowed"
            data-testid="base-image-opacity-slider"
          />
          {!doc.base_image && <p className="text-[11px] leading-snug text-slate-400">{t("本图无底图")}</p>}
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <div className="flex items-center justify-between">
            <Label className="text-slate-600">{t("① 纸张与图面")}</Label>
            <span className="text-[11px] text-slate-400">{t("先选纸 · 放不下再转图")}</span>
          </div>
          <p className="prose-hint text-[11px] leading-relaxed text-slate-500">
            {t("纸 {w} × {h} mm（{orient}）。先让图北朝上、北线贴纸边平齐放下；狭长、斜向的异形测区放不下时，再整体转图面——转图是刚性旋转，比例尺不变，北线随图转、依然如实指磁北。", { w: mm(doc.width), h: mm(doc.height), orient: t(isLandscape ? "横版" : doc.width === doc.height ? "方形" : "竖版") })}
          </p>
          <div className="flex gap-2">
            <Button
              variant={!isLandscape && doc.width !== doc.height ? "default" : "outline"}
              size="sm"
              className="h-8 flex-1 text-xs"
              data-testid="layout-paper-portrait"
              onClick={() => {
                if (isLandscape) {
                  onSheetOp((d) => swapPaperOrientation(d, nat));
                  toast.success(t("已换竖版纸（图面大小、比例尺不变）"));
                }
              }}
            >
              <RectangleVertical className="size-3.5" /> {t("竖版")}
            </Button>
            <Button
              variant={isLandscape ? "default" : "outline"}
              size="sm"
              className="h-8 flex-1 text-xs"
              data-testid="layout-paper-landscape"
              onClick={() => {
                if (!isLandscape && doc.width !== doc.height) {
                  onSheetOp((d) => swapPaperOrientation(d, nat));
                  toast.success(t("已换横版纸（图面大小、比例尺不变）"));
                }
              }}
            >
              <RectangleHorizontal className="size-3.5" /> {t("横版")}
            </Button>
          </div>
          <div className="flex gap-2">
            {([
              { key: "a4", name: "A4", p: PAPERS.find((pp) => pp.key === "a4p")! },
              { key: "a3", name: "A3", p: PAPERS.find((pp) => pp.key === "a3p")! },
              { key: "letter", name: "Letter", p: PAPERS.find((pp) => pp.key === "ltp")! },
            ]).map((s) => {
              const active =
                Math.min(doc.width, doc.height) === s.p.width &&
                Math.max(doc.width, doc.height) === s.p.height;
              return (
                <Button
                  key={s.key}
                  variant={active ? "default" : "outline"}
                  size="sm"
                  className="h-8 flex-1 text-xs"
                  data-testid={`layout-paper-size-${s.key}`}
                  onClick={() => {
                    if (active) return;
                    const w = isLandscape ? s.p.height : s.p.width;
                    const h = isLandscape ? s.p.width : s.p.height;
                    onSheetOp((d) => resizePaper(d, w, h, nat));
                    toast.success(t("已换 {name} 纸（图面大小、比例尺不变）", { name: s.name }));
                  }}
                >
                  {s.name}
                </Button>
              );
            })}
          </div>
          <p className="prose-hint text-[11px] leading-snug text-slate-400">
            {t("纸张只有 A4 / A3 / Letter 三种，与比例尺互相独立：换纸只换纸框，改比例尺只缩放图面（下方拖角、适配纸面，或地图设置里改）。")}
          </p>
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span>{t("图面旋转角（整体转）")}</span>
              <span className="flex items-center gap-1">
                <Input
                  value={angleShown}
                  inputMode="decimal"
                  className="h-6 w-16 px-1.5 text-right font-mono text-[11px]"
                  data-testid="layout-rotate-input"
                  onChange={(e) => setAngleDraft(e.target.value)}
                  onBlur={() => {
                    const v = parseFloat(angleShown);
                    if (!Number.isNaN(v)) applyAngle(v);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                  }}
                />
                <span>°</span>
              </span>
            </div>
            <input
              type="range"
              min={-60}
              max={60}
              step={1}
              value={Math.max(-60, Math.min(60, Math.round(curRot)))}
              onChange={(e) => applyAngle(Number(e.target.value))}
              className="w-full accent-[#BE185D]"
              data-testid="layout-rotate-slider"
            />
            <div className="flex items-center justify-between">
              <span className="text-[10px] text-slate-400">{t("顺时针为正 · 家具（名称/说明表）不转")}</span>
              <Button
                variant="ghost"
                size="sm"
                className="h-6 px-1.5 text-[11px] text-slate-500"
                data-testid="layout-rotate-zero"
                onClick={() => applyAngle(0)}
              >
                <RotateCw className="size-3" /> {t("归零")}
              </Button>
            </div>
          </div>
          <div className="space-y-2 border-t border-slate-100 pt-2.5">
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span>{t("图体缩放（拖角改比例尺）")}</span>
              <span className="font-mono text-xs text-slate-700" data-testid="layout-scale-value">
                {`1:${doc.scale.toLocaleString()}`}
                {STANDARD_SCALES.includes(doc.scale) && (
                  <span className="ml-1 rounded bg-pink-50 px-1 py-0.5 text-[10px] text-[#BE185D]">{t("标准档")}</span>
                )}
              </span>
            </div>
            <p className="prose-hint text-[11px] leading-relaxed text-slate-500">
              {t("底图在纸上太小时，在中间预览上拖图体的四个角即可等比放大/缩小——拖动就是改比例尺：松手后比例尺数值、比例条与页脚标注同步更新，不会静默失真。")}
            </p>
            <Button
              variant="outline"
              size="sm"
              className="h-8 w-full text-xs"
              data-testid="layout-fit-paper"
              disabled={fitScaleForPaper(doc, 50, nat) === null}
              onClick={() => {
                const target = fitScaleForPaper(doc, 50, nat);
                if (target === null) return;
                onSheetOp((d) => fitMapBodyToPaper(d, 50, nat));
                toast.success(t("图体已适配纸面，比例尺更新为 1:{scale}", { scale: target.toLocaleString() }));
              }}
            >
              <Expand className="size-3.5" /> {t("适配纸面（一键放大到满纸）")}
            </Button>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={snapScale} onCheckedChange={(v) => onSnapScaleChange(!!v)} data-testid="layout-snap-scale" />
              {t("拖动吸附标准比例尺")}
            </label>
            <p className="prose-hint text-[11px] leading-snug text-slate-400">
              {t("吸附档位：1:3000 / 1:4000 / 1:5000 / 1:7500 / 1:10000 / 1:12500 / 1:15000；关掉吸附可停在任意比例，数值照常实时显示。")}
            </p>
          </div>
          {overflow && (
            <p className="rounded-lg bg-amber-50 p-2.5 text-[11px] leading-relaxed text-amber-700 ring-1 ring-amber-200" data-testid="layout-overflow-warning">
              {t("图面内容超出纸面（{parts}）。换个方向或更大的纸、调整转角，或点「适配纸面」／拖图体四角缩放（比例尺会同步改，不会静默失真）。", {
                parts: [
                  overflow.left > 1 ? t("左 {n}mm", { n: mm(overflow.left) }) : "",
                  overflow.top > 1 ? t("上 {n}mm", { n: mm(overflow.top) }) : "",
                  overflow.right > 1 ? t("右 {n}mm", { n: mm(overflow.right) }) : "",
                  overflow.bottom > 1 ? t("下 {n}mm", { n: mm(overflow.bottom) }) : "",
                ]
                  .filter(Boolean)
                  .join(t("、")),
              })}
            </p>
          )}
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <div className="flex items-center justify-between">
            <Label className="text-slate-600">{t("② 图白修边")}</Label>
            <span className="text-[11px] text-slate-400">{t("腾出放家具的白场")}</span>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={layout.frame_whiteout === true}
              onCheckedChange={(v) => setLayout({ frame_whiteout: !!v })}
              data-testid="layout-frame-whiteout"
            />
            {t("图幅外自动修白（图白）")}
          </label>
          <p className="prose-hint text-[11px] leading-relaxed text-slate-500">
            {t("把底图图幅之外（转图后露出的边角）一键盖白成干净白场，家具都落在白场上。")}{doc.base_image && !nat ? t("底图尺寸读取中，稍候生效。") : ""}{t("局部再用下面的刷子细修。")}
          </p>
          <p className="prose-hint text-[11px] leading-relaxed text-slate-500">
            {t("在中间预览上按住拖动，把地图边缘刷白（笔迹平滑、无锯齿）。刷白只盖住地图内容，徽标和文字永远在刷白之上，不会被刷掉。")}
          </p>
          <Button
            variant={brushMode ? "default" : "outline"}
            size="sm"
            className="h-8 w-full text-xs"
            data-testid="layout-brush-toggle"
            onClick={() => onBrushModeChange(!brushMode)}
          >
            <Paintbrush className="size-3.5" />
            {brushMode ? t("退出刷白") : t("开始刷白")}
          </Button>
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span>{t("笔尖大小")}</span>
              <span className="font-mono">{t("直径 ≈ {d} mm", { d: ((brushRadius * 2) / 5).toFixed(1) })}</span>
            </div>
            <input
              type="range"
              min={4}
              max={90}
              step={2}
              value={brushRadius}
              onChange={(e) => onBrushRadiusChange(Number(e.target.value))}
              className="w-full accent-[#BE185D]"
              data-testid="layout-brush-size"
            />
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>{t("小 · 修细节")}</span>
              <span>{t("中 · 刷边角")}</span>
              <span>{t("大 · 整片清场")}</span>
            </div>
          </div>
          {brushMode && (
            <p className="prose-hint text-[11px] leading-relaxed text-slate-400" data-testid="layout-brush-hint">
              {t("在中间预览上按住拖动刷白，松手即成一笔；Esc 退出刷白。")}
            </p>
          )}
          {strokes.length > 0 && (
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5">
              <span className="text-[11px] text-slate-600" data-testid="layout-brush-status">
                {t("已刷 {n} 笔", { n: strokes.length })}
              </span>
              <span className="flex gap-1">
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[11px] text-slate-500"
                  data-testid="layout-brush-undo"
                  onClick={() => apply((d) => ({ ...d, whiteout_strokes: whiteoutStrokesOf(d).slice(0, -1) }))}
                >
                  {t("撤销上一笔")}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[11px] text-red-500"
                  data-testid="layout-brush-clear"
                  onClick={() => {
                    apply((d) => ({ ...d, whiteout_strokes: [] }));
                    toast.success(t("已清除全部刷白，地图内容恢复"));
                  }}
                >
                  {t("全部清除")}
                </Button>
              </span>
            </div>
          )}
        </div>

        <div className="space-y-3 border-t border-slate-100 pt-3">
          <Label className="text-slate-600">{t("③ 赛事名称与信息")}</Label>
          <div className="space-y-1">
            <Label className="text-xs text-slate-500">{t("比赛名称")}</Label>
            <Input
              value={layout.event_name}
              maxLength={80}
              placeholder={t("留空则用地图名")}
              data-testid="layout-event-name"
              onChange={(e) => setLayout({ event_name: e.target.value }, false)}
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-slate-500">{t("主办单位")}</Label>
            <Input
              value={layout.organizer}
              maxLength={120}
              placeholder={t("如：市定向运动协会")}
              data-testid="layout-organizer"
              onChange={(e) => setLayout({ organizer: e.target.value }, false)}
            />
            <p className="text-[11px] text-slate-500" data-testid="layout-org-pos-status">
              {t("主办单位位置：{status}", { status: t(layout.org_pos ? "已定位（可拖动）" : "跟随底部") })}
            </p>
            {layout.org_pos && (
              <div className="flex justify-end">
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-1.5 text-[11px] text-slate-500"
                  data-testid="layout-org-pos-reset"
                  onClick={() => setLayout({ org_pos: null })}
                >
                  {t("恢复默认位置")}
                </Button>
              </div>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={ei.show}
              onCheckedChange={(v) => setInfo({ show: !!v })}
              data-testid="layout-info-show"
            />
            {t("赛事信息（跟随说明表下方，随说明表一起拖）")}
          </label>
          {ei.show && (
            <div className="space-y-2">
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">{t("集合点")}</Label>
                <Input value={ei.meeting_point} maxLength={120} className="h-8" data-testid="layout-info-meeting" onChange={(e) => setInfo({ meeting_point: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">{t("出发间隔")}</Label>
                <Input value={ei.start_interval} maxLength={120} className="h-8" placeholder={t("如：1 分钟 · 首发 10:00")} data-testid="layout-info-interval" onChange={(e) => setInfo({ start_interval: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">{t("关门时间")}</Label>
                <Input value={ei.closing_time} maxLength={120} className="h-8" placeholder={t("如：出发后 60 分钟")} data-testid="layout-info-closing" onChange={(e) => setInfo({ closing_time: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">{t("安全提示")}</Label>
                <Textarea value={ei.safety} maxLength={400} rows={3} data-testid="layout-info-safety" onChange={(e) => setInfo({ safety: e.target.value }, false)} />
              </div>
            </div>
          )}
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <div className="flex items-center justify-between">
            <Label className="text-slate-600">{t("④ 赞助徽标")}</Label>
            <span className="text-[11px] text-slate-400">{t("名称 / 徽标，可多个")}</span>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            data-testid="layout-logo-file-input"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void onLogoFile(f);
              e.target.value = "";
            }}
          />
          {layout.sponsors.map((s) => (
            <div
              key={s.id}
              data-testid={`layout-sponsor-item-${s.id}`}
              onClick={() => onSelSponsor(s.id)}
              className={cn(
                "space-y-2 rounded-lg border p-2 transition-colors",
                selSponsor === s.id ? "border-[#D9148C] bg-pink-50/50" : "border-slate-200",
              )}
            >
              <div className="flex items-center gap-2">
                {s.logo ? (
                  <img src={s.logo} alt="" className="h-8 w-12 shrink-0 rounded bg-white object-contain ring-1 ring-slate-200" />
                ) : (
                  <span className="flex h-8 w-12 shrink-0 items-center justify-center rounded bg-slate-50 text-[10px] text-slate-400 ring-1 ring-slate-200">
                    {t("无徽标")}
                  </span>
                )}
                <Input
                  value={s.name}
                  maxLength={80}
                  placeholder={t("赞助单位名称")}
                  className="h-8"
                  data-testid={`layout-sponsor-name-${s.id}`}
                  onChange={(e) => setSponsor(s.id, { name: e.target.value }, false)}
                />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="shrink-0 text-red-500"
                  aria-label={t("删除赞助")}
                  data-testid={`layout-sponsor-delete-${s.id}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    setLayout({ sponsors: layout.sponsors.filter((x) => x.id !== s.id) });
                    if (selSponsor === s.id) onSelSponsor(null);
                  }}
                >
                  <Trash2 className="size-4" />
                </Button>
              </div>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" className="h-7 flex-1 text-xs" data-testid={`layout-sponsor-logo-${s.id}`} onClick={() => pickLogo(s.id)}>
                  <ImagePlus className="size-3.5" /> {s.logo ? t("更换徽标") : t("上传徽标")}
                </Button>
                {s.logo && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 text-xs text-slate-500"
                    data-testid={`layout-sponsor-logo-remove-${s.id}`}
                    onClick={() => setSponsor(s.id, { logo: null })}
                  >
                    {t("去徽标")}
                  </Button>
                )}
              </div>
              {s.logo && (
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] text-slate-500">
                    <span>{t("徽标大小")}</span>
                    <span className="font-mono">
                      {t("{scale}% · 位置 {x}%, {y}%", { scale: Math.round(s.scale * 100), x: Math.round(s.x * 100), y: Math.round(s.y * 100) })}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={40}
                    max={250}
                    step={5}
                    value={Math.round(s.scale * 100)}
                    onChange={(e) => setSponsor(s.id, { scale: Number(e.target.value) / 100 }, false)}
                    className="w-full accent-[#BE185D]"
                    data-testid={`layout-sponsor-scale-${s.id}`}
                  />
                  <p className="text-[11px] text-slate-400">{t("在中间预览里拖动徽标即可移动位置。")}</p>
                </div>
              )}
            </div>
          ))}
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              className="h-8 flex-1 text-xs"
              data-testid="layout-sponsor-add-name"
              onClick={() => {
                const s = newSponsor({});
                setLayout({ sponsors: [...layout.sponsors, s] });
                onSelSponsor(s.id);
              }}
            >
              <Plus className="size-3.5" /> {t("添加名称")}
            </Button>
            <Button variant="outline" size="sm" className="h-8 flex-1 text-xs" data-testid="layout-sponsor-add-logo" onClick={() => pickLogo("__new__")}>
              <ImagePlus className="size-3.5" /> {t("上传徽标")}
            </Button>
          </div>
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <Label className="text-slate-600">{t("⑤ 其余版面项")}</Label>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={layout.show_desc}
              onCheckedChange={(v) => setLayout({ show_desc: !!v })}
              data-testid="layout-show-desc"
            />
            {t("图上检查点说明表（右侧栏 · 纯符号 · 可拖动）")}
          </label>
          <p className="prose-hint rounded-lg bg-slate-50 p-2.5 text-[11px] leading-relaxed text-slate-500" data-testid="layout-print-note">
            {hasLayoutContent(layout)
              ? layout.show_desc
                ? t("打印出图：将按此版面印成品图（说明表已在图上，不再单独成页）；PDF 导出同理为单页成品图。")
                : t("打印出图：将按此版面印成品图，说明表另附一页；PDF 导出同理。")
              : t("版面尚未填写内容：打印出图仍按旧版式（图纸 + 单独一页说明表）。填入比赛名称、主办单位或赞助后即启用成品图版面。")}
          </p>
        </div>
      </div>
    </aside>
  );
}
