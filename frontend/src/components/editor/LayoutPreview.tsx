import { useRef } from "react";
import { MapStatic } from "@/components/MapSheet";
import { layoutOf, type MapDoc } from "@/lib/types";
import { cn } from "@/lib/utils";

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

interface Props {
  doc: MapDoc;
  apply: Apply;
  /** Push one undo snapshot — called once when a logo drag starts. */
  onBeginDrag: () => void;
  selSponsor: string | null;
  onSelSponsor: (id: string | null) => void;
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));
const round3 = (n: number) => Math.round(n * 1000) / 1000;

/**
 * Station 4 preview: the finished sheet at true paper aspect (MapStatic
 * with the layout layer). Sponsor logos are NOT drawn by the SVG here
 * (hideSponsorLogos) — they are HTML overlays at the exact same geometry
 * (centre at x/y fractions of the sheet, height = 5.5% of the sheet
 * height × scale, width from the stored aspect), so what prints is what
 * you see, and the overlays can be dragged. Dragging writes through the
 * same apply/autosave path as every other edit, with one history entry
 * per drag.
 */
export default function LayoutPreview({ doc, apply, onBeginDrag, selSponsor, onSelSponsor }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const dragId = useRef<string | null>(null);
  const layout = layoutOf(doc);
  const logos = layout.sponsors.filter((s) => s.logo);

  const moveTo = (e: React.PointerEvent) => {
    const id = dragId.current;
    const el = wrapRef.current;
    if (!id || !el) return;
    const r = el.getBoundingClientRect();
    const x = round3(clamp01((e.clientX - r.left) / r.width));
    const y = round3(clamp01((e.clientY - r.top) / r.height));
    apply((d) => {
      const l = layoutOf(d);
      return { ...d, layout: { ...l, sponsors: l.sponsors.map((s) => (s.id === id ? { ...s, x, y } : s)) } };
    }, false);
  };

  return (
    <div
      className="relative min-w-0 flex-1 overflow-auto bg-slate-200"
      style={{ backgroundImage: "radial-gradient(#94a3b8 0.8px, transparent 0.8px)", backgroundSize: "18px 18px" }}
      data-testid="layout-preview-scroll"
    >
      <div className="flex min-h-full flex-col items-center justify-center gap-3 p-5">
        <div
          ref={wrapRef}
          className="relative shadow-[0_12px_28px_rgba(15,23,42,0.28)]"
          style={{ width: `min(100%, calc((100svh - 190px) * ${doc.width / doc.height}))` }}
          data-testid="layout-preview"
        >
          <MapStatic map={doc} showLayout hideSponsorLogos className="block h-auto w-full" />
          {logos.map((s) => (
            <div
              key={s.id}
              role="button"
              aria-label={`赞助徽标 ${s.name || ""}`}
              title={s.name || "赞助徽标"}
              data-testid={`layout-logo-${s.id}`}
              data-selected={selSponsor === s.id || undefined}
              onPointerDown={(e) => {
                e.preventDefault();
                e.currentTarget.setPointerCapture(e.pointerId);
                onSelSponsor(s.id);
                onBeginDrag();
                dragId.current = s.id;
              }}
              onPointerMove={moveTo}
              onPointerUp={() => (dragId.current = null)}
              onPointerCancel={() => (dragId.current = null)}
              className={cn(
                "absolute -translate-x-1/2 -translate-y-1/2 cursor-move touch-none",
                selSponsor === s.id && "outline-2 outline-dashed outline-[#D9148C]",
              )}
              style={{
                left: `${s.x * 100}%`,
                top: `${s.y * 100}%`,
                height: `${s.scale * 5.5}%`,
                aspectRatio: String(s.aspect),
              }}
            >
              <img src={s.logo as string} alt="" draggable={false} className="pointer-events-none h-full w-full object-contain" />
            </div>
          ))}
        </div>
        <p className="rounded-lg border border-white/60 bg-white/75 px-3.5 py-2 text-xs text-slate-700 shadow-md backdrop-blur-md" data-testid="layout-preview-hint">
          成品图预览（真实纸面比例）· 拖动徽标调整位置，大小在右侧面板调 · 顶栏「打印出图」即按此版面出图
        </p>
      </div>
    </div>
  );
}
