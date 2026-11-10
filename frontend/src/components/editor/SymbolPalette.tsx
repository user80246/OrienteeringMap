import { Hand, MousePointer2 } from "lucide-react";
import { CourseSwatch, SymbolSwatch } from "@/components/MapSheet";
import { SURVEY_GROUPS, SYMBOL_BY_CODE } from "@/lib/symbols";
import type { ControlKind } from "@/lib/types";
import { cn } from "@/lib/utils";

export type Tool = "select" | "pan" | `sym:${string}` | `course:${ControlKind}`;

const COURSE_TOOLS: { kind: ControlKind; name: string; key: string }[] = [
  { kind: "start", name: "起点", key: "S" },
  { kind: "control", name: "检查点", key: "C" },
  { kind: "finish", name: "终点", key: "F" },
];

function ToolButton({
  active,
  onClick,
  testId,
  children,
}: {
  active: boolean;
  onClick: () => void;
  testId: string;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={testId}
      data-active={active || undefined}
      className={cn(
        "flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-[12.5px] text-slate-700 transition-[background-color,box-shadow,color] duration-150",
        "hover:bg-slate-100 hover:text-slate-900",
        active && "bg-slate-900 text-white shadow-sm hover:bg-slate-900 hover:text-white",
      )}
    >
      {children}
    </button>
  );
}

/**
 * Left tool rail (Phase H). Two variants, one per drawing station:
 *  - "survey" （实勘修图）: the full symbol library grouped the way a
 *    surveyor thinks — 路径类 / 人工物类 / 水体类 / 植被地貌类 / 注记
 *    (SURVEY_GROUPS) — every map symbol exactly once;
 *  - "course" （线路设计）: just 选择/平移 and the three course tools.
 * Stations 1 and 4 show no rail at all (the canvas gets the width).
 * The rail is deliberately slim (~208 / ~176 px): panels yield to the map.
 */
export default function SymbolPalette({
  tool,
  onTool,
  variant,
}: {
  tool: Tool;
  onTool: (t: Tool) => void;
  variant: "survey" | "course";
}) {
  return (
    <aside
      className={cn("flex shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white", variant === "survey" ? "w-52" : "w-44")}
      data-testid="symbol-palette"
      data-variant={variant}
    >
      <div className="grid grid-cols-2 gap-1 border-b border-slate-200 p-2">
        <ToolButton active={tool === "select"} onClick={() => onTool("select")} testId="tool-select">
          <MousePointer2 className="size-4 shrink-0" /> 选择 <kbd className="ml-auto font-mono text-[10px] opacity-60">V</kbd>
        </ToolButton>
        <ToolButton active={tool === "pan"} onClick={() => onTool("pan")} testId="tool-pan">
          <Hand className="size-4 shrink-0" /> 平移 <kbd className="ml-auto font-mono text-[10px] opacity-60">H</kbd>
        </ToolButton>
      </div>

      {variant === "course" && (
        <section className="p-2">
          <h3 className="mb-1.5 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-[#BE185D] uppercase">
            <span className="size-2 rounded-full bg-[#D9148C]" /> 路线设计
          </h3>
          <div className="space-y-0.5">
            {COURSE_TOOLS.map((c) => (
              <ToolButton key={c.kind} active={tool === `course:${c.kind}`} onClick={() => onTool(`course:${c.kind}`)} testId={`tool-course-${c.kind}`}>
                <span className="flex h-7 w-9 shrink-0 items-center justify-center rounded-sm bg-white ring-1 ring-slate-200">
                  <CourseSwatch kind={c.kind} />
                </span>
                {c.name}
                <kbd className="ml-auto font-mono text-[10px] opacity-60">{c.key}</kbd>
              </ToolButton>
            ))}
          </div>
          <p className="px-1 pt-2 text-[11px] leading-snug text-slate-400">在画布上点击放置；说明表在右侧编辑。</p>
        </section>
      )}

      {variant === "survey" &&
        SURVEY_GROUPS.map((g) => (
          <section key={g.key} className="border-b border-slate-100 p-2 last:border-0">
            <h3 className="mb-1.5 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-slate-500 uppercase">
              <span className="size-2 rounded-full" style={{ backgroundColor: g.color }} /> {g.name}
            </h3>
            <div className="space-y-0.5">
              {g.codes.map((code) => {
                const s = SYMBOL_BY_CODE[code];
                if (!s) return null;
                return (
                  <ToolButton key={code} active={tool === `sym:${code}`} onClick={() => onTool(`sym:${code}`)} testId={`tool-${code}`}>
                    <SymbolSwatch code={code} />
                    <span className="truncate">{s.name}</span>
                    <span className="ml-auto font-mono text-[10px] opacity-60">{s.isom}</span>
                  </ToolButton>
                );
              })}
            </div>
          </section>
        ))}
    </aside>
  );
}
