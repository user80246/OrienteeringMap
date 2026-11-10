import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft, Check, CloudOff, Download, Loader2, Maximize, Minus, Plus, Printer, Redo2, Undo2,
} from "lucide-react";
import { MapDefs, MapLayers, MapStatic, FeatureShape, baseTransformOf, pathD } from "@/components/MapSheet";
import DescriptionSheet from "@/components/DescriptionSheet";
import SymbolPalette, { type Tool } from "@/components/editor/SymbolPalette";
import Inspector, { type Sel } from "@/components/editor/Inspector";
import StationStepper, { type Station } from "@/components/editor/StationStepper";
import LayoutPanel from "@/components/editor/LayoutPanel";
import LayoutPreview from "@/components/editor/LayoutPreview";
import { Button, buttonVariants } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { apiGet, apiPut } from "@/lib/api";
import { cleanDraftPoints, draftMinPoints, nextControlCode, U_PER_MM } from "@/lib/course";
import { exportPdf, exportPng, exportSvg, fileToDataUrl } from "@/lib/exportImage";
import { SYMBOL_BY_CODE } from "@/lib/symbols";
import {
  DEFAULT_LAYOUT,
  IDENTITY_BASE_TRANSFORM,
  hasLayoutContent,
  layoutOf,
  type Control,
  type ControlKind,
  type Feature,
  type MapDoc,
  type MapUpdate,
  type Pt,
} from "@/lib/types";
import { cn } from "@/lib/utils";

type Act =
  | { mode: "pan"; sx: number; sy: number; vx: number; vy: number }
  | { mode: "move"; sel: Sel; last: Pt; moved: boolean }
  | { mode: "vertex"; fid: string; idx: number; moved: boolean }
  | { mode: "draw"; sx: number; sy: number; freehand: boolean }
  | { mode: "base"; last: Pt };

interface Snapshot {
  features: Feature[];
  controls: Control[];
}
interface View {
  x: number;
  y: number;
  k: number;
}

const SKY = "#0EA5E9";
const COURSE_NAMES: Record<ControlKind, string> = { start: "起点", control: "检查点", finish: "终点" };
const SHORTCUTS: Record<string, Tool> = {
  v: "select",
  h: "pan",
  s: "course:start",
  c: "course:control",
  f: "course:finish",
};

const toUpdate = (d: MapDoc): MapUpdate => ({
  name: d.name.trim() || "未命名地图",
  description: d.description,
  scale: d.scale,
  contour_interval: d.contour_interval,
  base_opacity: d.base_opacity,
  base_visible: d.base_visible,
  base_transform: d.base_transform ?? IDENTITY_BASE_TRANSFORM,
  layout: layoutOf(d),
  whiteout_strokes: d.whiteout_strokes ?? [],
  features: d.features,
  controls: d.controls,
});
const round = (n: number) => Math.round(n * 10) / 10;
const clamp = (n: number, a: number, b: number) => Math.min(b, Math.max(a, n));
/** Out-of-paper guard (gap #7): keep a point inside the sheet (stop at edge). */
const clampPt = (p: Pt, w: number, h: number): Pt => [round(clamp(p[0], 0, w)), round(clamp(p[1], 0, h))];

function toolHint(tool: Tool): string {
  if (tool === "select") return "点击选择对象并拖动移动 · 拖动空白处平移 · Delete 删除";
  if (tool === "pan") return "拖动平移画布 · 滚轮缩放";
  if (tool.startsWith("course:")) return `点击放置${COURSE_NAMES[tool.slice(7) as ControlKind]} · 拖动已有点调整位置`;
  const def = SYMBOL_BY_CODE[tool.slice(4)];
  if (!def) return "";
  if (def.kind === "point") return `点击放置「${def.name}」`;
  if (def.kind === "text") return "点击放置文字注记，在右侧修改文字";
  return `「${def.name}」：单击逐点绘制，或按住拖动自由绘制 · 双击 / Enter 完成 · Esc 取消`;
}

export default function Editor() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const mapQ = useQuery({
    queryKey: ["map", id],
    queryFn: () => apiGet<MapDoc>(`/maps/${id}`),
    retry: false,
    refetchOnWindowFocus: false,
  });

  const [doc, setDoc] = useState<MapDoc | null>(null);
  const docRef = useRef<MapDoc | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [selected, setSelected] = useState<Sel | null>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 0.5 });
  const viewRef = useRef(view);
  viewRef.current = view;
  const [draft, setDraftState] = useState<Pt[] | null>(null);
  const draftRef = useRef<Pt[] | null>(null);
  const [cursor, setCursor] = useState<Pt | null>(null);
  // Pipeline station (Phase H): 1 制作地图 / 2 实勘修图 / 3 线路设计 /
  // 4 版面设计. Session-level only; switching is free (no gating) and
  // printing works from every station.
  const [station, setStationState] = useState<Station>(1);
  const [selSponsor, setSelSponsor] = useState<string | null>(null);
  const [brushMode, setBrushMode] = useState(false);
  const [brushRadius, setBrushRadius] = useState(26);
  // Base-map calibration mode (gap #2): while on, canvas drags move the
  // underlay instead of drawing/panning. Toggled from the Inspector 底图 tab.
  const [baseAdjust, setBaseAdjust] = useState(false);
  // Natural pixel size of the underlay, needed to draw the calibration frame
  // (the rendered rect depends on the SVG meet fit). Null until loaded.
  const [baseNatural, setBaseNatural] = useState<{ w: number; h: number } | null>(null);
  const [saveState, setSaveState] = useState<"saved" | "pending" | "saving" | "error">("saved");
  const [version, setVersion] = useState(0);
  const past = useRef<Snapshot[]>([]);
  const future = useRef<Snapshot[]>([]);
  const act = useRef<Act | null>(null);
  const spaceRef = useRef(false);
  const [panning, setPanning] = useState(false);
  const svgRef = useRef<SVGSVGElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const printSvgRef = useRef<SVGSVGElement>(null);

  const setDraft = (d: Pt[] | null) => {
    draftRef.current = d;
    setDraftState(d);
  };

  const fit = () => {
    const el = wrapRef.current;
    const d = docRef.current;
    if (!el || !d) return;
    const r = el.getBoundingClientRect();
    const k = Math.max(0.05, Math.min((r.width - 64) / d.width, (r.height - 64) / d.height));
    setView({ k, x: (r.width - d.width * k) / 2, y: (r.height - d.height * k) / 2 });
  };

  // Load the fetched map into local editing state exactly once per map id.
  useEffect(() => {
    if (mapQ.data && docRef.current?.id !== mapQ.data.id) {
      docRef.current = mapQ.data;
      setDoc(mapQ.data);
      past.current = [];
      future.current = [];
      requestAnimationFrame(fit);
    }
  }, [mapQ.data]);

  // ---- mutations -------------------------------------------------------
  const save = useMutation({
    mutationFn: (d: MapDoc) => apiPut<MapDoc>(`/maps/${d.id}`, toUpdate(d)),
    onMutate: () => setSaveState("saving"),
    onSuccess: () => {
      setSaveState((s) => (s === "saving" ? "saved" : s));
      qc.invalidateQueries({ queryKey: ["maps"] });
    },
    onError: () => {
      setSaveState("error");
      toast.error("保存失败，请检查网络");
    },
  });

  useEffect(() => {
    if (version === 0) return;
    setSaveState("pending");
    const t = setTimeout(() => {
      if (docRef.current) save.mutate(docRef.current);
    }, 1200);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (saveState !== "saved") e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [saveState]);

  const saveNow = async () => {
    if (docRef.current) await save.mutateAsync(docRef.current).catch(() => undefined);
  };

  const replaceDoc = (next: MapDoc) => {
    docRef.current = next;
    setDoc(next);
    setVersion((v) => v + 1);
  };

  const uploadBase = useMutation({
    mutationFn: async (file: File) => {
      const dataUrl = await fileToDataUrl(file);
      return apiPut<MapDoc>(`/maps/${id}/base-image`, { base_image: dataUrl });
    },
    onSuccess: (m) => {
      const d = docRef.current;
      // A new underlay starts from the legacy full-sheet fit: the previous
      // image's calibration must not leak onto a different image.
      if (d) replaceDoc({ ...d, base_image: m.base_image, base_visible: true, base_transform: IDENTITY_BASE_TRANSFORM });
      qc.invalidateQueries({ queryKey: ["maps"] });
      toast.success("底图已上传，可调整透明度、位置与大小后开始描绘");
    },
    onError: () => toast.error("底图上传失败"),
  });
  const removeBase = useMutation({
    mutationFn: () => apiPut<MapDoc>(`/maps/${id}/base-image`, { base_image: null }),
    onSuccess: () => {
      const d = docRef.current;
      if (d) {
        const next = { ...d, base_image: null };
        docRef.current = next;
        setDoc(next);
      }
      qc.invalidateQueries({ queryKey: ["maps"] });
      toast.success("底图已移除");
    },
  });

  // ---- editing primitives ---------------------------------------------
  const pushHistory = () => {
    const d = docRef.current;
    if (!d) return;
    past.current.push({ features: d.features, controls: d.controls });
    if (past.current.length > 200) past.current.shift();
    future.current = [];
  };

  const apply = (fn: (d: MapDoc) => MapDoc, record = true) => {
    const d = docRef.current;
    if (!d) return;
    if (record) pushHistory();
    replaceDoc(fn(d));
  };

  const restore = (from: React.MutableRefObject<Snapshot[]>, to: React.MutableRefObject<Snapshot[]>) => {
    const d = docRef.current;
    const snap = from.current.pop();
    if (!d || !snap) return;
    to.current.push({ features: d.features, controls: d.controls });
    replaceDoc({ ...d, ...snap });
    setSelected(null);
  };
  const undo = () => restore(past, future);
  const redo = () => restore(future, past);

  const changeTool = (t: Tool) => {
    setDraft(null);
    setTool(t);
  };

  const toggleBaseAdjust = (v: boolean) => {
    if (v) setDraft(null);
    setBaseAdjust(v);
  };

  // Track the underlay's natural size for the calibration frame overlay.
  useEffect(() => {
    const src = doc?.base_image;
    if (!src) {
      setBaseNatural(null);
      return;
    }
    let live = true;
    const img = new Image();
    img.onload = () => {
      if (live) setBaseNatural({ w: img.naturalWidth, h: img.naturalHeight });
    };
    img.src = src;
    return () => {
      live = false;
    };
  }, [doc?.base_image]);

  const select = (s: Sel | null) => {
    setSelected(s);
  };

  const setStation = (s: Station) => {
    setDraft(null);
    if (s !== 1) setBaseAdjust(false);
    if (s !== 4) setBrushMode(false);
    setStationState(s);
  };

  const addFeature = (symbol: string, points: Pt[], text: string | null = null) => {
    const d0 = docRef.current;
    const pts = d0 ? points.map((p) => clampPt(p, d0.width, d0.height)) : points;
    const f: Feature = { id: crypto.randomUUID(), symbol, points: pts, text };
    apply((d) => ({ ...d, features: [...d.features, f] }));
    return f;
  };

  const addControl = (kind: ControlKind, p0: Pt) => {
    const d = docRef.current;
    if (!d) return;
    const p = clampPt(p0, d.width, d.height);
    const existing = kind !== "control" ? d.controls.find((c) => c.kind === kind) : undefined;
    if (existing) {
      apply((dd) => ({ ...dd, controls: dd.controls.map((c) => (c.id === existing.id ? { ...c, x: p[0], y: p[1] } : c)) }));
      select({ type: "control", id: existing.id });
      return;
    }
    const c: Control = {
      id: crypto.randomUUID(),
      kind,
      x: p[0],
      y: p[1],
      code: kind === "control" ? nextControlCode(d.controls) : null,
      c: "",
      d: "",
      e: "",
      f: "",
      g: "",
      h: "",
    };
    apply((dd) => ({ ...dd, controls: [...dd.controls, c] }));
    select({ type: "control", id: c.id });
  };

  const deleteSelected = () => {
    if (!selected) return;
    apply((d) =>
      selected.type === "feature"
        ? { ...d, features: d.features.filter((f) => f.id !== selected.id) }
        : { ...d, controls: d.controls.filter((c) => c.id !== selected.id) },
    );
    setSelected(null);
  };

  const moveControl = (cid: string, dir: -1 | 1) => {
    apply((d) => {
      const arr = [...d.controls];
      const i = arr.findIndex((c) => c.id === cid);
      let j = i + dir;
      while (j >= 0 && j < arr.length && arr[j].kind !== "control") j += dir;
      if (i < 0 || j < 0 || j >= arr.length) return d;
      [arr[i], arr[j]] = [arr[j], arr[i]];
      return { ...d, controls: arr };
    });
  };

  const finishDraft = () => {
    const pts = draftRef.current;
    setDraft(null);
    if (!pts || !tool.startsWith("sym:")) return;
    const code = tool.slice(4);
    const def = SYMBOL_BY_CODE[code];
    const clean = cleanDraftPoints(pts, 2 / viewRef.current.k);
    const min = def ? draftMinPoints(def.kind) : 2;
    if (clean.length < min) {
      toast(`「${def?.name}」至少需要 ${min} 个节点`);
      return;
    }
    const f = addFeature(code, clean);
    setSelected({ type: "feature", id: f.id });
  };

  // ---- pointer handling ------------------------------------------------
  const toWorld = (e: { clientX: number; clientY: number }): Pt => {
    const r = svgRef.current?.getBoundingClientRect();
    const v = viewRef.current;
    if (!r) return [0, 0];
    return [round((e.clientX - r.left - v.x) / v.k), round((e.clientY - r.top - v.y) / v.k)];
  };

  const startPan = (e: React.PointerEvent) => {
    act.current = { mode: "pan", sx: e.clientX, sy: e.clientY, vx: viewRef.current.x, vy: viewRef.current.y };
    setPanning(true);
  };

  const onPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const d = docRef.current;
    if (!d) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = toWorld(e);
    const target = e.target as Element;
    const fid = target.closest("[data-fid]")?.getAttribute("data-fid") ?? null;
    const cid = target.closest("[data-cid]")?.getAttribute("data-cid") ?? null;
    const vidx = target.closest("[data-vidx]")?.getAttribute("data-vidx") ?? null;

    if (e.button === 1 || tool === "pan" || spaceRef.current) return startPan(e);
    if (e.button !== 0) return;

    // Base-map calibration (gap #2): in adjust mode a left-drag moves the
    // underlay; drawing/selection are suspended until the mode is toggled off.
    if (baseAdjust && d.base_image) {
      act.current = { mode: "base", last: p };
      return;
    }

    if (tool === "select") {
      if (vidx !== null && selected?.type === "feature") {
        act.current = { mode: "vertex", fid: selected.id, idx: Number(vidx), moved: false };
        return;
      }
      if (cid || fid) {
        const sel: Sel = cid ? { type: "control", id: cid } : { type: "feature", id: fid as string };
        select(sel);
        act.current = { mode: "move", sel, last: p, moved: false };
        return;
      }
      setSelected(null);
      return startPan(e);
    }

    if (tool.startsWith("course:")) {
      if (cid) {
        const sel: Sel = { type: "control", id: cid };
        select(sel);
        act.current = { mode: "move", sel, last: p, moved: false };
        return;
      }
      addControl(tool.slice(7) as ControlKind, p);
      return;
    }

    const code = tool.slice(4);
    const def = SYMBOL_BY_CODE[code];
    if (!def) return;
    if (def.kind === "point") {
      addFeature(code, [p]);
      return;
    }
    if (def.kind === "text") {
      const f = addFeature(code, [p], "地名");
      select({ type: "feature", id: f.id });
      return;
    }
    setDraft([...(draftRef.current ?? []), clampPt(p, d.width, d.height)]);
    act.current = { mode: "draw", sx: e.clientX, sy: e.clientY, freehand: false };
  };

  const onPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const p = toWorld(e);
    if (draftRef.current) setCursor(p);
    const a = act.current;
    if (!a) return;
    if (a.mode === "pan") {
      setView((v) => ({ ...v, x: a.vx + e.clientX - a.sx, y: a.vy + e.clientY - a.sy }));
    } else if (a.mode === "base") {
      // The render transform's translation is outermost, so the sheet-unit
      // pointer delta is exactly the dx/dy delta (see baseImageTransform).
      const dx = p[0] - a.last[0];
      const dy = p[1] - a.last[1];
      if (!dx && !dy) return;
      a.last = p;
      apply((d) => {
        const bt = d.base_transform ?? IDENTITY_BASE_TRANSFORM;
        return { ...d, base_transform: { ...bt, dx: round(bt.dx + dx), dy: round(bt.dy + dy) } };
      }, false);
    } else if (a.mode === "move") {
      const d0 = docRef.current;
      if (!d0) return;
      // Out-of-paper guard (gap #7): clamp the delta by the object's bounding
      // box so the whole object stops at the sheet edge instead of distorting
      // or sliding off. `last` advances only by the clamped delta.
      const objPts: Pt[] =
        a.sel.type === "feature"
          ? (d0.features.find((f) => f.id === a.sel.id)?.points ?? [])
          : (() => {
              const c = d0.controls.find((cc) => cc.id === a.sel.id);
              return c ? [[c.x, c.y] as Pt] : [];
            })();
      if (objPts.length === 0) return;
      const minX = Math.min(...objPts.map((q) => q[0]));
      const maxX = Math.max(...objPts.map((q) => q[0]));
      const minY = Math.min(...objPts.map((q) => q[1]));
      const maxY = Math.max(...objPts.map((q) => q[1]));
      const dx = clamp(p[0] - a.last[0], -minX, d0.width - maxX);
      const dy = clamp(p[1] - a.last[1], -minY, d0.height - maxY);
      if (!dx && !dy) return;
      if (!a.moved) {
        pushHistory();
        a.moved = true;
      }
      a.last = [a.last[0] + dx, a.last[1] + dy];
      apply(
        (d) =>
          a.sel.type === "feature"
            ? {
                ...d,
                features: d.features.map((f) =>
                  f.id === a.sel.id ? { ...f, points: f.points.map(([x, y]) => [round(x + dx), round(y + dy)] as Pt) } : f,
                ),
              }
            : { ...d, controls: d.controls.map((c) => (c.id === a.sel.id ? { ...c, x: round(c.x + dx), y: round(c.y + dy) } : c)) },
        false,
      );
    } else if (a.mode === "vertex") {
      if (!a.moved) {
        pushHistory();
        a.moved = true;
      }
      apply(
        (d) => ({
          ...d,
          features: d.features.map((f) =>
            f.id === a.fid ? { ...f, points: f.points.map((pt, i) => (i === a.idx ? clampPt(p, d.width, d.height) : pt)) } : f,
          ),
        }),
        false,
      );
    } else if (a.mode === "draw") {
      if (!a.freehand && Math.hypot(e.clientX - a.sx, e.clientY - a.sy) > 6) a.freehand = true;
      const cur = draftRef.current;
      const d0 = docRef.current;
      if (a.freehand && cur && d0) {
        const cp = clampPt(p, d0.width, d0.height);
        const last = cur[cur.length - 1];
        if (!last || Math.hypot(cp[0] - last[0], cp[1] - last[1]) * viewRef.current.k > 6) setDraft([...cur, cp]);
      }
    }
  };

  const onPointerUp = () => {
    const a = act.current;
    act.current = null;
    setPanning(false);
    if (a?.mode === "draw" && a.freehand) finishDraft();
  };

  // Wheel zoom around the cursor (non-passive so the page never scrolls).
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const zoomAt = (factor: number, sx: number, sy: number) =>
    setView((v) => {
      const k = clamp(v.k * factor, 0.05, 12);
      const wx = (sx - v.x) / v.k;
      const wy = (sy - v.y) / v.k;
      return { k, x: sx - wx * k, y: sy - wy * k };
    });
  const zoomCenter = (factor: number) => {
    const r = wrapRef.current?.getBoundingClientRect();
    if (r) zoomAt(factor, r.width / 2, r.height / 2);
  };

  // Keyboard shortcuts — rebinds every render so handlers see fresh state.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable;
      const mod = e.ctrlKey || e.metaKey;
      const k = e.key.toLowerCase();
      if (mod && k === "s") {
        e.preventDefault();
        void saveNow();
        return;
      }
      if (typing) return;
      if (mod && k === "z") {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
        return;
      }
      if (mod && k === "y") {
        e.preventDefault();
        redo();
        return;
      }
      if (mod) return;
      if (e.key === " ") {
        spaceRef.current = true;
        e.preventDefault();
        return;
      }
      if (e.key === "Enter") return finishDraft();
      if (e.key === "Escape") {
        if (draftRef.current) setDraft(null);
        else if (baseAdjust) setBaseAdjust(false);
        else setSelected(null);
        return;
      }
      if (e.key === "Delete" || e.key === "Backspace") return deleteSelected();
      if (k === "+" || k === "=") return zoomCenter(1.25);
      if (k === "-") return zoomCenter(0.8);
      if (k === "0") return fit();
      if (SHORTCUTS[k]) changeTool(SHORTCUTS[k]);
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === " ") spaceRef.current = false;
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKeyUp);
    };
  });

  const doExport = async (fmt: "png" | "svg" | "pdf") => {
    const svg = printSvgRef.current;
    if (!svg || !doc) return;
    try {
      if (fmt === "png") await exportPng(svg, `${doc.name}.png`);
      else if (fmt === "pdf") await exportPdf(svg, doc, `${doc.name}.pdf`);
      else exportSvg(svg, `${doc.name}.svg`);
      toast.success(`已导出 ${fmt.toUpperCase()}`);
    } catch {
      toast.error("导出失败");
    }
  };

  const goBack = async () => {
    if (saveState !== "saved") await saveNow();
    navigate("/maps");
  };

  // ---- render helpers --------------------------------------------------
  const docLayout = doc ? layoutOf(doc) : DEFAULT_LAYOUT;
  const layoutActive = hasLayoutContent(docLayout);
  const k = view.k;
  const selFeature = selected?.type === "feature" ? doc?.features.find((f) => f.id === selected.id) : undefined;
  const selControl = selected?.type === "control" ? doc?.controls.find((c) => c.id === selected.id) : undefined;
  const draftCode = tool.startsWith("sym:") ? tool.slice(4) : null;
  const draftDef = draftCode ? SYMBOL_BY_CODE[draftCode] : undefined;
  const cursorStyle = panning
    ? "grabbing"
    : baseAdjust
      ? "move"
      : tool === "pan"
        ? "grab"
        : tool === "select"
          ? "default"
          : "crosshair";

  // Calibration frame (gap #2): the underlay's rendered rect. Starts from the
  // legacy meet fit inside the sheet, then applies the same transform the
  // renderer uses: T(dx, dy) ∘ S(scale about the sheet centre).
  const baseFrame = (() => {
    if (!baseAdjust || !doc?.base_image || !baseNatural) return null;
    const bt = baseTransformOf(doc);
    const fit = Math.min(doc.width / baseNatural.w, doc.height / baseNatural.h);
    const w0 = baseNatural.w * fit;
    const h0 = baseNatural.h * fit;
    const x0 = (doc.width - w0) / 2;
    const y0 = (doc.height - h0) / 2;
    const cx = doc.width / 2;
    const cy = doc.height / 2;
    return {
      x: cx + (x0 - cx) * bt.scale + bt.dx,
      y: cy + (y0 - cy) * bt.scale + bt.dy,
      w: w0 * bt.scale,
      h: h0 * bt.scale,
    };
  })();

  return (
    <>
      <div className="flex h-svh flex-col overflow-hidden bg-slate-100 print:hidden">
        <header className="z-20 flex h-14 shrink-0 items-center gap-2 border-b border-slate-200 bg-white px-3">
          <Button variant="ghost" size="icon" onClick={goBack} aria-label="返回" data-testid="editor-back-button">
            <ArrowLeft className="size-4" />
          </Button>
          <div className="h-6 w-px bg-slate-200" />
          <input
            value={doc?.name ?? ""}
            onChange={(e) => apply((d) => ({ ...d, name: e.target.value.slice(0, 80) }), false)}
            placeholder="地图名称"
            className="w-44 rounded-md bg-transparent px-2 py-1 font-heading text-[15px] font-semibold text-slate-900 transition-[background-color,box-shadow] duration-150 outline-none hover:bg-slate-100 focus:bg-white focus:ring-2 focus:ring-pink-200 xl:w-56"
            data-testid="editor-map-name-input"
          />
          {doc && (
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600" data-testid="editor-scale-badge">
              1:{doc.scale.toLocaleString()}
            </span>
          )}
          <span
            className={cn(
              "ml-1 inline-flex items-center gap-1 text-xs",
              saveState === "error" ? "text-red-600" : saveState === "saved" ? "text-emerald-600" : "text-slate-500",
            )}
            data-testid="save-status"
            data-state={saveState}
          >
            {saveState === "saved" && <><Check className="size-3.5" />已保存</>}
            {saveState === "pending" && "未保存"}
            {saveState === "saving" && <><Loader2 className="size-3.5 animate-spin" />保存中…</>}
            {saveState === "error" && <><CloudOff className="size-3.5" />保存失败</>}
          </span>

          <div className="mx-auto shrink-0">
            <StationStepper station={station} onStation={setStation} />
          </div>

          <div className="ml-auto flex items-center gap-1">
            <Button variant="ghost" size="icon-sm" onClick={undo} disabled={past.current.length === 0} aria-label="撤销" data-testid="undo-button">
              <Undo2 className="size-4" />
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={redo} disabled={future.current.length === 0} aria-label="重做" data-testid="redo-button">
              <Redo2 className="size-4" />
            </Button>
            <div className="mx-1 h-6 w-px bg-slate-200" />
            <Button variant="ghost" size="icon-sm" onClick={() => zoomCenter(0.8)} aria-label="缩小" data-testid="canvas-zoom-out">
              <Minus className="size-4" />
            </Button>
            <span className="w-12 text-center font-mono text-xs text-slate-600" data-testid="canvas-zoom-level">
              {Math.round(k * 100)}%
            </span>
            <Button variant="ghost" size="icon-sm" onClick={() => zoomCenter(1.25)} aria-label="放大" data-testid="canvas-zoom-in">
              <Plus className="size-4" />
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={fit} aria-label="适应窗口" data-testid="canvas-zoom-fit">
              <Maximize className="size-4" />
            </Button>
            <div className="mx-1 h-6 w-px bg-slate-200" />
            <DropdownMenu>
              <DropdownMenuTrigger render={<Button variant="outline" size="sm" data-testid="export-menu-button" disabled={!doc} />}>
                <Download className="size-4" /> 导出
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => doExport("png")} data-testid="export-png-btn">
                  PNG 图片（高清）
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => doExport("svg")} data-testid="export-svg-btn">
                  SVG 矢量
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => doExport("pdf")} data-testid="export-pdf-btn">
                  PDF 文档（打印版）
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button size="sm" onClick={() => window.print()} disabled={!doc} data-testid="print-button">
              <Printer className="size-4" /> 打印出图
            </Button>
          </div>
        </header>

        <div className="flex min-h-0 flex-1">
          {station === 2 && <SymbolPalette tool={tool} onTool={changeTool} variant="survey" />}
          {station === 3 && <SymbolPalette tool={tool} onTool={changeTool} variant="course" />}

          {station === 4 && doc ? (
            <LayoutPreview doc={doc} apply={apply} onBeginDrag={() => pushHistory()} selSponsor={selSponsor} onSelSponsor={setSelSponsor} brushMode={brushMode} onBrushModeChange={setBrushMode} brushRadius={brushRadius} />
          ) : (
          <div
            ref={wrapRef}
            className="relative min-w-0 flex-1 overflow-hidden bg-slate-200"
            style={{ backgroundImage: "radial-gradient(#94a3b8 0.8px, transparent 0.8px)", backgroundSize: "18px 18px" }}
            data-testid="canvas-viewport"
          >
            <svg
              ref={svgRef}
              className="absolute inset-0 h-full w-full touch-none select-none"
              style={{ cursor: cursorStyle }}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
              onPointerCancel={onPointerUp}
              onPointerLeave={() => setCursor(null)}
              onDoubleClick={() => draftRef.current && finishDraft()}
              data-testid="map-canvas"
            >
              <MapDefs uid="ed" />
              {doc && (
                <g transform={`translate(${view.x} ${view.y}) scale(${k})`}>
                  <rect width={doc.width} height={doc.height} fill="#fff" style={{ filter: "drop-shadow(0 12px 28px rgba(15,23,42,0.28))" }} />
                  <MapLayers map={doc} uid="ed" interactive hit={10 / k} />

                  {selFeature && (() => {
                    const def = SYMBOL_BY_CODE[selFeature.symbol];
                    const [x, y] = selFeature.points[0];
                    if (!def || def.kind === "point" || def.kind === "text") {
                      return (
                        <circle cx={x} cy={y} r={12 / k} fill="none" stroke={SKY} strokeWidth={1.5 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" data-testid="selection-outline" />
                      );
                    }
                    return (
                      <g data-testid="selection-outline">
                        <path d={pathD(selFeature.points, def.kind === "area", false)} fill="none" stroke={SKY} strokeWidth={1.2 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" />
                        {tool === "select" &&
                          selFeature.points.map((p, i) => (
                            <circle key={i} data-vidx={i} cx={p[0]} cy={p[1]} r={4.5 / k} fill="#fff" stroke={SKY} strokeWidth={1.5 / k} style={{ cursor: "move" }} />
                          ))}
                      </g>
                    );
                  })()}
                  {selControl && (
                    <circle cx={selControl.x} cy={selControl.y} r={26} fill="none" stroke={SKY} strokeWidth={1.5 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" data-testid="selection-outline" />
                  )}

                  {draft && draftCode && draftDef && (
                    <g pointerEvents="none" data-testid="draft-preview">
                      <g opacity={0.75}>
                        <FeatureShape f={{ id: "draft", symbol: draftCode, points: cursor ? [...draft, cursor] : draft, text: null }} uid="ed" />
                      </g>
                      <path d={pathD(cursor ? [...draft, cursor] : draft, false, false)} fill="none" stroke={SKY} strokeWidth={1 / k} strokeDasharray={`${3 / k} ${3 / k}`} />
                      {draft.map((p, i) => (
                        <circle key={i} cx={p[0]} cy={p[1]} r={2.5 / k} fill={SKY} />
                      ))}
                    </g>
                  )}

                  {baseFrame && (
                    <g pointerEvents="none" data-testid="base-adjust-frame">
                      <rect
                        x={baseFrame.x}
                        y={baseFrame.y}
                        width={baseFrame.w}
                        height={baseFrame.h}
                        fill="none"
                        stroke={SKY}
                        strokeWidth={1.5 / k}
                        strokeDasharray={`${6 / k} ${4 / k}`}
                      />
                      {[
                        [baseFrame.x, baseFrame.y],
                        [baseFrame.x + baseFrame.w, baseFrame.y],
                        [baseFrame.x, baseFrame.y + baseFrame.h],
                        [baseFrame.x + baseFrame.w, baseFrame.y + baseFrame.h],
                      ].map(([hx, hy], i) => (
                        <rect key={i} x={hx - 4 / k} y={hy - 4 / k} width={8 / k} height={8 / k} fill="#fff" stroke={SKY} strokeWidth={1.5 / k} />
                      ))}
                      <text
                        x={baseFrame.x}
                        y={baseFrame.y - 8 / k}
                        fontSize={13 / k}
                        fontWeight={600}
                        fill={SKY}
                      >
                        底图（拖动移动）
                      </text>
                    </g>
                  )}
                </g>
              )}
            </svg>

            {!doc && (
              <div className="absolute inset-0 flex items-center justify-center" data-testid="editor-loading">
                {mapQ.isError ? (
                  <div className="rounded-xl bg-white p-8 text-center shadow-lg">
                    <p className="font-heading text-lg font-semibold">地图不存在或无法加载</p>
                    <Link to="/maps" className={cn(buttonVariants({ variant: "outline" }), "mt-4")} data-testid="editor-error-back">
                      返回我的地图
                    </Link>
                  </div>
                ) : (
                  <Loader2 className="size-7 animate-spin text-slate-500" />
                )}
              </div>
            )}

            <div className="pointer-events-none absolute bottom-4 left-4 right-4 flex justify-start">
              <div className="rounded-lg border border-white/60 bg-white/75 px-3.5 py-2 text-xs text-slate-700 shadow-md backdrop-blur-md" data-testid="tool-hint">
                {baseAdjust ? "底图调整中：在画布上拖动可移动底图 · 大小在右侧面板调整 · Esc 退出" : toolHint(tool)}
                {draft && <span className="ml-2 font-mono text-sky-700">· {draft.length} 节点</span>}
              </div>
            </div>
          </div>

          )}

          {doc && station !== 4 && (
            <Inspector
              doc={doc}
              station={station}
              selected={selected}
              apply={apply}
              onSelect={select}
              onDeleteSelected={deleteSelected}
              onMoveControl={moveControl}
              onUploadBase={(f) => uploadBase.mutate(f)}
              onRemoveBase={() => removeBase.mutate()}
              baseBusy={uploadBase.isPending || removeBase.isPending}
              baseAdjust={baseAdjust}
              onBaseAdjustChange={toggleBaseAdjust}
            />
          )}
          {doc && station === 4 && (
            <LayoutPanel doc={doc} apply={apply} selSponsor={selSponsor} onSelSponsor={setSelSponsor} brushMode={brushMode} onBrushModeChange={setBrushMode} brushRadius={brushRadius} onBrushRadiusChange={setBrushRadius} />
          )}
        </div>
      </div>

      {doc && (
        <div className="hidden print:block" data-testid="print-area">
          {/* Per-map @page (gap #3): page size = this map's own paper, margin 0,
              so the sheet below prints at true scale. Generic print rules live
              in index.css (@media print). */}
          <style>{`@page { size: ${doc.width / U_PER_MM}mm ${doc.height / U_PER_MM}mm; margin: 0; }`}</style>
          <div className="print-sheet-page">
            {/* Phase H: a configured layout composes the finished sheet
                (event name / on-sheet descriptions / credits); without one
                the sheet stays the legacy plain sheet. */}
            <MapStatic map={doc} svgRef={printSvgRef} className="w-full" showLayout={layoutActive} />
          </div>
          {/* The separate description page is skipped only when the
              layout puts the table on the sheet itself. */}
          {!(layoutActive && docLayout.show_desc) && (
            <div className="print-desc-page mx-auto mt-6 max-w-md break-before-page">
              <DescriptionSheet name={doc.name} scale={doc.scale} controls={doc.controls} />
            </div>
          )}
        </div>
      )}
    </>
  );
}
