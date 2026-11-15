import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft, Check, CloudOff, Download, FolderOpen, History, Home, Loader2, Maximize, Minus, Plus, Printer, Redo2, RotateCcw, Save, Undo2,
} from "lucide-react";
import { MapDefs, MapLayers, MapStatic, FeatureShape, baseTransformOf, pathD } from "@/components/MapSheet";
import DescriptionSheet from "@/components/DescriptionSheet";
import SymbolPalette, { type Tool } from "@/components/editor/SymbolPalette";
import Inspector, { SelectionDock, type Sel } from "@/components/editor/Inspector";
import StationStepper, { type Station } from "@/components/editor/StationStepper";
import LayoutPanel from "@/components/editor/LayoutPanel";
import LayoutPreview from "@/components/editor/LayoutPreview";
import BaseGenMap from "@/components/editor/BaseGenMap";
import GeneratePanel, { type GenJobView } from "@/components/editor/GeneratePanel";
import PhotoPanel, { PhotoMarkers } from "@/components/editor/PhotoPanel";
import { Button, buttonVariants } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ApiError, apiDelete, apiGet, apiPost, apiPut } from "@/lib/api";
import { buildGeneratePayload, type Extent, type GenStyle, type GeoCenter } from "@/lib/baseGen";
import { unprojectSheet } from "@/lib/geo";
import { downloadTextFile, mapFileName, parseMapFile, serializeMapFile, type ParsedMapFile } from "@/lib/fileIo";
import { loadStation, saveStation } from "@/lib/stationStore";
import { saveLastMapId } from "@/lib/lastMapStore";
import { useMe } from "@/lib/useMe";
import { basePlacementRect, placementQuad, planBaseReturn, rotatePt, rotationOf, type SheetRect } from "@/lib/basePlacement";
import { rotateMapBody } from "@/lib/sheetOps";
import { cleanDraftPoints, draftMinPoints, nextControlCode, U_PER_MM } from "@/lib/course";
import { insertVertexAt, snapPoint } from "@/lib/geometry";
import { diffLine, diffSummary } from "@/lib/versions";
import { exportPdf, exportPng, exportSvg, fileToDataUrl } from "@/lib/exportImage";
import { SYMBOL_BY_CODE, symbolName } from "@/lib/symbols";
import { tNow, useLang } from "@/lib/i18n";
import { LangToggle } from "@/components/LangToggle";
import {
  DEFAULT_LAYOUT,
  IDENTITY_BASE_TRANSFORM,
  baseNaturalOf,
  geoAnchorOf,
  hasLayoutContent,
  layoutOf,
  photosOf,
  snapshotOf,
  surveyItemsOf,
  versionsOf,
  type Control,
  type ControlKind,
  type Feature,
  type MapDoc,
  type MapUpdate,
  type MapVersion,
  type Pt,
} from "@/lib/types";
import { cn } from "@/lib/utils";

type Act =
  | { mode: "pan"; sx: number; sy: number; vx: number; vy: number }
  | { mode: "move"; sel: Sel; last: Pt; moved: boolean }
  // sx/sy = pointer-down position in screen px: a press that never
  // travels (a click, not a drag) is how 节点编辑 deletes a node.
  | { mode: "vertex"; fid: string; idx: number; moved: boolean; sx: number; sy: number }
  | { mode: "draw"; sx: number; sy: number; freehand: boolean }
  | { mode: "base"; last: Pt }
  // Field-photo marker drag (local v1.7): the marker's photo id;
  // `moved` distinguishes a drag from a plain click (select only).
  | { mode: "photo"; pid: string; moved: boolean }
  // Box (rubber-band) multi-select (Phase K2): start/current points
  // in world units; the rendered rect mirrors them in state.
  | { mode: "box"; start: Pt; cur: Pt };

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
  n: "nodes",
  s: "course:start",
  c: "course:control",
  f: "course:finish",
};

const toUpdate = (d: MapDoc): MapUpdate => ({
  name: d.name.trim() || tNow("未命名地图"),
  description: d.description,
  scale: d.scale,
  width: d.width,
  height: d.height,
  contour_interval: d.contour_interval,
  declination: d.declination ?? null,
  // Version snapshots ride the same full-state PUT (Phase K3) —
  // omitting them here would wipe the list on the next autosave.
  versions: versionsOf(d),
  base_opacity: d.base_opacity,
  base_visible: d.base_visible,
  base_transform: d.base_transform ?? IDENTITY_BASE_TRANSFORM,
  layout: layoutOf(d),
  whiteout_strokes: d.whiteout_strokes ?? [],
  features: d.features,
  controls: d.controls,
  // Field photos + geographic anchor (local v1.7) ride the same
  // full-state PUT — omitting them would wipe every photo's
  // placement/verdict on the next autosave.
  photos: photosOf(d),
  geo_anchor: geoAnchorOf(d),
  // Underlay intrinsic size (local v1.9) rides the same PUT — the
  // 图白 frame mask and station-4 sheet ops compute placements
  // from it, including in print/export where nothing loads the image.
  base_natural: baseNaturalOf(d),
  // Survey checklist (local v1.16) rides the same PUT — omitting it
  // would wipe the generation-stored items on the next autosave.
  survey_items: surveyItemsOf(d),
});
const round = (n: number) => Math.round(n * 10) / 10;
const clamp = (n: number, a: number, b: number) => Math.min(b, Math.max(a, n));
/** Out-of-paper guard (gap #7): keep a point inside the sheet (stop at edge). */
const clampPt = (p: Pt, w: number, h: number): Pt => [round(clamp(p[0], 0, w)), round(clamp(p[1], 0, h))];

/** Intrinsic pixel size of an image source (data URL or URL). */
const loadImageSize = (src: string): Promise<{ w: number; h: number }> =>
  new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve({ w: img.naturalWidth, h: img.naturalHeight });
    img.onerror = () => reject(new Error("image failed to load"));
    img.src = src;
  });

function toolHint(tool: Tool): string {
  if (tool === "select") return tNow("点击选择并拖动移动 · Shift+点选或框选多选 · 拖动空白处平移 · Delete 删除");
  if (tool === "pan") return tNow("拖动平移画布 · 滚轮缩放");
  if (tool === "nodes") return tNow("节点编辑：先点选线/面地物 · 点边线插入节点 · 点节点删除 · 拖动节点移位");
  if (tool.startsWith("course:")) return tNow("点击放置{name} · 拖动已有点调整位置", { name: tNow(COURSE_NAMES[tool.slice(7) as ControlKind]) });
  const def = SYMBOL_BY_CODE[tool.slice(4)];
  if (!def) return "";
  if (def.kind === "point") return tNow("点击放置「{name}」", { name: symbolName(def.code) });
  if (def.kind === "text") return tNow("点击放置文字注记，在左下修改文字");
  return tNow("「{name}」：单击逐点绘制，或按住拖动自由绘制 · 双击 / Enter 完成 · 右键完成并退出 · Esc 取消", { name: symbolName(def.code) });
}

export default function Editor() {
  const { t, lang } = useLang();
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const mapQ = useQuery({
    queryKey: ["map", id],
    queryFn: () => apiGet<MapDoc>(`/maps/${id}`),
    retry: false,
    refetchOnWindowFocus: false,
  });
  // Only read for the local edition's 「网站首页」 top-bar entry
  // (the query is the app-wide cached ["me"], shared with the
  // auth gate — no extra request in practice).
  const me = useMe();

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
  // Object snapping (Phase K1): node drags and freshly placed points
  // snap to nearby features' vertices/edges (~8 screen px). On by
  // default; the survey rail carries the toggle. snapHint is the
  // exact target point while a drag is snapped (drawn as a ring).
  const [snapOn, setSnapOn] = useState(true);
  const [snapHint, setSnapHint] = useState<Pt | null>(null);
  // Multi-selection (Phase K2): feature ids only, pure UI state —
  // never written into the document. `selected` stays the primary
  // (most recently clicked) member; the dock switches to batch mode
  // at >= 2 members.
  const [multiSel, setMultiSel] = useState<Set<string>>(new Set());
  const [boxSel, setBoxSel] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  // Pipeline station (Phase H): 1 制作地图 / 2 实勘修图 / 3 线路设计 /
  // 4 版面设计. Switching is free (no gating) and printing works from
  // every station. The station is kept in sessionStorage so opening
  // another map — in particular a map file via 打开文件 — lands back
  // on the station the user was working in.
  const [station, setStationState] = useState<Station>(() => loadStation());
  const [selSponsor, setSelSponsor] = useState<string | null>(null);
  const [brushMode, setBrushMode] = useState(false);
  const [brushRadius, setBrushRadius] = useState(26);
  // Base-map calibration mode (gap #2): while on, canvas drags move the
  // underlay instead of drawing/panning. Toggled from the Inspector 底图 tab.
  const [baseAdjust, setBaseAdjust] = useState(false);
  // Natural pixel size of the underlay, needed to draw the calibration frame
  // (the rendered rect depends on the SVG meet fit). Null until loaded.
  const [baseNatural, setBaseNatural] = useState<{ w: number; h: number } | null>(null);
  // ---- Station-1 base-map generation (local v1.6) -------------------
  // The generator engine bundled in the local package runs as a
  // backend job; this state is only the panel/map view of it. The
  // mode defaults per map: no underlay yet → 生成底图 (when the
  // engine reports available), otherwise 上传底图.
  // ---- Station-2 field photos (local v1.7) ------------------------
  // The selected photo (its panel lives in the right rail; markers
  // render on the canvas). Pure UI state — photos themselves are
  // document content (doc.photos).
  const [selPhotoId, setSelPhotoId] = useState<string | null>(null);
  const [baseMode, setBaseMode] = useState<"generate" | "upload">("upload");
  const [genCenter, setGenCenter] = useState<GeoCenter>({ lat: 49.2575, lon: -123.2173 });
  const [genExtent, setGenExtent] = useState<Extent>({ w: 1600, h: 1400 });
  const [genStyle, setGenStyle] = useState<GenStyle>("auto");
  const [genJobId, setGenJobId] = useState<string | null>(null);
  const [genStarting, setGenStarting] = useState(false);
  const genModeInitFor = useRef<string | null>(null);
  const genHandledJob = useRef<string | null>(null);
  const genAvailableQ = useQuery({
    queryKey: ["generate-available"],
    queryFn: () => apiGet<{ available: boolean; reason: string }>("/generate/available"),
    enabled: !!me.data?.local_mode,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const genAvailable = genAvailableQ.data?.available === true;
  const genJobQ = useQuery({
    queryKey: ["generate-job", genJobId],
    queryFn: () => apiGet<GenJobView>(`/generate-jobs/${genJobId}`),
    enabled: !!genJobId,
    retry: false,
    refetchOnWindowFocus: false,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      return s === "done" || s === "error" ? false : 1500;
    },
  });
  const genJob = genJobQ.data ?? null;
  const genRunning =
    genStarting || genJob?.status === "queued" || genJob?.status === "running";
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

  // Station-4 sheet zoom (v1.8, user: "每个环节都需要缩放功能"):
  // the finished-sheet preview renders outside the SVG canvas, so
  // the header zoom controls and the keyboard zoom route to this
  // separate zoom while station 4 is active. 1 = fit to window.
  const [sheetZoom, setSheetZoom] = useState(1);
  const zoomStep = (factor: number) => {
    if (station === 4) setSheetZoom((z) => clamp(z * factor, 0.4, 5));
    else zoomCenter(factor);
  };
  const fitActive = () => {
    if (station === 4) setSheetZoom(1);
    else fit();
  };

  // Load the fetched map into local editing state exactly once per map id.
  useEffect(() => {
    if (mapQ.data && docRef.current?.id !== mapQ.data.id) {
      docRef.current = mapQ.data;
      setDoc(mapQ.data);
      // Remember the opened map: the local edition's home redirect
      // lands back here next launch (lib/directTarget.ts).
      saveLastMapId(mapQ.data.id);
      past.current = [];
      future.current = [];
      requestAnimationFrame(fit);
    }
  }, [mapQ.data]);

  // v1.6: pick the station-1 base mode once per opened map — a map
  // with no underlay starts on 生成底图 (engine permitting), a map
  // that already has one starts on 上传底图 where it is managed.
  useEffect(() => {
    if (!doc || !genAvailableQ.isSuccess) return;
    if (genModeInitFor.current === doc.id) return;
    genModeInitFor.current = doc.id;
    setBaseMode(!doc.base_image && genAvailableQ.data.available ? "generate" : "upload");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc?.id, genAvailableQ.isSuccess]);

  // v1.6: when a generation job lands, merge its product into the
  // editing state exactly like an upload (identity transform, shown)
  // plus the settings sync, then flip to the upload view so the user
  // sees the base image sitting on the sheet. The backend registers
  // the same values into the stored document independently, so a
  // closed tab loses nothing.
  useEffect(() => {
    if (!genJob || !genJobId) return;
    if (genHandledJob.current === genJobId) return;
    if (genJob.status === "done" && genJob.result) {
      genHandledJob.current = genJobId;
      const d = docRef.current;
      const r = genJob.result;
      let hadRotation = false;
      if (d) {
        // A fresh base lands unrotated at the identity transform.
        // If the document's map body was rotated (local v1.9), the
        // vector layers must be turned back by the same angle or
        // they would sit −rotation away from the new base (v1.10).
        const rot = rotationOf(baseTransformOf(d));
        hadRotation = rot !== 0;
        const settled = rot ? rotateMapBody(d, -rot, baseNatural) : d;
        replaceDoc({
          ...settled,
          base_image: r.base_image,
          base_visible: true,
          base_transform: IDENTITY_BASE_TRANSFORM,
          scale: r.scale,
          contour_interval: r.interval,
          declination: r.declination ?? d.declination ?? null,
          // v1.7: the new base redefines the sheet's geography —
          // field photos project through this anchor. The backend
          // registration writes the same value into the stored
          // document independently.
          geo_anchor: r.anchor ?? geoAnchorOf(d),
          // v1.16: the job's survey checklist becomes the document's
          // (station 2 sends it to the phone). Older backends omit
          // the field — then keep whatever the document already had.
          survey_items: r.survey_items ?? surveyItemsOf(d),
        });
      }
      setBaseMode("upload");
      toast.success(
        t("底图生成完成，已放入图纸：比例尺 1:{scale}、等高距 {interval} 米{decl}{rot}", {
          scale: r.scale.toLocaleString(),
          interval: r.interval,
          decl: r.declination != null ? t("、磁偏角 {d}° 已同步", { d: r.declination }) : "",
          rot: hadRotation ? t("；图面转角已归零，实勘要素随之回正") : "",
        }),
      );
    } else if (genJob.status === "error") {
      genHandledJob.current = genJobId;
      toast.error(genJob.error || t("底图生成失败"));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [genJob, genJobId]);

  const startGenerate = async () => {
    const d = docRef.current;
    if (!d || genRunning) return;
    setGenStarting(true);
    try {
      const payload = buildGeneratePayload({
        center: genCenter,
        extent: genExtent,
        scale: d.scale,
        interval: d.contour_interval,
        style: genStyle,
      });
      const r = await apiPost<{ job_id: string; status: string }>(`/maps/${id}/generate-base`, payload);
      genHandledJob.current = null;
      setGenJobId(r.job_id);
      toast.success(t("已开始生成底图，完成后会自动放入图纸"));
    } catch (e) {
      const detail = e instanceof ApiError ? (e.body as { detail?: unknown } | null)?.detail : undefined;
      toast.error(
        typeof detail === "string" ? detail : e instanceof Error ? e.message : t("生成任务启动失败"),
      );
    } finally {
      setGenStarting(false);
    }
  };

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
      toast.error(t("保存失败，请检查网络"));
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
      toast.success(t("底图已上传，可调整透明度、位置与大小后开始描绘"));
    },
    onError: () => toast.error(t("底图上传失败")),
  });
  // Local v1.4 · 回程自动对齐: import the image exported back from
  // OpenOrienteering Mapper after refinement and land it exactly on
  // the current underlay's placement rect (lib/basePlacement.ts), so
  // the survey → OOM → course-design round trip needs no manual
  // re-calibration. The plan is computed BEFORE the upload from the
  // doc as it stands; the image itself persists through the usual
  // base-image endpoint and the inherited transform through the
  // regular debounced autosave (toUpdate carries base_transform).
  const returnAlignBase = useMutation({
    mutationFn: async (file: File) => {
      const d = docRef.current;
      if (!d) throw new Error("no document");
      const dataUrl = await fileToDataUrl(file);
      const newNat = await loadImageSize(dataUrl);
      let oldRect: SheetRect | null = null;
      if (d.base_image) {
        const oldNat = await loadImageSize(d.base_image);
        oldRect = basePlacementRect({ width: d.width, height: d.height }, baseTransformOf(d), oldNat);
      }
      const plan = planBaseReturn({ width: d.width, height: d.height }, oldRect, newNat);
      // The backend caps base_transform.scale at 20; refuse up front
      // rather than swapping the image and failing the autosave.
      if (!(plan.transform.scale > 0) || plan.transform.scale > 20) throw new Error("placement scale out of range");
      await apiPut<MapDoc>(`/maps/${id}/base-image`, { base_image: dataUrl });
      return { dataUrl, plan };
    },
    onSuccess: ({ dataUrl, plan }) => {
      const d = docRef.current;
      // The plan is computed in the UNROTATED frame (basePlacement
      // ignores rotation by design); a rotated document must keep
      // its map-body rotation or the new underlay would snap back
      // while every vector layer stays turned (local v1.10 fix).
      if (d) replaceDoc({ ...d, base_image: dataUrl, base_visible: true, base_transform: { ...plan.transform, rotation: rotationOf(baseTransformOf(d)) } });
      qc.invalidateQueries({ queryKey: ["maps"] });
      if (plan.mode === "width-anchor") {
        toast.warning(t("新图宽高比与原底图不同（可能在 OOM 里被裁过）：已按宽度对齐、左上角锚定，请检查边缘是否对齐"));
      } else if (plan.mode === "fallback") {
        toast.success(t("精修图已导入：没有旧底图，已按纸面宽度居中放入，可再微调"));
      } else {
        toast.success(t("精修图已导入，并自动对齐到原底图的位置与大小"));
      }
    },
    onError: () => toast.error(t("精修图导入失败")),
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
      toast.success(t("底图已移除"));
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

  // Whole-sheet geometry ops (local v1.9, station 4: paper swap /
  // map-body rotation, lib/sheetOps). The undo history snapshots
  // only features+controls, so restoring it across a sheet op would
  // drop the pre-op layers onto a transformed document — misaligned.
  // Sheet ops therefore clear the history: they are deliberate,
  // panel-confirmed transforms, and clearing is the honest semantic.
  const applySheetOp = (fn: (d: MapDoc) => MapDoc) => {
    const d = docRef.current;
    if (!d) return;
    past.current = [];
    future.current = [];
    replaceDoc(fn(d));
  };

  const restore = (from: React.MutableRefObject<Snapshot[]>, to: React.MutableRefObject<Snapshot[]>) => {
    const d = docRef.current;
    const snap = from.current.pop();
    if (!d || !snap) return;
    to.current.push({ features: d.features, controls: d.controls });
    replaceDoc({ ...d, ...snap });
    setSelected(null);
    setMultiSel(new Set());
  };
  const undo = () => restore(past, future);
  const redo = () => restore(future, past);

  const changeTool = (t: Tool) => {
    setDraft(null);
    setMultiSel(new Set());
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
      if (!live) return;
      const nat = { w: img.naturalWidth, h: img.naturalHeight };
      setBaseNatural(nat);
      // Persist the intrinsic size on the document (local v1.9):
      // print/export renderers and the 图白 mask compute the base
      // placement from it without loading the image. Unrecorded —
      // it is bookkeeping, not an edit.
      const cur = docRef.current;
      if (cur && cur.base_image === src) {
        const stored = baseNaturalOf(cur);
        if (!stored || stored.w !== nat.w || stored.h !== nat.h) {
          apply((d) => ({ ...d, base_natural: nat }), false);
        }
      }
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
    setMultiSel(new Set());
    if (s !== 1) setBaseAdjust(false);
    if (s !== 4) setBrushMode(false);
    saveStation(s);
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
    // With a live multi-selection (Phase K2), Delete removes the
    // whole set in one history step.
    if (selected.type === "feature" && multiSel.size > 1 && multiSel.has(selected.id)) {
      apply((d) => ({ ...d, features: d.features.filter((f) => !multiSel.has(f.id)) }));
      setMultiSel(new Set());
      setSelected(null);
      return;
    }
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
      toast(t("「{name}」至少需要 {min} 个节点", { name: symbolName(def?.code), min }));
      return;
    }
    const f = addFeature(code, clean);
    setSelected({ type: "feature", id: f.id });
  };

  /** Right-click finish (local v1.17 — Lijian mid-draw: 「鼠标添加
   * 完成需要增加一项右键退出」「要不停不下来」). finishDraft alone
   * keeps the sym: tool armed, so the next click immediately starts
   * a new draft and drawing never stops. A right-click therefore
   * finishes the draft exactly like Enter / double-click (same
   * commit path, same below-minimum toast-and-discard) and THEN
   * leaves the draw tool, back to select. */
  const finishDraftAndExit = () => {
    finishDraft();
    changeTool("select");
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

  /** Snap a placement/drag point to nearby geometry (Phase K1). */
  const snap = (p: Pt, excludeId: string | null): { pt: Pt; target: Pt } | null => {
    if (!snapOn) return null;
    const d = docRef.current;
    if (!d) return null;
    return snapPoint(p, d.features, excludeId, 8 / viewRef.current.k);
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

    // Field-photo markers (local v1.7, station 2): a press on a
    // marker selects the photo and starts its drag — dragging is
    // the first-class correction for the 5–15 m canopy GPS error.
    const pid = target.closest("[data-pid]")?.getAttribute("data-pid") ?? null;
    if (pid && station === 2) {
      setSelPhotoId(pid);
      act.current = { mode: "photo", pid, moved: false };
      return;
    }

    // Base-map calibration (gap #2): in adjust mode a left-drag moves the
    // underlay; drawing/selection are suspended until the mode is toggled off.
    if (baseAdjust && d.base_image) {
      act.current = { mode: "base", last: p };
      return;
    }

    if (tool === "select" || tool === "nodes") {
      if (vidx !== null && selected?.type === "feature") {
        act.current = { mode: "vertex", fid: selected.id, idx: Number(vidx), moved: false, sx: e.clientX, sy: e.clientY };
        return;
      }
      // Node editing (Phase K1): clicking the SELECTED line/area's
      // body inserts a vertex at the closest point of its nearest
      // segment. Clicking anything else just selects it (no drag —
      // in nodes mode a press is an edit gesture, not a move).
      if (tool === "nodes" && fid && selected?.type === "feature" && fid === selected.id) {
        const f = d.features.find((x) => x.id === fid);
        const kind = f ? SYMBOL_BY_CODE[f.symbol]?.kind : undefined;
        if (f && (kind === "line" || kind === "area")) {
          const ins = insertVertexAt(f.points, p, kind === "area");
          if (ins) {
            apply((dd) => ({
              ...dd,
              features: dd.features.map((x) =>
                x.id === f.id ? { ...x, points: ins.pts.map((q) => clampPt(q, dd.width, dd.height)) } : x,
              ),
            }));
          }
          return;
        }
      }
      // Multi-select (Phase K2): Shift+click toggles a feature in
      // the set; the clicked feature becomes the primary selection.
      if (tool === "select" && e.shiftKey && fid) {
        setMultiSel((prev) => {
          const n = new Set(prev);
          if (n.has(fid)) n.delete(fid);
          else n.add(fid);
          return n;
        });
        select({ type: "feature", id: fid });
        return;
      }
      if (cid || fid) {
        const sel: Sel = cid ? { type: "control", id: cid } : { type: "feature", id: fid as string };
        select(sel);
        if (!e.shiftKey) setMultiSel(new Set());
        if (tool === "select") act.current = { mode: "move", sel, last: p, moved: false };
        return;
      }
      // Shift+drag on empty canvas = rubber-band box selection.
      if (tool === "select" && e.shiftKey) {
        act.current = { mode: "box", start: p, cur: p };
        setBoxSel({ x0: p[0], y0: p[1], x1: p[0], y1: p[1] });
        return;
      }
      setSelected(null);
      setMultiSel(new Set());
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
    // Freshly drawn points snap too (Phase K1) — a path that should
    // start exactly on an existing node/edge lands exactly on it.
    const pp = snap(p, null)?.pt ?? p;
    if (def.kind === "point") {
      addFeature(code, [pp]);
      return;
    }
    if (def.kind === "text") {
      const f = addFeature(code, [pp], t("地名"));
      select({ type: "feature", id: f.id });
      return;
    }
    setDraft([...(draftRef.current ?? []), clampPt(pp, d.width, d.height)]);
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
      // The pointer delta is in SHEET units. Without a map-body
      // rotation the render transform's translation is outermost,
      // so the pointer delta is exactly the dx/dy delta; with a
      // rotation (local v1.9) the calibration sits INSIDE the
      // rotation, so the delta must first be turned by −rotation
      // or the image would slide along the rotated axes instead of
      // following the pointer (local v1.10 fix).
      const dx = p[0] - a.last[0];
      const dy = p[1] - a.last[1];
      if (!dx && !dy) return;
      a.last = p;
      apply((d) => {
        const bt = d.base_transform ?? IDENTITY_BASE_TRANSFORM;
        const rot = rotationOf(bt);
        const inner = rot ? rotatePt({ x: dx, y: dy }, { x: 0, y: 0 }, -rot) : { x: dx, y: dy };
        return { ...d, base_transform: { ...bt, dx: round(bt.dx + inner.x), dy: round(bt.dy + inner.y) } };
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
      // A press that has not travelled 3 screen px is still a click
      // (节点编辑 deletes on click) — don't start the drag yet.
      if (!a.moved && Math.hypot(e.clientX - a.sx, e.clientY - a.sy) < 3) return;
      if (!a.moved) {
        pushHistory();
        a.moved = true;
      }
      // Snap the dragged node to nearby features (Phase K1); the
      // exact target is drawn as the snap hint ring.
      const s = snap(p, a.fid);
      setSnapHint(s?.target ?? null);
      apply(
        (d) => ({
          ...d,
          features: d.features.map((f) =>
            f.id === a.fid
              ? { ...f, points: f.points.map((pt, i) => (i === a.idx ? clampPt(s?.pt ?? p, d.width, d.height) : pt)) }
              : f,
          ),
        }),
        false,
      );
    } else if (a.mode === "photo") {
      // Photo marker drag (local v1.7): the marker follows the
      // pointer (clamped to the sheet); the position becomes a
      // manual placement. lat/lon are recomputed on release.
      const d0 = docRef.current;
      if (!d0) return;
      a.moved = true;
      const cp = clampPt(p, d0.width, d0.height);
      apply(
        (d) => ({
          ...d,
          photos: photosOf(d).map((ph) => (ph.id === a.pid ? { ...ph, x: cp[0], y: cp[1], placed: "manual" as const } : ph)),
        }),
        false,
      );
    } else if (a.mode === "box") {
      a.cur = p;
      setBoxSel({ x0: a.start[0], y0: a.start[1], x1: p[0], y1: p[1] });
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
    setSnapHint(null);
    // Photo marker drag end (local v1.7): recompute the photo's
    // lat/lon from its dragged sheet position so the panel's GPS
    // readout describes where the marker actually sits now.
    if (a?.mode === "photo" && a.moved) {
      const d = docRef.current;
      const anchor = d ? geoAnchorOf(d) : null;
      if (d && anchor && baseNatural) {
        const ph = photosOf(d).find((x) => x.id === a.pid);
        if (ph && ph.x !== null && ph.y !== null) {
          const ll = unprojectSheet(anchor, d, baseTransformOf(d), baseNatural, [ph.x, ph.y]);
          if (ll) {
            const lat = Math.round(ll.lat * 1e6) / 1e6;
            const lon = Math.round(ll.lon * 1e6) / 1e6;
            apply(
              (dd) => ({ ...dd, photos: photosOf(dd).map((x) => (x.id === a.pid ? { ...x, lat, lon } : x)) }),
              false,
            );
          }
        }
      }
      return;
    }
    // 节点编辑： a vertex press that never became a drag = click =
    // delete that node (Phase K1). Guards keep a line at >= 2 nodes
    // and an area at >= 3; undo covers accidents.
    if (a?.mode === "vertex" && tool === "nodes" && !a.moved) {
      const d = docRef.current;
      const f = d?.features.find((x) => x.id === a.fid);
      if (d && f) {
        const kind = SYMBOL_BY_CODE[f.symbol]?.kind;
        const min = kind === "area" ? 3 : 2;
        if (f.points.length > min) {
          apply((dd) => ({
            ...dd,
            features: dd.features.map((x) => (x.id === f.id ? { ...x, points: x.points.filter((_, i) => i !== a.idx) } : x)),
          }));
        } else {
          toast(kind === "area" ? t("面地物至少保留 3 个节点") : t("线地物至少保留 2 个节点"));
        }
      }
      return;
    }
    // Box selection lands (Phase K2): every feature whose bounding
    // box intersects the rubber band joins the set.
    if (a?.mode === "box") {
      const d = docRef.current;
      setBoxSel(null);
      if (d) {
        const x0 = Math.min(a.start[0], a.cur[0]);
        const x1 = Math.max(a.start[0], a.cur[0]);
        const y0 = Math.min(a.start[1], a.cur[1]);
        const y1 = Math.max(a.start[1], a.cur[1]);
        const hits = d.features.filter((f) => {
          const xs = f.points.map((q) => q[0]);
          const ys = f.points.map((q) => q[1]);
          return Math.max(...xs) >= x0 && Math.min(...xs) <= x1 && Math.max(...ys) >= y0 && Math.min(...ys) <= y1;
        });
        if (hits.length) {
          setMultiSel(new Set(hits.map((f) => f.id)));
          select({ type: "feature", id: hits[hits.length - 1].id });
        }
      }
      return;
    }
    if (a?.mode === "draw" && a.freehand) finishDraft();
  };

  // Wheel zoom around the cursor (non-passive so the page never scrolls).
  // v1.8 fix: this effect used to run once on mount — when the app
  // opened on station 1's generate view (BaseGenMap instead of the
  // SVG canvas), svgRef was null, the listener never attached, and
  // wheel zoom stayed dead in stations 2/3 for the whole session
  // (only the header +/- buttons worked). Re-run whenever the
  // canvas branch can (re)mount: station or base-mode change.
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
  }, [station, baseMode]);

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
      if (k === "+" || k === "=") return zoomStep(1.25);
      if (k === "-") return zoomStep(0.8);
      if (k === "0") return fitActive();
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
      toast.success(t("已导出 {fmt}", { fmt: fmt.toUpperCase() }));
    } catch {
      toast.error(t("导出失败"));
    }
  };

  const goBack = async () => {
    if (saveState !== "saved") await saveNow();
    navigate("/maps");
  };

  // ---- save / open as a file (all four stations) ----------------------
  // 保存文件 downloads the whole document as {name}.orimap.json;
  // 打开文件 imports one back as a NEW library map (backend models do
  // the validation; a failed step rolls the half-created map back) and
  // navigates to it — the station survives via sessionStorage.
  const openFileRef = useRef<HTMLInputElement>(null);

  const saveToFile = () => {
    const d = docRef.current;
    if (!d) return;
    downloadTextFile(mapFileName(d.name), serializeMapFile(d));
    toast.success(t("已保存为文件，之后可用顶栏「打开文件」在任一工位重新打开修改"));
  };

  // Version snapshots (Phase K3): manual freezes of the whole
  // document, capped at 10 (FIFO). Restoring first auto-saves the
  // current state as a version, so a restore can itself be undone
  // from the same list. Versions are document content — they ride
  // the normal autosave like everything else.
  const [versionLabel, setVersionLabel] = useState("");
  const MAX_VERSIONS = 10;

  const saveVersion = () => {
    const d = docRef.current;
    if (!d) return;
    const v: MapVersion = {
      id: crypto.randomUUID(),
      created_at: new Date().toISOString(),
      label: versionLabel.trim(),
      snapshot: snapshotOf(d),
    };
    apply((dd) => ({ ...dd, versions: [v, ...versionsOf(dd)].slice(0, MAX_VERSIONS) }), false);
    setVersionLabel("");
    toast.success(t("已存为版本（在顶栏「版本」里可查看差异与恢复）"));
  };

  const restoreVersion = (v: MapVersion) => {
    const d = docRef.current;
    if (!d) return;
    const guard: MapVersion = {
      id: crypto.randomUUID(),
      created_at: new Date().toISOString(),
      label: t("恢复前自动保存"),
      snapshot: snapshotOf(d),
    };
    const s = v.snapshot;
    apply(
      (dd) => ({
        ...dd,
        name: s.name,
        description: s.description,
        scale: s.scale,
        width: s.width,
        height: s.height,
        contour_interval: s.contour_interval,
        declination: s.declination ?? null,
        base_opacity: s.base_opacity,
        base_visible: s.base_visible,
        base_transform: s.base_transform,
        layout: s.layout,
        whiteout_strokes: s.whiteout_strokes,
        features: s.features,
        controls: s.controls,
        versions: [guard, ...versionsOf(dd)].slice(0, MAX_VERSIONS),
      }),
      false,
    );
    setSelected(null);
    setMultiSel(new Set());
    toast.success(t("已恢复到所选版本（恢复前的状态已自动存为版本，可再恢复回来）"));
  };

  const openFromFile = async (file: File) => {
    let parsed: ParsedMapFile;
    try {
      parsed = parseMapFile(await file.text());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t("打开失败：文件无法解析"));
      return;
    }
    let newId: string | null = null;
    try {
      const created = await apiPost<MapDoc>("/maps", parsed.create);
      newId = created.id;
      await apiPut<MapDoc>(`/maps/${newId}`, parsed.update);
      if (parsed.baseImage) {
        await apiPut<MapDoc>(`/maps/${newId}/base-image`, { base_image: parsed.baseImage });
      }
    } catch {
      // Validation failed at a backend step: remove the half-created
      // map so a bad file never leaves anything behind in the library.
      if (newId) await apiDelete(`/maps/${newId}`).catch(() => undefined);
      toast.error(t("打开失败：文件内容未通过校验，未创建地图"));
      return;
    }
    qc.invalidateQueries({ queryKey: ["maps"] });
    toast.success(t("已打开文件「{name}」，已存入图库", { name: parsed.create.name }));
    navigate(`/maps/${newId}`);
  };

  // ---- render helpers --------------------------------------------------
  const docLayout = doc ? layoutOf(doc) : DEFAULT_LAYOUT;
  const layoutActive = hasLayoutContent(docLayout);
  const docVersions = doc ? versionsOf(doc) : [];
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
        : tool === "select" || tool === "nodes"
          ? "default"
          : "crosshair";

  // Calibration frame (gap #2): the underlay's rendered placement —
  // the meet fit inside the sheet with the calibration transform
  // applied, drawn as a QUAD so a rotated map body (local v1.9)
  // shows its true turned outline (v1.10; at rotation 0 the quad is
  // exactly the old rect). The arithmetic lives in
  // lib/basePlacement.ts (v1.4), shared with the 回程对齐 planner
  // so the frame and the planner can never drift.
  const baseFrame = (() => {
    if (!baseAdjust || !doc?.base_image || !baseNatural) return null;
    return placementQuad({ width: doc.width, height: doc.height }, baseTransformOf(doc), baseNatural);
  })();

  return (
    <>
      <div className="flex h-svh flex-col overflow-hidden bg-slate-100 print:hidden">
        {/* v1.18: the header wraps at EVERY width (was: fixed h-14
            single row above md). The full action set — back, home,
            name, stepper, undo/zoom, export, save/open file, versions,
            print, language — is ~1900 px wide, so below that the old
            header clipped its right edge off-screen and Lijian could
            not find 保存工程文件. Wrapping keeps every action visible
            and reachable at 900 px and at phone widths alike. */}
        <header className="z-20 flex min-h-14 shrink-0 flex-wrap items-center gap-2 border-b border-slate-200 bg-white px-3 py-1.5">
          <Button variant="ghost" size="sm" onClick={goBack} aria-label={t("全部地图")} data-testid="editor-back-button">
            <ArrowLeft className="size-4" /> {t("全部地图")}
          </Button>
          {/* Local edition: view the product's shop window (the
              landing page in preview form at /welcome); online
              visitors reach it at "/" anyway. */}
          {me.data?.local_mode && (
            <Link to="/welcome" className={buttonVariants({ variant: "ghost", size: "sm" })} data-testid="editor-welcome-link">
              <Home className="size-4" /> {t("网站首页")}
            </Link>
          )}
          <div className="h-6 w-px bg-slate-200" />
          <input
            value={doc?.name ?? ""}
            onChange={(e) => apply((d) => ({ ...d, name: e.target.value.slice(0, 80) }), false)}
            placeholder={t("地图名称")}
            className="w-40 min-w-24 rounded-md bg-transparent px-2 py-1 font-heading text-[15px] font-semibold text-slate-900 transition-[background-color,box-shadow] duration-150 outline-none hover:bg-slate-100 focus:bg-white focus:ring-2 focus:ring-pink-200 xl:w-56"
            data-testid="editor-map-name-input"
          />
          {doc && (
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600" data-testid="editor-scale-badge">
              1:{doc.scale.toLocaleString()}
            </span>
          )}
          {me.data?.local_mode && (
            <span className="rounded bg-emerald-50 px-2 py-0.5 font-mono text-[11px] text-emerald-700 ring-1 ring-emerald-200" data-testid="editor-version-badge">
              {t("本地版 v1.19")}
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
            {saveState === "saved" && <><Check className="size-3.5" />{t("已保存")}</>}
            {saveState === "pending" && t("未保存")}
            {saveState === "saving" && <><Loader2 className="size-3.5 animate-spin" />{t("保存中…")}</>}
            {saveState === "error" && <><CloudOff className="size-3.5" />{t("保存失败")}</>}
          </span>

          {/* v1.16 mobile: on phones the stepper drops to its own
              full-width row at the bottom of the (wrapping) header —
              in v1.15 the single-row header overflowed and the four
              station tabs were pushed off-screen entirely. */}
          <div className="mx-auto min-w-0 shrink overflow-x-auto max-md:order-last max-md:mx-0 max-md:w-full max-md:py-0.5">
            <StationStepper station={station} onStation={setStation} />
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-1 max-md:ml-0">
            <Button variant="ghost" size="icon-sm" onClick={undo} disabled={past.current.length === 0} aria-label={t("撤销")} data-testid="undo-button">
              <Undo2 className="size-4" />
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={redo} disabled={future.current.length === 0} aria-label={t("重做")} data-testid="redo-button">
              <Redo2 className="size-4" />
            </Button>
            <div className="mx-1 h-6 w-px bg-slate-200" />
            <Button variant="ghost" size="icon-sm" onClick={() => zoomStep(0.8)} aria-label={t("缩小")} data-testid="canvas-zoom-out">
              <Minus className="size-4" />
            </Button>
            <span className="w-12 text-center font-mono text-xs text-slate-600" data-testid="canvas-zoom-level">
              {station === 4 ? Math.round(sheetZoom * 100) : Math.round(k * 100)}%
            </span>
            <Button variant="ghost" size="icon-sm" onClick={() => zoomStep(1.25)} aria-label={t("放大")} data-testid="canvas-zoom-in">
              <Plus className="size-4" />
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={fitActive} aria-label={t("适应窗口")} data-testid="canvas-zoom-fit">
              <Maximize className="size-4" />
            </Button>
            <div className="mx-1 h-6 w-px bg-slate-200" />
            <LangToggle />
            <DropdownMenu>
              <DropdownMenuTrigger render={<Button variant="outline" size="sm" data-testid="export-menu-button" disabled={!doc} />}>
                <Download className="size-4" /> {t("导出")}
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => doExport("png")} data-testid="export-png-btn">
                  {t("PNG 图片（高清）")}
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => doExport("svg")} data-testid="export-svg-btn">
                  {t("SVG 矢量")}
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => doExport("pdf")} data-testid="export-pdf-btn">
                  {t("PDF 文档（打印版）")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button variant="outline" size="sm" onClick={saveToFile} disabled={!doc} data-testid="save-file-button">
              <Save className="size-4" /> {t("保存工程文件")}
            </Button>
            <Button variant="outline" size="sm" onClick={() => openFileRef.current?.click()} data-testid="open-file-button">
              <FolderOpen className="size-4" /> {t("打开文件")}
            </Button>
            <input
              ref={openFileRef}
              type="file"
              accept=".json,application/json"
              className="hidden"
              data-testid="open-file-input"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void openFromFile(f);
              }}
            />
            {doc && (
              <Popover>
                <PopoverTrigger render={<Button variant="outline" size="sm" data-testid="versions-button" />}>
                  <History className="size-4" /> {t("版本")}
                  {docVersions.length > 0 && (
                    <span className="rounded-full bg-slate-100 px-1.5 font-mono text-[10px] text-slate-600">{docVersions.length}</span>
                  )}
                </PopoverTrigger>
                <PopoverContent align="end" className="w-96 max-w-[94vw] p-3" data-testid="versions-panel">
                  <div className="space-y-2">
                    <p className="text-xs font-medium text-slate-500">{t("版本快照（手动保存整张图的完整状态，最多 {n} 个，旧的自动让位）", { n: MAX_VERSIONS })}</p>
                    <div className="flex gap-1.5">
                      <input
                        value={versionLabel}
                        onChange={(e) => setVersionLabel(e.target.value.slice(0, 40))}
                        placeholder={t("备注（可空，如：实勘前）")}
                        className="h-8 min-w-0 flex-1 rounded-md border border-slate-200 px-2 text-sm outline-none focus:ring-2 focus:ring-pink-200"
                        data-testid="version-label-input"
                      />
                      <Button size="sm" onClick={saveVersion} data-testid="version-save">
                        <Save className="size-4" /> {t("存为版本")}
                      </Button>
                    </div>
                    {docVersions.length === 0 ? (
                      <p className="py-2 text-xs text-slate-400" data-testid="versions-empty">
                        {t("还没有版本。重要节点（如实勘前、定稿前）存一个，出问题随时恢复。")}
                      </p>
                    ) : (
                      <ul className="max-h-72 space-y-1.5 overflow-y-auto" data-testid="versions-list">
                        {docVersions.map((v) => {
                          const d = diffSummary(doc, v.snapshot);
                          return (
                            <li key={v.id} className="rounded-md bg-slate-50 px-2.5 py-2" data-testid={`version-item-${v.id}`}>
                              <div className="flex items-center gap-2">
                                <span className="text-xs font-medium text-slate-700">
                                  {new Date(v.created_at).toLocaleString(lang === "en" ? "en-CA" : "zh-CN", { hour12: false })}
                                </span>
                                {v.label && <span className="truncate text-xs text-slate-500">{v.label}</span>}
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="ml-auto h-6 gap-1 px-2 text-[11px]"
                                  onClick={() => restoreVersion(v)}
                                  data-testid={`version-restore-${v.id}`}
                                >
                                  <RotateCcw className="size-3" /> {t("恢复")}
                                </Button>
                              </div>
                              <p className="mt-0.5 text-[11px] leading-snug text-slate-500">
                                {t("与当前差异：")}{diffLine(d)}
                                {d.changedNames.length > 0 && <span className="text-slate-400">（{d.changedNames.join("、")}{d.totalChanges > d.changedNames.length ? " …" : ""}）</span>}
                              </p>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                    <p className="text-[11px] leading-snug text-slate-400">{t("恢复前会自动把当前状态存为一个版本，不会丢。差异为计数与名称摘要，不提供图形叠加对比。")}</p>
                  </div>
                </PopoverContent>
              </Popover>
            )}
            {/* Print preflight badge + checklist popover removed in
                local v1.16 (Lijian: the panel need not exist).
                lib/preflight.ts stays in the tree, unused. */}
            <Button size="sm" onClick={() => window.print()} disabled={!doc} data-testid="print-button">
              <Printer className="size-4" /> {t("打印出图")}
            </Button>
          </div>
        </header>

        <div className="flex min-h-0 flex-1 max-md:flex-col">
          {(station === 2 || station === 3) && (
            <div className="flex shrink-0 flex-col max-md:max-h-[32svh] max-md:w-full" data-testid="left-column">
              <SymbolPalette
                tool={tool}
                onTool={changeTool}
                variant={station === 2 ? "survey" : "course"}
                snapOn={snapOn}
                onSnapChange={setSnapOn}
              />
              {doc && (
                <SelectionDock
                  doc={doc}
                  selected={selected}
                  apply={apply}
                  onSelect={select}
                  onDeleteSelected={deleteSelected}
                  multiSel={multiSel}
                  onClearMulti={() => setMultiSel(new Set())}
                />
              )}
            </div>
          )}

          {station === 4 && doc ? (
            <LayoutPreview doc={doc} apply={apply} onBeginDrag={() => pushHistory()} selSponsor={selSponsor} onSelSponsor={setSelSponsor} brushMode={brushMode} onBrushModeChange={setBrushMode} brushRadius={brushRadius} zoom={sheetZoom} onZoomChange={setSheetZoom} />
          ) : station === 1 && baseMode === "generate" && genAvailable ? (
            <div className="relative min-w-0 flex-1 max-md:h-[42svh] max-md:flex-none" data-testid="base-gen-area">
              <BaseGenMap
                center={genCenter}
                extent={genExtent}
                disabled={genRunning}
                onChange={(c, e) => {
                  setGenCenter(c);
                  setGenExtent(e);
                }}
              />
            </div>
          ) : (
          <div
            ref={wrapRef}
            className="relative min-w-0 flex-1 overflow-hidden bg-slate-200 max-md:h-[42svh] max-md:flex-none"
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
              onContextMenu={(e) => {
                // v1.17: while a draft is active, right-click =
                // finish + exit the draw tool; the browser menu is
                // suppressed so it never pops up mid-draw. With no
                // draft, right-click keeps its default behaviour.
                if (draftRef.current) {
                  e.preventDefault();
                  finishDraftAndExit();
                }
              }}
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
                        {(tool === "select" || tool === "nodes") &&
                          selFeature.points.map((p, i) => (
                            <circle key={i} data-vidx={i} cx={p[0]} cy={p[1]} r={4.5 / k} fill="#fff" stroke={SKY} strokeWidth={1.5 / k} style={{ cursor: "move" }} />
                          ))}
                      </g>
                    );
                  })()}
                  {selControl && (
                    <circle cx={selControl.x} cy={selControl.y} r={26} fill="none" stroke={SKY} strokeWidth={1.5 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" data-testid="selection-outline" />
                  )}

                  {/* Snap hit marker (Phase K1): the exact vertex/edge
                      point the dragged node is snapped onto. */}
                  {snapHint && (
                    <g pointerEvents="none" data-testid="snap-hint">
                      <circle cx={snapHint[0]} cy={snapHint[1]} r={9 / k} fill="none" stroke="#F59E0B" strokeWidth={2 / k} />
                      <circle cx={snapHint[0]} cy={snapHint[1]} r={2.2 / k} fill="#F59E0B" />
                    </g>
                  )}

                  {/* Field-photo markers (local v1.7): station 2
                      editing aids rendered above the map content;
                      they live outside MapLayers, so they never
                      reach print or export. */}
                  {station === 2 && (
                    <PhotoMarkers photos={photosOf(doc)} k={k} selPhotoId={selPhotoId} />
                  )}

                  {/* Multi-selection outlines (Phase K2): every member
                      except the primary (which has the full outline
                      with vertex handles above). */}
                  {multiSel.size > 1 &&
                    doc.features
                      .filter((f) => multiSel.has(f.id) && !(selected?.type === "feature" && selected.id === f.id))
                      .map((f) => {
                        const def = SYMBOL_BY_CODE[f.symbol];
                        if (!def) return null;
                        if (def.kind === "point" || def.kind === "text") {
                          return (
                            <circle key={f.id} cx={f.points[0][0]} cy={f.points[0][1]} r={12 / k} fill="none" stroke={SKY} strokeWidth={1.5 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" data-testid="multi-outline" data-fid={f.id} />
                          );
                        }
                        return (
                          <path key={f.id} d={pathD(f.points, def.kind === "area", false)} fill="none" stroke={SKY} strokeWidth={1.2 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" data-testid="multi-outline" data-fid={f.id} />
                        );
                      })}

                  {/* Rubber-band rect while box-selecting (Phase K2). */}
                  {boxSel && (
                    <rect
                      x={Math.min(boxSel.x0, boxSel.x1)}
                      y={Math.min(boxSel.y0, boxSel.y1)}
                      width={Math.abs(boxSel.x1 - boxSel.x0)}
                      height={Math.abs(boxSel.y1 - boxSel.y0)}
                      fill="#0EA5E9"
                      fillOpacity={0.08}
                      stroke={SKY}
                      strokeWidth={1 / k}
                      strokeDasharray={`${5 / k} ${4 / k}`}
                      pointerEvents="none"
                      data-testid="box-select-rect"
                    />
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
                      <polygon
                        points={baseFrame.map((q) => `${q.x},${q.y}`).join(" ")}
                        fill="none"
                        stroke={SKY}
                        strokeWidth={1.5 / k}
                        strokeDasharray={`${6 / k} ${4 / k}`}
                      />
                      {baseFrame.map((q, i) => (
                        <rect key={i} x={q.x - 4 / k} y={q.y - 4 / k} width={8 / k} height={8 / k} fill="#fff" stroke={SKY} strokeWidth={1.5 / k} />
                      ))}
                      <text
                        x={baseFrame[0].x}
                        y={baseFrame[0].y - 8 / k}
                        fontSize={13 / k}
                        fontWeight={600}
                        fill={SKY}
                      >
                        {t("底图（拖动移动）")}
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
                    <p className="font-heading text-lg font-semibold">{t("地图不存在或无法加载")}</p>
                    <Link to="/maps" className={cn(buttonVariants({ variant: "outline" }), "mt-4")} data-testid="editor-error-back">
                      {t("返回我的地图")}
                    </Link>
                  </div>
                ) : (
                  <Loader2 className="size-7 animate-spin text-slate-500" />
                )}
              </div>
            )}

            <div className="pointer-events-none absolute bottom-4 left-4 right-4 flex justify-start">
              <div className="rounded-lg border border-white/60 bg-white/75 px-3.5 py-2 text-xs text-slate-700 shadow-md backdrop-blur-md" data-testid="tool-hint">
                {baseAdjust ? t("底图调整中：在画布上拖动可移动底图 · 大小在右侧面板调整 · Esc 退出") : toolHint(tool)}
                {draft && <span className="ml-2 font-mono text-sky-700">{t("· {n} 节点", { n: draft.length })}</span>}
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
              onReturnAlignBase={(f) => returnAlignBase.mutate(f)}
              onRemoveBase={() => removeBase.mutate()}
              baseBusy={uploadBase.isPending || removeBase.isPending || returnAlignBase.isPending}
              baseAdjust={baseAdjust}
              onBaseAdjustChange={toggleBaseAdjust}
              baseMode={baseMode}
              onBaseModeChange={setBaseMode}
              genAvailable={genAvailable}
              photoPanel={
                me.data?.local_mode ? (
                  <PhotoPanel
                    doc={doc}
                    apply={apply}
                    baseNatural={baseNatural}
                    selPhotoId={selPhotoId}
                    onSelectPhoto={setSelPhotoId}
                    onSelectSel={select}
                  />
                ) : undefined
              }
              genPanel={
                <GeneratePanel
                  doc={doc}
                  apply={apply}
                  center={genCenter}
                  onCenterChange={setGenCenter}
                  extent={genExtent}
                  onExtentChange={setGenExtent}
                  style={genStyle}
                  onStyleChange={setGenStyle}
                  job={genJob}
                  starting={genStarting}
                  onStart={() => void startGenerate()}
                />
              }
            />
          )}
          {doc && station === 4 && (
            <LayoutPanel doc={doc} apply={apply} onSheetOp={applySheetOp} baseNatural={baseNatural} selSponsor={selSponsor} onSelSponsor={setSelSponsor} brushMode={brushMode} onBrushModeChange={setBrushMode} brushRadius={brushRadius} onBrushRadiusChange={setBrushRadius} />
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
