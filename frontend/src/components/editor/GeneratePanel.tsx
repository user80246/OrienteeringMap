import { useEffect, useRef, useState } from "react";
import { Loader2, MapPin, Play, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  formatExtent,
  paperMm,
  type Extent,
  type GenStyle,
  type GeoCenter,
} from "@/lib/baseGen";
import { useLang } from "@/lib/i18n";
import type { MapDoc } from "@/lib/types";

export interface GenJobView {
  job_id: string;
  map_id: string;
  status: "queued" | "running" | "done" | "error";
  log_tail: string[];
  elapsed_s: number;
  result: {
    base_image: string;
    /** Full-res original ref (local v1.27); null on older backends. */
    base_image_ref?: string | null;
    declination: number | null;
    scale: number;
    interval: number;
    /** Geographic anchor of the generated frame (local v1.7):
     *  field photos project through it. Absent on jobs from an
     *  older backend. */
    anchor?: import("@/lib/types").GeoAnchor | null;
    /** Survey checklist read from the engine's -survey.json
     *  (local v1.16). Absent on jobs from an older backend. */
    survey_items?: import("@/lib/types").SurveyItem[];
    /** The base's governing standard, from the engine's resolved
     *  style (local v1.26). Absent/null on older backends. */
    standard?: string | null;
  } | null;
  error: string | null;
}

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

interface Props {
  doc: MapDoc;
  apply: Apply;
  center: GeoCenter;
  onCenterChange: (c: GeoCenter) => void;
  extent: Extent;
  onExtentChange: (e: Extent) => void;
  style: GenStyle;
  onStyleChange: (s: GenStyle) => void;
  job: GenJobView | null;
  starting: boolean;
  onStart: () => void;
}

/** Numeric input that edits as text and commits on blur / Enter, so
 *  typing "49.24" never fights the controlled value mid-keystroke. */
function NumField({
  value,
  onCommit,
  testId,
  step,
  disabled,
}: {
  value: number;
  onCommit: (n: number) => void;
  testId: string;
  step?: number;
  disabled?: boolean;
}) {
  const [text, setText] = useState(String(value));
  const focused = useRef(false);
  useEffect(() => {
    if (!focused.current) setText(String(value));
  }, [value]);
  const commit = () => {
    const n = Number(text);
    if (Number.isFinite(n)) onCommit(n);
    else setText(String(value));
  };
  return (
    <Input
      type="number"
      step={step}
      value={text}
      disabled={disabled}
      data-testid={testId}
      onFocus={() => (focused.current = true)}
      onBlur={() => {
        focused.current = false;
        commit();
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
      }}
      onChange={(e) => setText(e.target.value)}
    />
  );
}

const STATUS_TEXT: Record<GenJobView["status"], string> = {
  queued: "排队中，马上开始…",
  running: "正在生成底图…",
  done: "生成完成，底图已放入图纸",
  error: "生成失败",
};

/**
 * Station-1 generation form (local v1.6): place search (Nominatim,
 * the same service the generator uses), centre + extent numeric
 * inputs (the left map's purple box is the same state) and style.
 * Scale / contour interval are document settings (doc.scale /
 * doc.contour_interval) edited only in the Inspector's 「地图设置」
 * block since v1.17 — generation reads them from the document.
 * Generation itself is a backend job; this panel only starts it and
 * renders its polled state.
 */
export default function GeneratePanel({
  doc,
  apply,
  center,
  onCenterChange,
  extent,
  onExtentChange,
  style,
  onStyleChange,
  job,
  starting,
  onStart,
}: Props) {
  const { t } = useLang();
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchMsg, setSearchMsg] = useState("");
  const running = starting || job?.status === "queued" || job?.status === "running";
  const paper = paperMm(extent, doc.scale);
  const lastLog = job ? [...job.log_tail].reverse().find((l) => l.trim()) : undefined;

  const doSearch = async () => {
    const q = query.trim();
    if (!q || searching) return;
    setSearching(true);
    setSearchMsg(t("正在搜索…"));
    try {
      const r = await fetch(
        `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(q)}`,
      );
      const data = (await r.json()) as Array<{ lat: string; lon: string; display_name: string }>;
      if (!data.length) {
        setSearchMsg(t("没找到这个地点，换个名字试试。"));
        return;
      }
      onCenterChange({ lat: Number(data[0].lat), lon: Number(data[0].lon) });
      setSearchMsg(t("已定位：{name}", { name: data[0].display_name }));
    } catch {
      setSearchMsg(t("搜索出错：网络不通或服务忙，请稍后再试，或直接填经纬度。"));
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="space-y-3" data-testid="generate-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Generate base</p>
        <h3 className="font-heading text-base font-semibold">{t("生成底图")}</h3>
        <p className="prose-hint mt-1 text-xs leading-relaxed text-slate-500">
          {t("在左侧地图上拖动紫色框选好范围（圆点移动、四角缩放），点生成；底图由内置生成引擎按 OpenStreetMap 与高程数据自动绘制，完成后直接落到图纸上。")}
        </p>
      </div>

      <div className="space-y-1">
        <Label className="text-xs text-slate-500">{t("地点搜索")}</Label>
        <div className="flex gap-1.5">
          <Input
            value={query}
            placeholder={t("如 Queen Elizabeth Park")}
            data-testid="gen-search-input"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void doSearch();
            }}
          />
          <Button variant="outline" size="icon" onClick={() => void doSearch()} disabled={searching} data-testid="gen-search-button" aria-label={t("搜索地点")}>
            {searching ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
          </Button>
        </div>
        {searchMsg && (
          <p className="text-[11px] leading-snug text-slate-400" data-testid="gen-search-msg">
            {searchMsg}
          </p>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">{t("中心纬度")}</Label>
          <NumField value={center.lat} step={0.0001} testId="gen-lat-input" onCommit={(n) => onCenterChange({ ...center, lat: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">{t("中心经度")}</Label>
          <NumField value={center.lon} step={0.0001} testId="gen-lon-input" onCommit={(n) => onCenterChange({ ...center, lon: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">{t("范围宽（米）")}</Label>
          <NumField value={Math.round(extent.w)} step={50} testId="gen-extent-w-input" onCommit={(n) => onExtentChange({ ...extent, w: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">{t("范围高（米）")}</Label>
          <NumField value={Math.round(extent.h)} step={50} testId="gen-extent-h-input" onCommit={(n) => onExtentChange({ ...extent, h: n })} />
        </div>
      </div>
      <p className="flex items-center gap-1 text-[11px] leading-snug text-slate-400" data-testid="gen-extent-info">
        <MapPin className="size-3 shrink-0" />
        {t("范围 {extent} · 1:{scale} 时图面约 {w} × {h} mm", { extent: formatExtent(extent), scale: doc.scale.toLocaleString(), w: paper.w, h: paper.h })}
      </p>

      <div className="space-y-1">
        <Label className="text-xs text-slate-500">{t("图式")}</Label>
        <Select value={style} onValueChange={(v) => onStyleChange(v as GenStyle)}>
          <SelectTrigger className="w-full" data-testid="gen-style-select">
            <SelectValue>
              {(v) => t(({ auto: "自动", forest: "林地", sprint: "短距离" })[v as GenStyle])}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="auto">{t("自动")}</SelectItem>
            <SelectItem value="forest">{t("林地")}</SelectItem>
            <SelectItem value="sprint">{t("短距离")}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {/* v1.17: 比例尺 / 等高距 no longer duplicated here — they are
          document settings edited in exactly one place, the
          Inspector's 「地图设置」 block (Lijian: 只留一组）. The
          extent info line above still shows the current 1:scale,
          and generation reads doc.scale / doc.contour_interval
          exactly as before. */}

      {/* v1.16: the 底图透明度 block no longer lives in the station-1
          generation panel (Lijian's red-pen marks) — it stays in the
          Inspector (stations 2/3) and the LayoutPanel (station 4). */}
      <Button className="w-full" disabled={running} onClick={onStart} data-testid="gen-start-button">
        {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
        {running ? t("生成中…") : t("生成底图")}
      </Button>
      <p className="prose-hint text-[11px] leading-snug text-slate-400">
        {t("生成需要联网抓取地图与高程数据，通常要一到三分钟，大范围会更久；生成期间可以切换工位，任务不会中断。")}
      </p>

      {job && (
        <div className="space-y-1.5 rounded-lg bg-slate-50 p-3" data-testid="gen-job-status" data-status={job.status}>
          <p className="text-xs font-medium text-slate-700">
            {t(STATUS_TEXT[job.status])}
            {(job.status === "running" || job.status === "queued") && (
              <span className="ml-1 font-mono text-slate-400">{t("已用 {n} 秒", { n: Math.round(job.elapsed_s) })}</span>
            )}
            {job.status === "done" && <span className="ml-1 font-mono text-slate-400">{t("用时 {n} 秒", { n: Math.round(job.elapsed_s) })}</span>}
          </p>
          {job.status === "error" && job.error && (
            <p className="text-xs leading-relaxed text-red-600" data-testid="gen-job-error">
              {job.error}
            </p>
          )}
          {(job.status === "running" || job.status === "queued") && lastLog && (
            <p className="truncate text-[11px] text-slate-400" data-testid="gen-job-progress">
              {lastLog}
            </p>
          )}
          {job.log_tail.length > 0 && (
            <pre className="max-h-28 overflow-y-auto whitespace-pre-wrap break-all text-[10px] leading-relaxed text-slate-400" data-testid="gen-job-log">
              {job.log_tail.join("\n")}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
