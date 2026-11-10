import type { Control } from "@/lib/types";
import { controlNumbers, courseLengthMeters, courseSequence, formatDistance, unitsToMeters } from "@/lib/course";
import { CourseSwatch } from "@/components/MapSheet";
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

export default function DescriptionSheet({ name, scale, controls, selectedId, onSelect, onMove, compact }: Props) {
  const seq = courseSequence(controls);
  const nums = controlNumbers(controls);
  const length = courseLengthMeters(controls, scale);
  const finish = seq.find((c) => c.kind === "finish");
  const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
  const finishLeg =
    finish && lastBeforeFinish ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), scale) : null;
  const cell = cn("border border-slate-900 text-center align-middle", compact ? "h-7 px-0.5 text-[11px]" : "h-9 px-1 text-sm");
  const mids = seq.filter((c) => c.kind === "control");

  return (
    <div data-testid="control-desc-table" className="w-full">
      <table className="w-full border-collapse bg-white text-slate-900">
        <tbody>
          <tr>
            <td colSpan={8} className={cn(cell, "font-heading font-bold")} data-testid="desc-map-name">
              {name}
            </td>
          </tr>
          <tr>
            <td colSpan={3} className={cn(cell, "font-semibold")}>
              路线 A
            </td>
            <td colSpan={3} className={cn(cell, "font-mono font-semibold")} data-testid="desc-course-length">
              {formatDistance(length)}
            </td>
            <td colSpan={2} className={cn(cell, "font-mono")}>
              {mids.length} 点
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
                在画布上放置起点、检查点和终点后自动生成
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
                        <CourseSwatch kind="start" />
                      </span>
                    </td>
                    <td colSpan={7} className={cn(cell, "text-left font-medium")}>
                      起点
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
                              aria-label="上移"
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
                              aria-label="下移"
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
                        {c[k]}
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
                <span className="inline-flex items-center gap-2">
                  <span className="tracking-widest">○ - - - - ◎</span>
                  导航至终点 {finishLeg !== null ? `${Math.round(finishLeg)} m` : ""}
                </span>
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
