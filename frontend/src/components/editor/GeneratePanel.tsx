import { useEffect, useRef, useState } from "react";
import { Loader2, MapPin, Play, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SCALES } from "@/lib/symbols";
import {
  formatExtent,
  paperMm,
  type Extent,
  type GenStyle,
  type GeoCenter,
} from "@/lib/baseGen";
import { rescaleMapBody } from "@/lib/sheetOps";
import { baseNaturalOf, type MapDoc } from "@/lib/types";

export interface GenJobView {
  job_id: string;
  map_id: string;
  status: "queued" | "running" | "done" | "error";
  log_tail: string[];
  elapsed_s: number;
  result: {
    base_image: string;
    declination: number | null;
    scale: number;
    interval: number;
    /** Geographic anchor of the generated frame (local v1.7):
     *  field photos project through it. Absent on jobs from an
     *  older backend. */
    anchor?: import("@/lib/types").GeoAnchor | null;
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
 * inputs (the left map's purple box is the same state), style,
 * and the shared scale / contour-interval document settings.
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
    setSearchMsg("正在搜索…");
    try {
      const r = await fetch(
        `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(q)}`,
      );
      const data = (await r.json()) as Array<{ lat: string; lon: string; display_name: string }>;
      if (!data.length) {
        setSearchMsg("没找到这个地点，换个名字试试。");
        return;
      }
      onCenterChange({ lat: Number(data[0].lat), lon: Number(data[0].lon) });
      setSearchMsg(`已定位：${data[0].display_name}`);
    } catch {
      setSearchMsg("搜索出错：网络不通或服务忙，请稍后再试，或直接填经纬度。");
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="space-y-3" data-testid="generate-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Generate base</p>
        <h3 className="font-heading text-base font-semibold">生成底图</h3>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">
          在左侧地图上拖动紫色框选好范围（圆点移动、四角缩放），点生成；底图由内置生成引擎按
          OpenStreetMap 与高程数据自动绘制，完成后直接落到图纸上。
        </p>
      </div>

      <div className="space-y-1">
        <Label className="text-xs text-slate-500">地点搜索</Label>
        <div className="flex gap-1.5">
          <Input
            value={query}
            placeholder="如 Queen Elizabeth Park"
            data-testid="gen-search-input"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void doSearch();
            }}
          />
          <Button variant="outline" size="icon" onClick={() => void doSearch()} disabled={searching} data-testid="gen-search-button" aria-label="搜索地点">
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
          <Label className="text-xs text-slate-500">中心纬度</Label>
          <NumField value={center.lat} step={0.0001} testId="gen-lat-input" onCommit={(n) => onCenterChange({ ...center, lat: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">中心经度</Label>
          <NumField value={center.lon} step={0.0001} testId="gen-lon-input" onCommit={(n) => onCenterChange({ ...center, lon: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">范围宽（米）</Label>
          <NumField value={Math.round(extent.w)} step={50} testId="gen-extent-w-input" onCommit={(n) => onExtentChange({ ...extent, w: n })} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">范围高（米）</Label>
          <NumField value={Math.round(extent.h)} step={50} testId="gen-extent-h-input" onCommit={(n) => onExtentChange({ ...extent, h: n })} />
        </div>
      </div>
      <p className="flex items-center gap-1 text-[11px] leading-snug text-slate-400" data-testid="gen-extent-info">
        <MapPin className="size-3 shrink-0" />
        范围 {formatExtent(extent)} · 1:{doc.scale.toLocaleString()} 时图面约 {paper.w} × {paper.h} mm
      </p>

      <div className="space-y-1">
        <Label className="text-xs text-slate-500">图式</Label>
        <Select value={style} onValueChange={(v) => onStyleChange(v as GenStyle)}>
          <SelectTrigger className="w-full" data-testid="gen-style-select">
            <SelectValue>
              {(v) => ({ auto: "自动（按范围大小）", forest: "林地", sprint: "短距离" })[v as GenStyle]}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="auto">自动（按范围大小）</SelectItem>
            <SelectItem value="forest">林地</SelectItem>
            <SelectItem value="sprint">短距离</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <Label className="text-xs text-slate-500">比例尺（与地图设置共用）</Label>
          <Select value={String(doc.scale)} onValueChange={(v) => apply((d) => rescaleMapBody(d, Number(v), baseNaturalOf(d)))}>
            <SelectTrigger className="w-full" data-testid="gen-scale-select">
              <SelectValue>{(v) => `1:${Number(v).toLocaleString()}`}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {Array.from(new Set([...SCALES, doc.scale]))
                .sort((a, b) => a - b)
                .map((s) => (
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
            data-testid="gen-interval-input"
            onChange={(e) => {
              const v = Number(e.target.value);
              if (v > 0 && v <= 50) apply((d) => ({ ...d, contour_interval: v }), false);
            }}
          />
        </div>
      </div>

      {/* v1.14: always rendered, like the shared Inspector block —
          with no base image it is greyed out (slider disabled, value
          "—", hint 「本图无底图」) instead of disappearing. */}
      <div className={`space-y-2 border-t border-slate-100 pt-3 ${doc.base_image ? "" : "opacity-60"}`} data-testid="base-opacity-block">
        <div className="flex items-center justify-between text-xs">
          <Label className="text-slate-500">底图透明度</Label>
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
        {!doc.base_image && <p className="text-[11px] leading-snug text-slate-400">本图无底图</p>}
      </div>

      <Button className="w-full" disabled={running} onClick={onStart} data-testid="gen-start-button">
        {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
        {running ? "生成中…" : "生成底图"}
      </Button>
      <p className="text-[11px] leading-snug text-slate-400">
        生成需要联网抓取地图与高程数据，通常要一到三分钟，大范围会更久；生成期间可以切换工位，任务不会中断。
      </p>

      {job && (
        <div className="space-y-1.5 rounded-lg bg-slate-50 p-3" data-testid="gen-job-status" data-status={job.status}>
          <p className="text-xs font-medium text-slate-700">
            {STATUS_TEXT[job.status]}
            {(job.status === "running" || job.status === "queued") && (
              <span className="ml-1 font-mono text-slate-400">已用 {Math.round(job.elapsed_s)} 秒</span>
            )}
            {job.status === "done" && <span className="ml-1 font-mono text-slate-400">用时 {Math.round(job.elapsed_s)} 秒</span>}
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
