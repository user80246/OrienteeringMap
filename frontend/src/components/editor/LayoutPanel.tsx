import { useRef } from "react";
import { ImagePlus, Paintbrush, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { fileToDataUrl } from "@/lib/exportImage";
import { hasLayoutContent, layoutOf, whiteoutStrokesOf, type MapDoc, type MapLayout, type SponsorMark } from "@/lib/types";
import { cn } from "@/lib/utils";

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

interface Props {
  doc: MapDoc;
  apply: Apply;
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
 * workflow (Lijian 2026-11-10): FIRST brush the edges white
 * （刷白修边）, THEN lay out the sheet — event name / organizer /
 * event info, sponsor marks, and the remaining switches. Everything
 * is stored on the map document (layout / whiteout_strokes) and
 * autosaved with it. While the layout is empty the print path stays
 * the legacy one; the note at the bottom says which mode will print.
 */
export default function LayoutPanel({ doc, apply, selSponsor, onSelSponsor, brushMode, onBrushModeChange, brushRadius, onBrushRadiusChange }: Props) {
  const layout = layoutOf(doc);
  const strokes = whiteoutStrokesOf(doc);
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
    <aside className="flex w-[228px] shrink-0 flex-col border-l border-slate-200 bg-white" data-testid="layout-panel">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        <div>
          <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Finished sheet</p>
          <h3 className="font-heading text-base font-semibold">版面设计</h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            先刷白修边，再排版放徽标、放名称。中间是真实纸面比例预览，徽标、标题块、说明表都可直接拖动。
          </p>
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <div className="flex items-center justify-between">
            <Label className="text-slate-600">① 刷白修边</Label>
            <span className="text-[11px] text-slate-400">先修边 · 腾出放标的空白</span>
          </div>
          <p className="text-[11px] leading-relaxed text-slate-500">
            在中间预览上按住拖动，把地图边缘刷白（笔迹平滑、无锯齿）。刷白只盖住地图内容，徽标和文字永远在刷白之上，不会被刷掉。
          </p>
          <Button
            variant={brushMode ? "default" : "outline"}
            size="sm"
            className="h-8 w-full text-xs"
            data-testid="layout-brush-toggle"
            onClick={() => onBrushModeChange(!brushMode)}
          >
            <Paintbrush className="size-3.5" />
            {brushMode ? "退出刷白" : "开始刷白"}
          </Button>
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span>笔尖大小</span>
              <span className="font-mono">直径 ≈ {((brushRadius * 2) / 5).toFixed(1)} mm</span>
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
              <span>小 · 修细节</span>
              <span>中 · 刷边角</span>
              <span>大 · 整片清场</span>
            </div>
          </div>
          {brushMode && (
            <p className="text-[11px] leading-relaxed text-slate-400" data-testid="layout-brush-hint">
              在中间预览上按住拖动刷白，松手即成一笔；Esc 退出刷白。
            </p>
          )}
          {strokes.length > 0 && (
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5">
              <span className="text-[11px] text-slate-600" data-testid="layout-brush-status">
                已刷 {strokes.length} 笔
              </span>
              <span className="flex gap-1">
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[11px] text-slate-500"
                  data-testid="layout-brush-undo"
                  onClick={() => apply((d) => ({ ...d, whiteout_strokes: whiteoutStrokesOf(d).slice(0, -1) }))}
                >
                  撤销上一笔
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[11px] text-red-500"
                  data-testid="layout-brush-clear"
                  onClick={() => {
                    apply((d) => ({ ...d, whiteout_strokes: [] }));
                    toast.success("已清除全部刷白，地图内容恢复");
                  }}
                >
                  全部清除
                </Button>
              </span>
            </div>
          )}
        </div>

        <div className="space-y-3 border-t border-slate-100 pt-3">
          <Label className="text-slate-600">② 赛事名称与信息</Label>
          <div className="space-y-1">
            <Label className="text-xs text-slate-500">比赛名称</Label>
            <Input
              value={layout.event_name}
              maxLength={80}
              placeholder="留空则用地图名"
              data-testid="layout-event-name"
              onChange={(e) => setLayout({ event_name: e.target.value }, false)}
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-slate-500">主办单位</Label>
            <Input
              value={layout.organizer}
              maxLength={120}
              placeholder="如：市定向运动协会"
              data-testid="layout-organizer"
              onChange={(e) => setLayout({ organizer: e.target.value }, false)}
            />
            <p className="text-[11px] text-slate-500" data-testid="layout-org-pos-status">
              主办单位位置：{layout.org_pos ? "已定位（可拖动）" : "跟随底部"}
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
                  恢复默认位置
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
            赛事信息（跟随说明表下方，随说明表一起拖）
          </label>
          {ei.show && (
            <div className="space-y-2">
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">集合点</Label>
                <Input value={ei.meeting_point} maxLength={120} className="h-8" data-testid="layout-info-meeting" onChange={(e) => setInfo({ meeting_point: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">出发间隔</Label>
                <Input value={ei.start_interval} maxLength={120} className="h-8" placeholder="如：1 分钟 · 首发 10:00" data-testid="layout-info-interval" onChange={(e) => setInfo({ start_interval: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">关门时间</Label>
                <Input value={ei.closing_time} maxLength={120} className="h-8" placeholder="如：出发后 60 分钟" data-testid="layout-info-closing" onChange={(e) => setInfo({ closing_time: e.target.value }, false)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs text-slate-500">安全提示</Label>
                <Textarea value={ei.safety} maxLength={400} rows={3} data-testid="layout-info-safety" onChange={(e) => setInfo({ safety: e.target.value }, false)} />
              </div>
            </div>
          )}
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <div className="flex items-center justify-between">
            <Label className="text-slate-600">③ 赞助徽标</Label>
            <span className="text-[11px] text-slate-400">名称 / 徽标，可多个</span>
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
                    无徽标
                  </span>
                )}
                <Input
                  value={s.name}
                  maxLength={80}
                  placeholder="赞助单位名称"
                  className="h-8"
                  data-testid={`layout-sponsor-name-${s.id}`}
                  onChange={(e) => setSponsor(s.id, { name: e.target.value }, false)}
                />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="shrink-0 text-red-500"
                  aria-label="删除赞助"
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
                  <ImagePlus className="size-3.5" /> {s.logo ? "更换徽标" : "上传徽标"}
                </Button>
                {s.logo && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 text-xs text-slate-500"
                    data-testid={`layout-sponsor-logo-remove-${s.id}`}
                    onClick={() => setSponsor(s.id, { logo: null })}
                  >
                    去徽标
                  </Button>
                )}
              </div>
              {s.logo && (
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] text-slate-500">
                    <span>徽标大小</span>
                    <span className="font-mono">
                      {Math.round(s.scale * 100)}% · 位置 {Math.round(s.x * 100)}%, {Math.round(s.y * 100)}%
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
                  <p className="text-[11px] text-slate-400">在中间预览里拖动徽标即可移动位置。</p>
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
              <Plus className="size-3.5" /> 添加名称
            </Button>
            <Button variant="outline" size="sm" className="h-8 flex-1 text-xs" data-testid="layout-sponsor-add-logo" onClick={() => pickLogo("__new__")}>
              <ImagePlus className="size-3.5" /> 上传徽标
            </Button>
          </div>
        </div>

        <div className="space-y-2 border-t border-slate-100 pt-3">
          <Label className="text-slate-600">④ 其余版面项</Label>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={layout.show_desc}
              onCheckedChange={(v) => setLayout({ show_desc: !!v })}
              data-testid="layout-show-desc"
            />
            图上检查点说明表（右侧栏 · 纯符号 · 可拖动）
          </label>
          <p className="rounded-lg bg-slate-50 p-2.5 text-[11px] leading-relaxed text-slate-500" data-testid="layout-print-note">
            {hasLayoutContent(layout)
              ? layout.show_desc
                ? "打印出图：将按此版面印成品图（说明表已在图上，不再单独成页）；PDF 导出同理为单页成品图。"
                : "打印出图：将按此版面印成品图，说明表另附一页；PDF 导出同理。"
              : "版面尚未填写内容：打印出图仍按旧版式（图纸 + 单独一页说明表）。填入比赛名称、主办单位或赞助后即启用成品图版面。"}
          </p>
        </div>
      </div>
    </aside>
  );
}
