import type { Control } from "@/lib/types";
import { controlNumbers, courseLengthMeters, courseSequence, formatDistance, unitsToMeters } from "@/lib/course";
import { CourseSwatch } from "@/components/MapSheet";
import IofSymbol from "@/components/IofSymbol";
import { cellSymbolId, cellTextValue, type DescColumn } from "@/lib/iofDesc";
import { useDescMode } from "@/lib/descMode";
import { useLang } from "@/lib/i18n";
import { ArrowDown, ArrowUp } from "lucide-react";
import { cn } from "@/lib/utils";

interface Props {
  name: string;
  scale: number;
  controls: Control[];
  selectedId?: string | null;
  onSelect?: (id: string) => void;
  onMove?: (id: string, dir: -1 | 1) => void;
  compact?: boolean;
}

const COLS = ["c", "d", "e", "f", "g", "h"] as const;

/** One C-H cell in pictorial mode. Precedence (Phase G): the control's
 *  explicit palette-picked symbol id, then the vocab mapping, then the
 *  text (never a silently blank cell when data exists). Column F is the
 *  free-text dimension and always stays text. */
function PictorialCell({ control, col, compact }: { control: Control; col: DescColumn; compact?: boolean }) {
  const id = cellSymbolId(control, col);
  const text = cellTextValue(control, col);
  if (id) {
    return (
      <span className="inline-flex items-center justify-center" title={text || undefined}>
        <IofSymbol id={id} height={compact ? 14 : 25} />
      </span>
    );
  }
  return text ? <>{text}</> : null;
}

export default function DescriptionSheet({ name, scale, controls, selectedId, onSelect, onMove, compact }: Props) {
  const { t } = useLang();
  const [mode, setMode] = useDescMode();
  const pictorial = mode === "pictorial";
  const seq = courseSequence(controls);
  const nums = controlNumbers(controls);
  const length = courseLengthMeters(controls, scale);
  const finish = seq.find((c) => c.kind === "finish");
  const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
  const finishLeg =
    finish && lastBeforeFinish ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), scale) : null;
  // Compact density (Phase H): ~19px rows so the course-design station's
  // right column shows more controls without scrolling; the full-size
  // (print) variant keeps its 36px rows.
  const cell = cn(
    "border border-slate-900 text-center align-middle",
    compact ? "h-[19px] px-0.5 text-[10px] leading-none" : "h-9 px-1 text-sm",
  );
  const mids = seq.filter((c) => c.kind === "control");

  return (
    <div data-testid="control-desc-table" className="w-full">
      <div className="mb-2 flex items-center justify-end gap-1 print:hidden" data-testid="desc-mode-toggle">
        <span className="mr-0.5 text-[11px] text-slate-500">{t("说明表")}</span>
        {(
          [
            ["pictorial", "图形"],
            ["text", "文字"],
          ] as const
        ).map(([m, label]) => (
          <button
            key={m}
            type="button"
            data-testid={`desc-mode-${m}`}
            onClick={() => setMode(m)}
            className={cn(
              "rounded border px-2 py-0.5 text-[11px] transition-colors",
              mode === m
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-300 text-slate-600 hover:border-slate-500",
            )}
          >
            {t(label)}
          </button>
        ))}
      </div>
      <table className="w-full border-collapse bg-white text-slate-900">
        <tbody>
          <tr>
            <td colSpan={8} className={cn(cell, "font-heading font-bold")} data-testid="desc-map-name">
              {name}
            </td>
          </tr>
          <tr>
            <td colSpan={3} className={cn(cell, "font-semibold")}>
              {t("路线 A")}
            </td>
            <td colSpan={3} className={cn(cell, "font-mono font-semibold")} data-testid="desc-course-length">
              {formatDistance(length)}
            </td>
            <td colSpan={2} className={cn(cell, "font-mono")}>
              {t("{n} 点", { n: mids.length })}
            </td>
          </tr>
          <tr className="bg-slate-100 font-semibold">
            <td className={cell}>A</td>
            <td className={cell}>B</td>
            {COLS.map((k) => (
              <td key={k} className={cell}>
                {k.toUpperCase()}
              </td>
            ))}
          </tr>
          {seq.length === 0 && (
            <tr>
              <td colSpan={8} className={cn(cell, "text-slate-500")} data-testid="desc-empty">
                {t("在画布上放置起点、检查点和终点后自动生成")}
              </td>
            </tr>
          )}
          {seq.map((c) => {
            if (c.kind === "finish") return null;
            const selected = c.id === selectedId;
            return (
              <tr
                key={c.id}
                data-testid={`desc-row-${c.kind === "start" ? "start" : nums[c.id]}`}
                onClick={() => onSelect?.(c.id)}
                className={cn(
                  onSelect && "cursor-pointer transition-colors duration-150 hover:bg-pink-50",
                  selected && "bg-pink-100",
                )}
              >
                {c.kind === "start" ? (
                  <>
                    <td className={cell}>
                      <span className="inline-flex justify-center">
                        {pictorial ? <IofSymbol id="start" height={compact ? 13 : 24} /> : <CourseSwatch kind="start" />}
                      </span>
                    </td>
                    <td colSpan={7} className={cn(cell, "text-left font-medium")}>
                      {t("起点")}
                    </td>
                  </>
                ) : (
                  <>
                    <td className={cn(cell, "font-heading font-bold")}>
                      <span className="inline-flex items-center gap-0.5">
                        {nums[c.id]}
                        {onMove && (
                          <span className="ml-1 inline-flex flex-col print:hidden">
                            <button
                              type="button"
                              aria-label={t("上移")}
                              data-testid={`desc-move-up-${nums[c.id]}`}
                              className="text-slate-400 hover:text-slate-900"
                              onClick={(e) => {
                                e.stopPropagation();
                                onMove(c.id, -1);
                              }}
                            >
                              <ArrowUp className="size-3" />
                            </button>
                            <button
                              type="button"
                              aria-label={t("下移")}
                              data-testid={`desc-move-down-${nums[c.id]}`}
                              className="text-slate-400 hover:text-slate-900"
                              onClick={(e) => {
                                e.stopPropagation();
                                onMove(c.id, 1);
                              }}
                            >
                              <ArrowDown className="size-3" />
                            </button>
                          </span>
                        )}
                      </span>
                    </td>
                    <td className={cn(cell, "font-mono")}>{c.code ?? ""}</td>
                    {COLS.map((k) => (
                      <td key={k} className={cell}>
                        {pictorial ? <PictorialCell control={c} col={k} compact={compact} /> : cellTextValue(c, k)}
                      </td>
                    ))}
                  </>
                )}
              </tr>
            );
          })}
          {finish && (
            <tr data-testid="desc-row-finish">
              <td colSpan={8} className={cn(cell, "font-medium")}>
                {pictorial ? (
                  <span className="inline-flex items-center gap-2">
                    <IofSymbol id="14.1" height={compact ? 9 : 15} />
                    {t("导航至终点")} {finishLeg !== null ? `${Math.round(finishLeg)} m` : ""}
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-2">
                    <span className="tracking-widest">○ - - - - ◎</span>
                    {t("导航至终点")} {finishLeg !== null ? `${Math.round(finishLeg)} m` : ""}
                  </span>
                )}
              </td>
            </tr>
          )}
        </tbody>
      </table>
      {pictorial && (
        <p className="mt-1 text-[10px] leading-snug text-slate-500">
          {t("图形符号 © 2006–2008 Peter Golde（Purple Pen），依 BSD 条款使用，源数据 symbols.xml 经转换；无图形符号的选项以文字显示。")}
        </p>
      )}
    </div>
  );
}
