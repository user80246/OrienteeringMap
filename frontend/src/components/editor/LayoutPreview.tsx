import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { DESC_TABLE_W, MapStatic, layoutDescBlockH, layoutDescOrigin, layoutInfoLines, layoutOrgAnchor, layoutTitleAnchor, pathD } from "@/components/MapSheet";
import { contentBBox, rescaleMapBody, snapToStandardScale } from "@/lib/sheetOps";
import { baseNaturalOf, hasLayoutContent, layoutOf, type BaseNatural, type MapDoc, type Pt } from "@/lib/types";
import { useLang } from "@/lib/i18n";
import { cn } from "@/lib/utils";

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

interface Props {
  doc: MapDoc;
  apply: Apply;
  /** Push one undo snapshot — called once when a logo drag starts. */
  onBeginDrag: () => void;
  /** Whole-sheet geometry ops (station 4): the map-body drag-resize
   *  routes through here, like paper swap / rotation — it rewrites
   *  the base placement, so the layer-snapshot undo history does
   *  not apply (local v1.25). */
  onSheetOp: (fn: (d: MapDoc) => MapDoc) => void;
  /** The underlay's live natural size, for placement maths. */
  baseNatural: BaseNatural | null;
  /** Drag-resize snap-to-standard-scales toggle (LayoutPanel owns
   *  the checkbox, the Editor owns the state). */
  snapScale: boolean;
  selSponsor: string | null;
  onSelSponsor: (id: string | null) => void;
  /** Whiteout brush mode (Phase I): while on, the preview takes brush
   *  strokes instead of logo drags. Toggled from LayoutPanel. */
  brushMode: boolean;
  onBrushModeChange: (v: boolean) => void;
  /** Brush radius in sheet units; the size slider lives in LayoutPanel. */
  brushRadius: number;
  /** Sheet zoom, 1 = fit to window (v1.8: every station zooms). Owned
   *  by the Editor so the header zoom controls drive it too. */
  zoom: number;
  onZoomChange: (z: number) => void;
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));
const round3 = (n: number) => Math.round(n * 1000) / 1000;
const round1 = (n: number) => Math.round(n * 10) / 10;

/**
 * Station 4 preview: the finished sheet at true paper aspect (MapStatic
 * with the layout layer). Sponsor logos are NOT drawn by the SVG here
 * (hideSponsorLogos) — they are HTML overlays at the exact same geometry
 * (centre at x/y fractions of the sheet, height = 5.5% of the sheet
 * height × scale, width from the stored aspect), so what prints is what
 * you see, and the overlays can be dragged. Dragging writes through the
 * same apply/autosave path as every other edit, with one history entry
 * per drag. Logo positions are fractions of the WHOLE sheet — the
 * whitened border brushed clear with the whiteout brush (Phase I) is
 * prime logo space, so the drag range deliberately stays the full
 * sheet, and the overlays always sit above the whiteout.
 *
 * The whiteout itself is rendered by MapSheet (the whiteout layer in
 * MapLayers: after all map content, before the layout furniture), so
 * this preview — like every station and every export — shows it as-is.
 * Brush mode adds a drawing overlay in the same sheet coordinate
 * system: press and drag to paint a stroke; the in-progress stroke is
 * drawn with the exact same smooth white path (Catmull-Rom + round
 * caps/joins) it will be stored as, so the edge the mapper sees while
 * brushing is the edge that prints. Releasing the pointer commits the
 * stroke through apply/autosave; undo/clear live in LayoutPanel.
 */
export default function LayoutPreview({ doc, apply, onBeginDrag, onSheetOp, baseNatural, snapScale, selSponsor, onSelSponsor, brushMode, onBrushModeChange, brushRadius, zoom, onZoomChange }: Props) {
  const { t } = useLang();
  const wrapRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  // ---- sheet zoom (v1.8) ----
  // Layout-based zoom: the sheet wrap gets a real pixel width
  // (fit width × zoom) inside the scroll container, so every
  // pointer handler — brush, logo drag, block drag — keeps working
  // unchanged: they all convert through the wrap's bounding rect,
  // which simply grows. fitW mirrors the old CSS fit rule
  // (min(100%, (100svh - 190px) * aspect)) measured in pixels.
  const [fitW, setFitW] = useState(0);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const measure = () => {
      const byHeight = (window.innerHeight - 190) * (doc.width / doc.height);
      setFitW(Math.max(120, Math.min(el.clientWidth - 40, byHeight)));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    window.addEventListener("resize", measure);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [doc.width, doc.height]);

  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const onZoomRef = useRef(onZoomChange);
  onZoomRef.current = onZoomChange;
  const anchorRef = useRef<{ fx: number; fy: number; cx: number; cy: number } | null>(null);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const wrap = wrapRef.current;
      if (wrap) {
        const r = wrap.getBoundingClientRect();
        anchorRef.current = {
          fx: (e.clientX - r.left) / Math.max(1, r.width),
          fy: (e.clientY - r.top) / Math.max(1, r.height),
          cx: e.clientX,
          cy: e.clientY,
        };
      }
      onZoomRef.current(Math.min(5, Math.max(0.4, zoomRef.current * Math.exp(-e.deltaY * 0.0015))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);
  // After a wheel zoom, scroll so the sheet point that was under
  // the cursor stays under the cursor.
  useEffect(() => {
    const a = anchorRef.current;
    const sc = scrollRef.current;
    const wrap = wrapRef.current;
    if (!a || !sc || !wrap) return;
    anchorRef.current = null;
    const r = wrap.getBoundingClientRect();
    sc.scrollLeft += r.left + a.fx * r.width - a.cx;
    sc.scrollTop += r.top + a.fy * r.height - a.cy;
  }, [zoom]);
  const dragId = useRef<string | null>(null);
  const layout = layoutOf(doc);
  const logos = layout.sponsors.filter((s) => s.logo);

  // ---- whiteout brush state (Phase I) ----
  const [stroke, setStrokeState] = useState<Pt[] | null>(null);
  const strokeRef = useRef<Pt[] | null>(null);
  const [cursor, setCursor] = useState<Pt | null>(null);
  const drawingRef = useRef(false);
  const setStroke = (s: Pt[] | null) => {
    strokeRef.current = s;
    setStrokeState(s);
  };
  useEffect(() => {
    if (!brushMode) {
      setStroke(null);
      setCursor(null);
      drawingRef.current = false;
    }
  }, [brushMode]);

  const toSheet = (e: { clientX: number; clientY: number }): Pt | null => {
    const el = wrapRef.current;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    return [
      round1(Math.min(doc.width, Math.max(0, ((e.clientX - r.left) / r.width) * doc.width))),
      round1(Math.min(doc.height, Math.max(0, ((e.clientY - r.top) / r.height) * doc.height))),
    ];
  };

  // ---- map-body drag-resize (local v1.25) ----
  // Lijian: a generated base map often sits small on the finished
  // sheet — the mapper grabs a corner of the map body and pulls it
  // bigger. Dragging a corner IS an explicit scale change (his
  // standing rule: scale may only ever change deliberately, never
  // silently): every move routes through rescaleMapBody, so the
  // scale value, the scale bar and the footer line update in
  // lockstep, and a live chip next to the corner shows the scale
  // being dragged through. rescaleMapBody scales rigidly about the
  // sheet centre, so the drag factor is the pointer's distance
  // from the sheet centre relative to its distance at grab time —
  // the corner then tracks the pointer radially. With snapping on,
  // scales within 3% of a standard stop land exactly on it.
  const nat = baseNatural ?? baseNaturalOf(doc);
  const bodyBox = contentBBox(doc, nat);
  type BodyCorner = "nw" | "ne" | "sw" | "se";
  const bodyDrag = useRef<{ corner: BodyCorner; startDist: number; startScale: number } | null>(null);
  const [bodyDragUi, setBodyDragUi] = useState<{ corner: BodyCorner; scale: number; snapped: boolean } | null>(null);
  const toSheetRaw = (e: { clientX: number; clientY: number }): Pt | null => {
    const el = wrapRef.current;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    return [((e.clientX - r.left) / r.width) * doc.width, ((e.clientY - r.top) / r.height) * doc.height];
  };
  const startBodyDrag = (corner: BodyCorner) => (e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = toSheetRaw(e);
    if (!p) return;
    const d0 = Math.hypot(p[0] - doc.width / 2, p[1] - doc.height / 2);
    bodyDrag.current = { corner, startDist: Math.max(24, d0), startScale: doc.scale };
    setBodyDragUi({ corner, scale: doc.scale, snapped: false });
  };
  const moveBodyDrag = (e: React.PointerEvent) => {
    const d = bodyDrag.current;
    if (!d) return;
    const p = toSheetRaw(e);
    if (!p) return;
    const dist = Math.max(24, Math.hypot(p[0] - doc.width / 2, p[1] - doc.height / 2));
    const raw = Math.min(40000, Math.max(800, (d.startScale * d.startDist) / dist));
    const snappedVal = snapScale ? snapToStandardScale(raw) : null;
    const target = snappedVal ?? Math.round(raw);
    setBodyDragUi({ corner: d.corner, scale: target, snapped: snappedVal !== null });
    if (target !== doc.scale) onSheetOp((dd) => rescaleMapBody(dd, target, nat));
  };
  const endBodyDrag = () => {
    const d = bodyDrag.current;
    bodyDrag.current = null;
    setBodyDragUi(null);
    if (d && doc.scale !== d.startScale) {
      toast.success(t("图体已缩放，比例尺更新为 1:{scale}（比例尺数值、比例条与页脚已同步）", { scale: doc.scale.toLocaleString() }));
    }
  };
  const bodyCornerPt = (c: BodyCorner): Pt =>
    !bodyBox
      ? [0, 0]
      : c === "nw"
        ? [bodyBox.minX, bodyBox.minY]
        : c === "ne"
          ? [bodyBox.maxX, bodyBox.minY]
          : c === "sw"
            ? [bodyBox.minX, bodyBox.maxY]
            : [bodyBox.maxX, bodyBox.maxY];

  const commitStroke = () => {
    const pts = strokeRef.current;
    setStroke(null);
    drawingRef.current = false;
    if (!pts || pts.length === 0) return;
    const radius = brushRadius;
    apply((d) => ({ ...d, whiteout_strokes: [...(d.whiteout_strokes ?? []), { points: pts, radius }] }));
  };

  // Esc leaves brush mode (a half-drawn stroke is dropped, not committed).
  useEffect(() => {
    if (!brushMode) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable) return;
      if (e.key === "Escape") {
        setStroke(null);
        drawingRef.current = false;
        onBrushModeChange(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [brushMode, onBrushModeChange]);

  const onBrushPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = toSheet(e);
    if (!p) return;
    drawingRef.current = true;
    setStroke([p]);
  };
  const onBrushPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const p = toSheet(e);
    if (!p) return;
    setCursor(p);
    if (!drawingRef.current) return;
    const cur = strokeRef.current;
    if (!cur) return;
    const last = cur[cur.length - 1];
    // Sample densely enough for the spline to stay silky, sparsely
    // enough to keep the stored stroke compact (~2 sheet units).
    if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= 2) setStroke([...cur, p]);
  };
  const onBrushPointerUp = () => {
    if (drawingRef.current) commitStroke();
  };

  // ---- draggable layout blocks (Phase J): title block + desc table
  // + organizer block ----
  // Same drag-and-drop model as the sponsor logos ("drag to where
  // there is space, drop to paste in place"): panel inputs generate
  // the content live; positioning happens here on the sheet and is
  // stored as layout fractions (title_pos / desc_pos / org_pos),
  // rendered by LayoutLayer from the same geometry helpers — print
  // included. The organizer handle overlays the bottom credit row
  // while org_pos is null (via layoutOrgAnchor's default); the first
  // drag pins org_pos and the block leaves the credit row.
  const [selBlock, setSelBlock] = useState<"title" | "desc" | "org" | null>(null);
  const blockDrag = useRef<{ kind: "title" | "desc" | "org"; offX: number; offY: number } | null>(null);
  const fracOf = (e: { clientX: number; clientY: number }) => {
    const el = wrapRef.current;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  };
  const startBlock = (kind: "title" | "desc" | "org") => (e: React.PointerEvent) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const f = fracOf(e);
    if (!f) return;
    const anchor =
      kind === "title" ? layoutTitleAnchor(doc) : kind === "desc" ? layoutDescOrigin(doc) : layoutOrgAnchor(doc);
    const cur = { x: anchor.x / doc.width, y: anchor.y / doc.height };
    blockDrag.current = { kind, offX: f.x - cur.x, offY: f.y - cur.y };
    onBeginDrag();
    setSelBlock(kind);
    onSelSponsor(null);
  };
  const moveBlock = (e: React.PointerEvent) => {
    const d = blockDrag.current;
    if (!d) return;
    const f = fracOf(e);
    if (!f) return;
    let x = f.x - d.offX;
    let y = f.y - d.offY;
    if (d.kind === "title") {
      x = Math.min(0.92, Math.max(0.08, x));
      y = Math.min(0.98, Math.max(0.01, y));
    } else if (d.kind === "org") {
      x = Math.min(0.95, Math.max(0.05, x));
      y = Math.min(0.99, Math.max(0.01, y));
    } else {
      x = Math.min(1 - DESC_TABLE_W / doc.width, Math.max(0, x));
      y = Math.min(1 - layoutDescBlockH(doc) / doc.height, Math.max(0, y));
    }
    const pos = { x: round3(x), y: round3(y) };
    apply(
      (dd) => ({
        ...dd,
        layout: { ...layoutOf(dd), ...(d.kind === "title" ? { title_pos: pos } : d.kind === "desc" ? { desc_pos: pos } : { org_pos: pos }) },
      }),
      false,
    );
  };
  const endBlock = () => (blockDrag.current = null);
  const ta = layoutTitleAnchor(doc);
  const descO = layoutDescOrigin(doc);
  const descBlockH = layoutDescBlockH(doc);
  const titleHandleW = Math.min(doc.width * 0.66, 560);
  const orgA = layoutOrgAnchor(doc);
  const orgHandleW = Math.min(doc.width * 0.7, 60 + `主办：${layout.organizer.trim()}`.length * 14);
  const showBlocks = hasLayoutContent(layout);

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
      ref={scrollRef}
      className="relative min-w-0 flex-1 overflow-auto bg-slate-200 max-md:h-[42svh] max-md:flex-none"
      style={{ backgroundImage: "radial-gradient(#94a3b8 0.8px, transparent 0.8px)", backgroundSize: "18px 18px" }}
      data-testid="layout-preview-scroll"
    >
      <div className="flex min-h-full w-max min-w-full flex-col items-center justify-center gap-3 p-5">
        <div
          ref={wrapRef}
          className="relative shrink-0 shadow-[0_12px_28px_rgba(15,23,42,0.28)]"
          style={{
            width:
              fitW > 0
                ? `${Math.round(fitW * zoom)}px`
                : `min(100%, calc((100svh - 190px) * ${doc.width / doc.height}))`,
          }}
          data-testid="layout-preview"
        >
          <MapStatic map={doc} showLayout hideSponsorLogos className="block h-auto w-full" />
          {bodyBox && !brushMode && (
            <div
              data-testid="layout-body-outline"
              className="pointer-events-none absolute rounded-[2px] outline-1 outline-dashed outline-[#D9148C]/50"
              style={{
                left: `${(bodyBox.minX / doc.width) * 100}%`,
                top: `${(bodyBox.minY / doc.height) * 100}%`,
                width: `${((bodyBox.maxX - bodyBox.minX) / doc.width) * 100}%`,
                height: `${((bodyBox.maxY - bodyBox.minY) / doc.height) * 100}%`,
              }}
            />
          )}
          {bodyBox &&
            !brushMode &&
            (["nw", "ne", "sw", "se"] as const).map((corner) => {
              const [hx, hy] = bodyCornerPt(corner);
              return (
                <div
                  key={corner}
                  role="button"
                  aria-label={t("图体缩放手柄（拖动改比例尺）")}
                  title={t("拖动缩放图体 — 拖动即改比例尺，数值、比例条与页脚同步更新")}
                  data-testid={`layout-body-handle-${corner}`}
                  onPointerDown={startBodyDrag(corner)}
                  onPointerMove={moveBodyDrag}
                  onPointerUp={endBodyDrag}
                  onPointerCancel={endBodyDrag}
                  className="absolute z-10 flex touch-none items-center justify-center"
                  style={{
                    left: `${(hx / doc.width) * 100}%`,
                    top: `${(hy / doc.height) * 100}%`,
                    width: 34,
                    height: 34,
                    transform: "translate(-50%, -50%)",
                    cursor: corner === "nw" || corner === "se" ? "nwse-resize" : "nesw-resize",
                  }}
                >
                  <span
                    className={cn(
                      "pointer-events-none block h-3.5 w-3.5 rounded-[4px] border-2 bg-white shadow",
                      bodyDragUi?.corner === corner ? "border-[#D9148C] ring-2 ring-[#D9148C]/40" : "border-[#D9148C]/70",
                    )}
                  />
                </div>
              );
            })}
          {bodyDragUi && bodyBox && (
            <div
              data-testid="layout-body-scale-chip"
              data-snapped={bodyDragUi.snapped || undefined}
              className={cn(
                "pointer-events-none absolute z-20 rounded-full px-3 py-1 font-mono text-xs font-semibold whitespace-nowrap shadow-lg",
                bodyDragUi.snapped ? "bg-[#D9148C] text-white" : "bg-slate-900/85 text-white",
              )}
              style={{
                left: `${(bodyCornerPt(bodyDragUi.corner)[0] / doc.width) * 100}%`,
                top: `${(bodyCornerPt(bodyDragUi.corner)[1] / doc.height) * 100}%`,
                transform: "translate(-50%, -190%)",
              }}
            >
              {`1:${bodyDragUi.scale.toLocaleString()}`}
              {bodyDragUi.snapped ? ` · ${t("标准档")}` : ""}
            </div>
          )}
          {showBlocks && (
            <div
              role="button"
              aria-label={t("标题块（可拖动）")}
              title={t("标题块 — 拖到任意空位放下定位")}
              data-testid="layout-title-handle"
              data-selected={selBlock === "title" || undefined}
              onPointerDown={startBlock("title")}
              onPointerMove={moveBlock}
              onPointerUp={endBlock}
              onPointerCancel={endBlock}
              className={cn(
                "absolute -translate-x-1/2 cursor-move touch-none rounded-sm",
                selBlock === "title" && "outline-2 outline-dashed outline-[#D9148C]",
                brushMode && "pointer-events-none",
              )}
              style={{
                left: `${(ta.x / doc.width) * 100}%`,
                top: `${((ta.y - 42) / doc.height) * 100}%`,
                width: `${(titleHandleW / doc.width) * 100}%`,
                height: `${(88 / doc.height) * 100}%`,
              }}
            />
          )}
          {showBlocks && (layout.show_desc || layoutInfoLines(doc).length > 0) && (
            <div
              role="button"
              aria-label={t("检查点说明表（可拖动）")}
              title={t("说明表 — 拖到任意空位放下定位（赛事信息随之）")}
              data-testid="layout-desc-handle"
              data-selected={selBlock === "desc" || undefined}
              onPointerDown={startBlock("desc")}
              onPointerMove={moveBlock}
              onPointerUp={endBlock}
              onPointerCancel={endBlock}
              className={cn(
                "absolute cursor-move touch-none rounded-sm",
                selBlock === "desc" && "outline-2 outline-dashed outline-[#D9148C]",
                brushMode && "pointer-events-none",
              )}
              style={{
                left: `${(descO.x / doc.width) * 100}%`,
                top: `${(descO.y / doc.height) * 100}%`,
                width: `${(DESC_TABLE_W / doc.width) * 100}%`,
                height: `${(descBlockH / doc.height) * 100}%`,
              }}
            />
          )}
          {showBlocks && layout.organizer.trim() && (
            <div
              role="button"
              aria-label={t("主办单位（可拖动）")}
              title={layout.org_pos ? t("主办单位 — 拖到任意空位放下定位") : t("主办单位 — 现在跟随底部，拖动即可定位到任意空位")}
              data-testid="layout-org-handle"
              data-selected={selBlock === "org" || undefined}
              onPointerDown={startBlock("org")}
              onPointerMove={moveBlock}
              onPointerUp={endBlock}
              onPointerCancel={endBlock}
              className={cn(
                "absolute -translate-x-1/2 -translate-y-1/2 cursor-move touch-none rounded-sm",
                selBlock === "org" && "outline-2 outline-dashed outline-[#D9148C]",
                brushMode && "pointer-events-none",
              )}
              style={{
                left: `${(orgA.x / doc.width) * 100}%`,
                top: `${(orgA.y / doc.height) * 100}%`,
                width: `${(orgHandleW / doc.width) * 100}%`,
                height: `${(36 / doc.height) * 100}%`,
              }}
            />
          )}
          {logos.map((s) => (
            <div
              key={s.id}
              role="button"
              aria-label={t("赞助徽标 {name}", { name: s.name || "" })}
              title={s.name || t("赞助徽标")}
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
                brushMode && "pointer-events-none",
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

          {brushMode && (
            <svg
              viewBox={`0 0 ${doc.width} ${doc.height}`}
              className="absolute inset-0 h-full w-full touch-none"
              style={{ cursor: "none" }}
              onPointerDown={onBrushPointerDown}
              onPointerMove={onBrushPointerMove}
              onPointerUp={onBrushPointerUp}
              onPointerCancel={onBrushPointerUp}
              onPointerLeave={() => setCursor(null)}
              data-testid="whiteout-draw-overlay"
            >
              {/* The in-progress stroke, rendered exactly as it will be
                  stored: white smooth path, round caps/joins. */}
              {stroke && stroke.length === 1 && (
                <circle cx={stroke[0][0]} cy={stroke[0][1]} r={brushRadius} fill="#fff" pointerEvents="none" data-testid="whiteout-draft" />
              )}
              {stroke && stroke.length >= 2 && (
                <path
                  d={pathD(stroke, false, true)}
                  fill="none"
                  stroke="#fff"
                  strokeWidth={brushRadius * 2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  pointerEvents="none"
                  data-testid="whiteout-draft"
                />
              )}
              {/* Brush cursor: the true brush footprint. */}
              {cursor && (
                <circle
                  cx={cursor[0]}
                  cy={cursor[1]}
                  r={brushRadius}
                  fill="#fff"
                  fillOpacity={0.25}
                  stroke="#64748b"
                  strokeWidth={1.2}
                  strokeDasharray="5 4"
                  pointerEvents="none"
                  data-testid="whiteout-cursor"
                />
              )}
            </svg>
          )}
        </div>
        <p
          className="rounded-lg border border-white/60 bg-white/75 px-3.5 py-2 text-xs text-slate-700 shadow-md backdrop-blur-md"
          data-testid="layout-preview-hint"
          // v1.25: cap the hint at the sheet's own width. As a flex
          // item in the w-max column its unwrapped max-content width
          // otherwise dictates the column width (~950 px), which on a
          // phone pushes the 350 px sheet off-screen to the right —
          // the corner handles included. Wrapping at the sheet width
          // keeps the sheet centred at every zoom.
          style={fitW > 0 ? { maxWidth: `${Math.round(fitW * zoom)}px` } : undefined}
        >
          {brushMode
            ? t("刷白修边：在图上按住拖动即可把笔迹处刷白 · 笔尖大小在右侧面板调 · Esc 退出 · 刷过头了用右侧「撤销上一笔」")
            : t("成品图预览（真实纸面比例）· 标题块、说明表、主办单位、徽标都可拖到任意空位放下定位 · 拖图体四角可缩放图体（比例尺同步更新）· 顶栏「打印出图」即按此版面出图")}
        </p>
      </div>
    </div>
  );
}
