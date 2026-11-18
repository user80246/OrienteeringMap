import { Hand, Magnet, MousePointer2, Spline } from "lucide-react";
import { CourseSwatch, SymbolSwatch } from "@/components/MapSheet";
import { useLang } from "@/lib/i18n";
import { SURVEY_GROUPS, SYMBOL_BY_CODE, categoryName, symbolName } from "@/lib/symbols";
import type { ControlKind } from "@/lib/types";
import { cn } from "@/lib/utils";

export type Tool = "select" | "pan" | "nodes" | `sym:${string}` | `course:${ControlKind}`;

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
 * Left tool rail (Phase H; widened in the 2026-11-10 layout shift).
 * Two variants, one per drawing station:
 *  - "survey" （实勘修图）: the full symbol library grouped the way a
 *    surveyor thinks — 路径类 / 人工物类 / 水体类 / 植被地貌类 / 注记
 *    (SURVEY_GROUPS) — every map symbol exactly once;
 *  - "course" （线路设计）: just 选择/平移 and the three course tools.
 * Stations 1 and 4 show no rail at all (the canvas gets the width).
 * The rail tops the left column; the selection editor docks beneath
 * it (SelectionDock), so both variants are 224px wide — the Phase G
 * symbol-picker fields need ~Inspector width to stay usable. The rail
 * flexes (min-h-0 flex-1) so the dock can take its share below.
 */
export default function SymbolPalette({
  tool,
  onTool,
  variant,
  snapOn,
  onSnapChange,
}: {
  tool: Tool;
  onTool: (t: Tool) => void;
  variant: "survey" | "course";
  /** Object snapping (Phase K1, survey station): node drags and
   *  newly drawn points snap to nearby features' nodes/edges.
   *  Optional — only the survey rail renders the controls. */
  snapOn?: boolean;
  onSnapChange?: (v: boolean) => void;
}) {
  const { t } = useLang();
  return (
    <aside
      className={cn("flex min-h-0 w-56 shrink-0 flex-1 flex-col overflow-y-auto border-r border-slate-200 bg-white")}
      data-testid="symbol-palette"
      data-variant={variant}
    >
      <div className="grid grid-cols-2 gap-1 border-b border-slate-200 p-2">
        <ToolButton active={tool === "select"} onClick={() => onTool("select")} testId="tool-select">
          <MousePointer2 className="size-4 shrink-0" /> {t("选择")} <kbd className="ml-auto font-mono text-[10px] opacity-60">V</kbd>
        </ToolButton>
        <ToolButton active={tool === "pan"} onClick={() => onTool("pan")} testId="tool-pan">
          <Hand className="size-4 shrink-0" /> {t("平移")} <kbd className="ml-auto font-mono text-[10px] opacity-60">H</kbd>
        </ToolButton>
      </div>

      {variant === "survey" && (
        <div className="space-y-1 border-b border-slate-200 p-2">
          <ToolButton active={tool === "nodes"} onClick={() => onTool("nodes")} testId="tool-nodes">
            <Spline className="size-4 shrink-0" /> {t("节点编辑")} <kbd className="ml-auto font-mono text-[10px] opacity-60">N</kbd>
          </ToolButton>
          <label
            className="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 text-[12.5px] text-slate-700 hover:bg-slate-100"
            data-testid="snap-toggle-row"
          >
            <Magnet className="size-4 shrink-0 text-slate-500" /> {t("对象吸附")}
            <input
              type="checkbox"
              className="ml-auto size-4 accent-[#BE185D]"
              checked={snapOn ?? true}
              onChange={(e) => onSnapChange?.(e.target.checked)}
              data-testid="snap-toggle"
            />
          </label>
          {tool === "nodes" && (
            <p className="prose-hint px-1 pt-0.5 text-[11px] leading-snug text-slate-400">
              {t("先点选一条线或一个面：点边线插入节点 · 点节点删除 · 拖动节点移位。")}
            </p>
          )}
        </div>
      )}

      {variant === "course" && (
        <section className="p-2">
          <h3 className="mb-1.5 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-[#BE185D] uppercase">
            <span className="size-2 rounded-full bg-[#D9148C]" /> {t("路线设计")}
          </h3>
          <div className="space-y-0.5">
            {COURSE_TOOLS.map((c) => (
              <ToolButton key={c.kind} active={tool === `course:${c.kind}`} onClick={() => onTool(`course:${c.kind}`)} testId={`tool-course-${c.kind}`}>
                <span className="flex h-7 w-9 shrink-0 items-center justify-center rounded-sm bg-white ring-1 ring-slate-200">
                  <CourseSwatch kind={c.kind} />
                </span>
                {t(c.name)}
                <kbd className="ml-auto font-mono text-[10px] opacity-60">{c.key}</kbd>
              </ToolButton>
            ))}
          </div>
          <p className="prose-hint px-1 pt-2 text-[11px] leading-snug text-slate-400">{t("在画布上点击放置；选中后在左下方编辑，右侧说明表随输入自动更新。")}</p>
        </section>
      )}

      {variant === "survey" &&
        SURVEY_GROUPS.map((g) => (
          <section key={g.key} className="border-b border-slate-100 p-2 last:border-0">
            <h3 className="mb-1.5 flex items-center gap-2 px-1 text-[11px] font-semibold tracking-[0.12em] text-slate-500 uppercase">
              <span className="size-2 rounded-full" style={{ backgroundColor: g.color }} /> {categoryName(g.key)}
            </h3>
            <div className="space-y-0.5">
              {g.codes.map((code) => {
                const s = SYMBOL_BY_CODE[code];
                if (!s) return null;
                return (
                  <ToolButton key={code} active={tool === `sym:${code}`} onClick={() => onTool(`sym:${code}`)} testId={`tool-${code}`}>
                    <SymbolSwatch code={code} />
                    <span className="truncate">{symbolName(code)}</span>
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
