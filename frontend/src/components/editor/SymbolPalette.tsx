import { Hand, MousePointer2 } from "lucide-react";
import { CourseSwatch, SymbolSwatch } from "@/components/MapSheet";
import { CATEGORIES, SYMBOLS } from "@/lib/symbols";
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
        "flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left text-[13px] text-slate-700 transition-[background-color,box-shadow,color] duration-150",
        "hover:bg-slate-100 hover:text-slate-900",
        active && "bg-slate-900 text-white shadow-sm hover:bg-slate-900 hover:text-white",
      )}
    >
      {children}
    </button>
  );
}

export default function SymbolPalette({ tool, onTool }: { tool: Tool; onTool: (t: Tool) => void }) {
  return (
    <aside className="flex w-64 shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white" data-testid="symbol-palette">
      <div className="grid grid-cols-2 gap-1.5 border-b border-slate-200 p-3">
        <ToolButton active={tool === "select"} onClick={() => onTool("select")} testId="tool-select">
          <MousePointer2 className="size-4" /> 选择 <kbd className="ml-auto font-mono text-[10px] opacity-60">V</kbd>
        </ToolButton>
        <ToolButton active={tool === "pan"} onClick={() => onTool("pan")} testId="tool-pan">
          <Hand className="size-4" /> 平移 <kbd className="ml-auto font-mono text-[10px] opacity-60">H</kbd>
        </ToolButton>
      </div>

      <section className="border-b border-slate-200 p-3">
        <h3 className="mb-2 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-[#BE185D] uppercase">
          <span className="size-2 rounded-full bg-[#D9148C]" /> 路线设计
        </h3>
        <div className="space-y-0.5">
          {COURSE_TOOLS.map((c) => (
            <ToolButton key={c.kind} active={tool === `course:${c.kind}`} onClick={() => onTool(`course:${c.kind}`)} testId={`tool-course-${c.kind}`}>
              <span className="flex h-7 w-11 items-center justify-center rounded-sm bg-white ring-1 ring-slate-200">
                <CourseSwatch kind={c.kind} />
              </span>
              {c.name}
              <kbd className="ml-auto font-mono text-[10px] opacity-60">{c.key}</kbd>
            </ToolButton>
          ))}
        </div>
      </section>

      {CATEGORIES.map((cat) => (
        <section key={cat.key} className="border-b border-slate-100 p-3 last:border-0">
          <h3 className="mb-2 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-slate-500 uppercase">
            <span className="size-2 rounded-full" style={{ backgroundColor: cat.color }} /> {cat.name}
          </h3>
          <div className="space-y-0.5">
            {SYMBOLS.filter((s) => s.category === cat.key).map((s) => (
              <ToolButton key={s.code} active={tool === `sym:${s.code}`} onClick={() => onTool(`sym:${s.code}`)} testId={`tool-${s.code}`}>
                <SymbolSwatch code={s.code} />
                <span className="truncate">{s.name}</span>
                <span className="ml-auto font-mono text-[10px] opacity-60">{s.isom}</span>
              </ToolButton>
            ))}
          </div>
        </section>
      ))}
    </aside>
  );
}
