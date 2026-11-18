import { useCallback, useEffect, useRef, useState } from "react";
import QRCode from "qrcode";
import { Brush, Camera, CheckCircle2, FileJson, ImagePlus, Loader2, MapPin, PackageOpen, Send, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useLang } from "@/lib/i18n";
import { nextControlCode } from "@/lib/course";
import { isOnSheet, matchVerdictImports, mergeVerdictImport, nearestRoadLine, parseVerdictJson, planFeatureApply, planVegetationApply, projectLatLon, CONTROL_ROLES, ROAD_BANDS, SHRUB_BANDS, SIZE_BANDS, VEG_GRADES } from "@/lib/geo";
import { deletePhotoFile, photoImageUrl, surveyPhotoFilename, uploadPhotoFile, uploadSurveyPhoto } from "@/lib/photos";
import { SYMBOL_BY_CODE, SYMBOLS, symbolName } from "@/lib/symbols";
import { buildSurveyPackage, startSurveySend, surveySendFetched } from "@/lib/surveySend";
import { parseSurveyResult, planSurveyImport, type SurveyImportCounts } from "@/lib/surveyImport";
import {
  geoAnchorOf,
  photosOf,
  surveyItemsOf,
  whiteoutStrokesOf,
  type Control,
  type Feature,
  type MapDoc,
  type MapPhoto,
  type PhotoVerdict,
  type Pt,
} from "@/lib/types";
import type { Sel } from "@/components/editor/Inspector";

type Apply = (fn: (d: MapDoc) => MapDoc, record?: boolean) => void;

const round1 = (n: number) => Math.round(n * 10) / 10;

/** Feature-verdict symbol choices: every point symbol in the
 *  catalog plus the building area (drawn as a square draft). */
const FEATURE_SYMBOL_CODES = [
  ...SYMBOLS.filter((s) => s.kind === "point").map((s) => s.code),
  "building",
];

/**
 * Photo markers on the editor canvas (station 2 only — editing
 * aids, never part of MapLayers, so they can never print). The
 * Editor's pointer handler finds them via data-pid: click selects,
 * drag moves (GPS under canopy is 5–15 m off; dragging IS the
 * correction workflow). Numbering matches the panel list order.
 */
export function PhotoMarkers({
  photos,
  k,
  selPhotoId,
}: {
  photos: MapPhoto[];
  k: number;
  selPhotoId: string | null;
}) {
  return (
    <g data-testid="photo-markers">
      {photos.map((p, i) => {
        if (p.x === null || p.y === null) return null;
        const sel = p.id === selPhotoId;
        const applied = p.verdict.applied_feature_id !== null;
        return (
          <g key={p.id} data-pid={p.id} data-testid={`photo-marker-${p.id}`} style={{ cursor: "move" }}>
            <circle cx={p.x} cy={p.y} r={15 / k} fill="transparent" />
            {sel && (
              <circle cx={p.x} cy={p.y} r={13.5 / k} fill="none" stroke="#0EA5E9" strokeWidth={1.6 / k} strokeDasharray={`${4 / k} ${3 / k}`} pointerEvents="none" />
            )}
            <circle cx={p.x} cy={p.y} r={9.5 / k} fill="#BE185D" stroke="#fff" strokeWidth={1.6 / k} pointerEvents="none" />
            <text x={p.x} y={p.y} textAnchor="middle" dominantBaseline="central" fontSize={10.5 / k} fontWeight={700} fill="#fff" pointerEvents="none">
              {i + 1}
            </text>
            {applied && (
              <circle cx={p.x + 8 / k} cy={p.y - 8 / k} r={3.6 / k} fill="#059669" stroke="#fff" strokeWidth={1.2 / k} pointerEvents="none" />
            )}
          </g>
        );
      })}
    </g>
  );
}

interface Props {
  doc: MapDoc;
  apply: Apply;
  /** Natural pixel size of the base image (projection needs the
   *  placement rect); null until the Editor has loaded it. */
  baseNatural: { w: number; h: number } | null;
  selPhotoId: string | null;
  onSelectPhoto: (id: string | null) => void;
  onSelectSel: (s: Sel | null) => void;
  /** Whiteout brush (local v1.20): the brush itself lives on the
   *  Editor canvas; the panel carries its controls. The strokes
   *  are the same doc.whiteout_strokes the station-4 brush edits. */
  brushMode: boolean;
  onBrushModeChange: (v: boolean) => void;
  brushRadius: number;
  onBrushRadiusChange: (v: number) => void;
}

export default function PhotoPanel({ doc, apply, baseNatural, selPhotoId, onSelectPhoto, onSelectSel, brushMode, onBrushModeChange, brushRadius, onBrushRadiusChange }: Props) {
  const { t } = useLang();
  const photos = photosOf(doc);
  const anchor = geoAnchorOf(doc);
  const sel = photos.find((p) => p.id === selPhotoId) ?? null;
  const [importing, setImporting] = useState(false);
  const [lightbox, setLightbox] = useState(false);
  const [radius, setRadius] = useState(25);
  const fileRef = useRef<HTMLInputElement>(null);
  const verdictFileRef = useRef<HTMLInputElement>(null);

  // ---- 发送实勘文件 (local v1.16) --------------------------------------
  // Assemble the survey package (base image + anchor + the survey
  // items stored at generation time + symbol palette), hand it to
  // the backend under a token URL, and wait in a dialog until the
  // phone browser fetches it. Only station-1-generated maps can
  // send: no geo anchor (imported base) or no stored checklist
  // (generated before v1.16) greys the button with the reason.
  const surveyItems = surveyItemsOf(doc);
  const canSendSurvey = !!anchor && surveyItems.length > 0;
  const judgedCount = surveyItems.filter((it) => it.verdict).length;
  const strokes = whiteoutStrokesOf(doc);
  const [sendBusy, setSendBusy] = useState(false);
  const [sendOpen, setSendOpen] = useState(false);
  const [sendAddress, setSendAddress] = useState("");
  const [sendSent, setSendSent] = useState(false);
  const sendPollRef = useRef<number | null>(null);
  // v1.17: the dialog shows a QR code of the (now fixed) address —
  // rendered locally by the bundled `qrcode` lib, no network use.
  // Drawn from a CALLBACK REF, not an effect: Radix mounts the
  // dialog content a commit after `open` flips, so an effect keyed
  // on sendOpen ran while the canvas did not exist yet and never
  // re-ran (the first v1.17 verification caught a permanently
  // blank 300x150 canvas). The callback fires the moment the
  // canvas node actually attaches, and again if the address
  // changes while it is mounted.
  const drawSendQr = useCallback(
    (node: HTMLCanvasElement | null) => {
      if (node && sendAddress) {
        void QRCode.toCanvas(node, sendAddress, {
          width: 248,
          margin: 2,
          errorCorrectionLevel: "M",
        }).catch(() => undefined);
      }
    },
    [sendAddress],
  );
  const stopSendPoll = () => {
    if (sendPollRef.current !== null) {
      window.clearInterval(sendPollRef.current);
      sendPollRef.current = null;
    }
  };
  useEffect(() => stopSendPoll, []);

  const onSendSurvey = async () => {
    if (!anchor || sendBusy) return;
    setSendBusy(true);
    try {
      const pkg = await buildSurveyPackage(doc, anchor);
      const started = await startSurveySend(doc.id, pkg);
      setSendAddress(started.address);
      setSendSent(false);
      setSendOpen(true);
      stopSendPoll();
      sendPollRef.current = window.setInterval(() => {
        void surveySendFetched(started.token)
          .then((fetched) => {
            if (fetched) {
              setSendSent(true);
              stopSendPoll();
            }
          })
          .catch(() => undefined);
      }, 2000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("发送实勘文件失败"));
    } finally {
      setSendBusy(false);
    }
  };

  const setPhoto = (id: string, patch: Partial<MapPhoto>) =>
    apply((d) => ({ ...d, photos: photosOf(d).map((p) => (p.id === id ? { ...p, ...patch } : p)) }), false);

  /** Verdict edits that change WHAT would be applied clear the
   *  application link — the map object belongs to the old verdict. */
  const setVerdict = (id: string, patch: Partial<PhotoVerdict>) => {
    const breaks = ["kind", "grade", "symbol", "width", "role", "code"].some((k) => k in patch);
    apply(
      (d) => ({
        ...d,
        photos: photosOf(d).map((p) =>
          p.id === id
            ? { ...p, verdict: { ...p.verdict, ...patch, ...(breaks ? { applied_feature_id: null } : {}) } }
            : p,
        ),
      }),
      false,
    );
  };

  // ---- import -------------------------------------------------------------
  const importFiles = async (files: File[]) => {
    if (files.length === 0 || importing) return;
    setImporting(true);
    let gpsCount = 0;
    let unlocated = 0;
    let outside = 0;
    let heic = false;
    // v1.20: failures carry their reason （文件名 + 具体原因） —
    // before, the surveyor only learned HOW MANY photos failed,
    // never why (a ZIP picked by mistake failed in silence).
    const failures: string[] = [];
    let firstId: string | null = null;
    for (const file of files) {
      try {
        const { photo, exif } = await uploadPhotoFile(doc.id, file);
        if (!firstId) firstId = photo.id;
        if (exif.format === "heic") heic = true;
        let rec: MapPhoto = photo;
        if (exif.lat !== null && exif.lon !== null && anchor && baseNatural && doc.base_image) {
          const pt = projectLatLon(anchor, doc, doc.base_transform, baseNatural, exif.lat, exif.lon);
          if (pt && isOnSheet(pt, doc, 120)) {
            rec = { ...photo, x: round1(pt[0]), y: round1(pt[1]), placed: "gps" };
            gpsCount++;
          } else if (pt) {
            outside++;
            unlocated++;
          } else {
            unlocated++;
          }
        } else {
          unlocated++;
        }
        const recFinal = rec;
        apply((d) => ({ ...d, photos: [...photosOf(d).filter((p) => p.id !== recFinal.id), recFinal] }), false);
      } catch (e) {
        failures.push(t("{file}：{reason}", { file: file.name, reason: e instanceof Error ? e.message : String(e) }));
      }
    }
    setImporting(false);
    if (firstId) onSelectPhoto(firstId);
    if (gpsCount > 0)
      toast.success(
        unlocated
          ? t("已导入 {total} 张照片：{gps} 张按 GPS 落位，{unlocated} 张未定位", { total: gpsCount + unlocated, gps: gpsCount, unlocated })
          : t("已导入 {total} 张照片：{gps} 张按 GPS 落位", { total: gpsCount + unlocated, gps: gpsCount }),
      );
    else if (unlocated > 0) toast.success(t("已导入 {n} 张照片（未定位，在下方列表逐张落位）", { n: unlocated }));
    if (outside > 0) toast.warning(t("{n} 张照片的 GPS 在本地图范围之外，已放进未定位列表", { n: outside }));
    if (heic) toast.warning(t("有照片是 iPhone 的 HEIC 格式：读不出 GPS，也可能显示不出来——请在相机设置里改「兼容性」拍摄，或先导出为 JPEG 再导入"));
    if (failures.length > 0) {
      toast.error(t("{n} 张照片导入失败", { n: failures.length }), {
        description: failures.slice(0, 3).join("\n") + (failures.length > 3 ? "\n" + t("另有 {n} 张同样失败", { n: failures.length - 3 }) : ""),
        duration: 10000,
      });
    }
  };

  // ---- survey-result package import (local v1.20) -------------------
  // The return leg of the survey loop: the phone app's 判读包
  // (kind "orimap-survey-result") lands here — verdicts onto the
  // survey items, added features/areas as editor objects through
  // the geo anchor, photos through the photo API. The plan is pure
  // (lib/surveyImport.ts); this handler executes it and reports.
  const resultFileRef = useRef<HTMLInputElement>(null);
  const [importingResult, setImportingResult] = useState(false);
  const [resultReport, setResultReport] = useState<
    (SurveyImportCounts & { photosImported: number; photosSkipped: number; photosFailed: number }) | null
  >(null);

  const importSurveyResult = async (file: File) => {
    if (importingResult) return;
    setImportingResult(true);
    try {
      const parsed = parseSurveyResult(await file.text());
      if ("error" in parsed) {
        toast.error(parsed.error);
        return;
      }
      const plan = planSurveyImport(doc, parsed.pkg, baseNatural);
      if (plan.fatal) {
        toast.error(plan.fatal, { duration: 10000 });
        return;
      }
      if (plan.itemPatches.size > 0 || plan.newFeatures.length > 0) {
        apply((d) => {
          let next = d;
          if (plan.itemPatches.size > 0) {
            next = {
              ...next,
              survey_items: surveyItemsOf(next).map((it) =>
                plan.itemPatches.has(it.id) ? { ...it, ...plan.itemPatches.get(it.id) } : it,
              ),
            };
          }
          if (plan.newFeatures.length > 0) {
            next = { ...next, features: [...next.features, ...plan.newFeatures] };
          }
          return next;
        });
      }
      // Photos: upload through the photo API, then GPS-place them
      // like a normal import. A package photo whose fix matches an
      // already-imported photo (≤ ~3 m) is the same photograph —
      // skip it rather than duplicating the panel.
      let photosImported = 0;
      let photosSkipped = 0;
      let photosFailed = 0;
      const existingPhotos = photosOf(doc);
      for (const ph of plan.photos) {
        const phLat = ph.lat;
        const phLon = ph.lon;
        // Dedupe: GPS photos match an existing photo by fix
        // proximity; a photo WITHOUT a fix matches by the filename
        // it was stored under on a previous import of the package.
        const gpsDup =
          phLat !== null &&
          phLon !== null &&
          existingPhotos.some(
            (p) =>
              p.lat !== null &&
              p.lon !== null &&
              Math.abs(p.lat - phLat) < 0.00003 &&
              Math.abs(p.lon - phLon) < 0.00003,
          );
        const nameDup =
          phLat === null &&
          phLon === null &&
          existingPhotos.some((p) => p.filename === surveyPhotoFilename(ph));
        if (gpsDup || nameDup) {
          photosSkipped++;
          continue;
        }
        try {
          const photo = await uploadSurveyPhoto(doc.id, ph);
          let rec: MapPhoto = photo;
          if (ph.lat !== null && ph.lon !== null && anchor && baseNatural && doc.base_image) {
            const pt = projectLatLon(anchor, doc, doc.base_transform, baseNatural, ph.lat, ph.lon);
            if (pt && isOnSheet(pt, doc, 120)) {
              rec = { ...photo, x: round1(pt[0]), y: round1(pt[1]), placed: "gps" };
            }
          }
          const recFinal = rec;
          apply((d) => ({ ...d, photos: [...photosOf(d).filter((p) => p.id !== recFinal.id), recFinal] }), false);
          photosImported++;
        } catch {
          photosFailed++;
        }
      }
      const report = { ...plan.counts, photosImported, photosSkipped, photosFailed };
      setResultReport(report);
      toast.success(
        t("判读包已导入：判读 {v} 项、地物 {f} 个、区域 {a} 个、照片 {p} 张", {
          v: report.verdictsApplied,
          f: report.featuresCreated,
          a: report.areasCreated,
          p: report.photosImported,
        }),
        { duration: 8000 },
      );
      if (plan.newFeatures.length > 0) {
        const first = plan.newFeatures[0];
        onSelectSel({ type: "feature", id: first.id });
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("判读包导入失败"));
    } finally {
      setImportingResult(false);
    }
  };

  const importVerdicts = async (file: File) => {
    try {
      const { entries, errors } = parseVerdictJson(await file.text());
      const matches = matchVerdictImports(photosOf(doc), entries);
      if (matches.size > 0) {
        apply(
          (d) => ({
            ...d,
            photos: photosOf(d).map((p) =>
              matches.has(p.id) ? { ...p, verdict: mergeVerdictImport(p.verdict, matches.get(p.id)!) } : p,
            ),
          }),
          false,
        );
        const first = photosOf(doc).find((p) => matches.has(p.id));
        if (first) onSelectPhoto(first.id);
        toast.success(t("判读结果已预填 {n} 张照片", { n: matches.size }));
      } else {
        toast.warning(t("判读文件里没有与已导入照片同名的条目"));
      }
      if (errors.length > 0) toast.error(errors[0]);
    } catch {
      toast.error(t("判读文件读取失败"));
    }
  };

  // ---- delete ---------------------------------------------------------------
  const deletePhoto = async (photo: MapPhoto) => {
    apply(
      (d) => ({
        ...d,
        photos: photosOf(d).filter((p) => p.id !== photo.id),
        features: d.features.map((f) => (f.photo_id === photo.id ? { ...f, photo_id: null } : f)),
        controls: d.controls.map((c) => (c.photo_id === photo.id ? { ...c, photo_id: null } : c)),
      }),
      false,
    );
    if (selPhotoId === photo.id) onSelectPhoto(null);
    try {
      await deletePhotoFile(doc.id, photo.id);
      toast.success(t("照片已删除"));
    } catch {
      toast.error(t("照片记录已移除，但文件删除失败"));
    }
  };

  // ---- apply verdicts ---------------------------------------------------------
  const linkVerdict = (d: MapDoc, photoId: string, targetId: string): MapDoc => ({
    ...d,
    photos: photosOf(d).map((p) =>
      p.id === photoId ? { ...p, verdict: { ...p.verdict, applied_feature_id: targetId } } : p,
    ),
  });

  const applyVegetation = (photo: MapPhoto) => {
    const plan = planVegetationApply(photo, radius);
    if (!plan) return;
    const f: Feature = {
      id: crypto.randomUUID(),
      symbol: plan.symbol,
      points: plan.points,
      text: null,
      surveyed: true,
      photo_id: photo.id,
    };
    apply((d) => linkVerdict({ ...d, features: [...d.features, f] }, photo.id, f.id));
    onSelectSel({ type: "feature", id: f.id });
    toast.success(t("已生成植被面（{name}），可在图上继续改形", { name: symbolName(plan.symbol) }));
  };

  const applyFeature = (photo: MapPhoto) => {
    const plan = planFeatureApply(photo);
    if (!plan) return;
    const f: Feature = {
      id: crypto.randomUUID(),
      symbol: plan.symbol,
      points: plan.points,
      text: null,
      surveyed: true,
      photo_id: photo.id,
    };
    apply((d) => linkVerdict({ ...d, features: [...d.features, f] }, photo.id, f.id));
    onSelectSel({ type: "feature", id: f.id });
    toast.success(t("已添加地物（{name}）", { name: symbolName(plan.symbol) }));
  };

  const applyRoad = (photo: MapPhoto) => {
    if (photo.x === null || photo.y === null || !photo.verdict.width) return;
    const near = nearestRoadLine(doc.features, [photo.x, photo.y], 60);
    if (!near) {
      toast.error(t("照片附近 12 mm 内没有道路线地物——请先在图上把这条路画出来，再应用道路判读"));
      return;
    }
    const target = photo.verdict.width;
    apply((d) =>
      linkVerdict(
        { ...d, features: d.features.map((f) => (f.id === near.feature.id ? { ...f, symbol: target, photo_id: photo.id } : f)) },
        photo.id,
        near.feature.id,
      ),
    );
    onSelectSel({ type: "feature", id: near.feature.id });
    toast.success(t("已把最近的道路改为「{name}」", { name: ROAD_BANDS.find((b) => b.symbol === target)?.name ?? target }));
  };

  const applyControl = (photo: MapPhoto) => {
    if (photo.x === null || photo.y === null || !photo.verdict.role) return;
    const role = photo.verdict.role;
    const x = photo.x;
    const y = photo.y;
    let targetId = "";
    apply((d) => {
      const existing = role !== "control" ? d.controls.find((c) => c.kind === role) : undefined;
      if (existing) {
        targetId = existing.id;
        return linkVerdict(
          { ...d, controls: d.controls.map((c) => (c.id === existing.id ? { ...c, x, y, photo_id: photo.id } : c)) },
          photo.id,
          existing.id,
        );
      }
      const c: Control = {
        id: crypto.randomUUID(),
        kind: role,
        x,
        y,
        code: role === "control" ? photo.verdict.code ?? nextControlCode(d.controls) : null,
        c: "",
        d: "",
        e: "",
        f: "",
        g: "",
        h: "",
        photo_id: photo.id,
      };
      targetId = c.id;
      return linkVerdict({ ...d, controls: [...d.controls, c] }, photo.id, c.id);
    });
    if (targetId) onSelectSel({ type: "control", id: targetId });
    const hadRole = doc.controls.some((c) => c.kind === role);
    toast.success(
      role === "control"
        ? t("已设检查点（到第三站「线路设计」里可以改编号、补说明表）")
        : role === "start"
          ? hadRole
            ? t("已把起点 ▲移到照片位置")
            : t("已设起点 ▲")
          : hadRole
            ? t("已把终点 ◎移到照片位置")
            : t("已设终点 ◎"),
    );
  };

  const applyCurrent = () => {
    if (!sel) return;
    if (sel.verdict.kind === "vegetation") applyVegetation(sel);
    else if (sel.verdict.kind === "feature") applyFeature(sel);
    else if (sel.verdict.kind === "road") applyRoad(sel);
    else if (sel.verdict.kind === "control") applyControl(sel);
  };

  const canApply = (p: MapPhoto): boolean => {
    if (p.x === null || p.y === null) return false;
    const v = p.verdict;
    if (v.kind === "vegetation") return !!v.grade;
    if (v.kind === "feature") return !!v.symbol;
    if (v.kind === "road") return !!v.width;
    if (v.kind === "control") return !!v.role;
    return false;
  };

  const selIdx = sel ? photos.findIndex((p) => p.id === sel.id) : -1;
  const selRoadNear =
    sel && sel.x !== null && sel.y !== null ? nearestRoadLine(doc.features, [sel.x, sel.y], 60) : null;
  const appliedTarget = sel?.verdict.applied_feature_id
    ? (doc.features.find((f) => f.id === sel.verdict.applied_feature_id) ??
      doc.controls.find((c) => c.id === sel.verdict.applied_feature_id))
    : undefined;

  const selCls = "h-8 w-full rounded-md border border-slate-200 bg-white px-1.5 text-xs outline-none focus:ring-2 focus:ring-pink-200";

  return (
    <div className="space-y-3" data-testid="photo-panel">
      <div>
        <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Field photos</p>
        <h3 className="font-heading text-base font-semibold">{t("现场照片修图")}</h3>
        <p className="prose-hint mt-1 text-xs leading-relaxed text-slate-500">
          {t("导入带 GPS 的现场照片：有地理锚点的图会自动落位（林下 GPS 有 5–15 米误差，图上拖动标记修正）；逐张判读后一键应用成植被面、地物、道路等级或起点/终点/检查点。")}
        </p>
      </div>

      <div className="flex gap-1.5">
        <Button size="sm" className="flex-1" disabled={importing} onClick={() => fileRef.current?.click()} data-testid="photo-import-button">
          {importing ? <Loader2 className="size-4 animate-spin" /> : <ImagePlus className="size-4" />} {t("导入照片")}
        </Button>
        <Button size="sm" variant="outline" onClick={() => verdictFileRef.current?.click()} data-testid="photo-verdict-import-button" title={t("导入判读结果 JSON（按文件名预填）")}>
          <FileJson className="size-4" /> {t("判读")}
        </Button>
      </div>
      <Button
        size="sm"
        variant="outline"
        className="w-full"
        disabled={!canSendSurvey || sendBusy}
        onClick={() => void onSendSurvey()}
        data-testid="survey-send-button"
        title={t("把本图的实勘包（底图 + 实勘清单）发到手机：在手机浏览器打开提示的地址下载，再导入「实勘助手」")}
      >
        {sendBusy ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />} {t("发送实勘文件")}
      </Button>
      {!anchor && (
        <p className="prose-hint rounded-md bg-amber-50 px-2.5 py-1.5 text-[11px] leading-snug text-amber-800" data-testid="survey-send-no-anchor-note">
          {t("发送实勘文件不可用：本图没有地理锚点（底图不是在第一站生成的，如导入的成品图）——只有第一站生成的图才能发送实勘包到手机。")}
        </p>
      )}
      {anchor && surveyItems.length === 0 && (
        <p className="prose-hint rounded-md bg-amber-50 px-2.5 py-1.5 text-[11px] leading-snug text-amber-800" data-testid="survey-send-no-items-note">
          {t("发送实勘文件不可用：本图的实勘清单未保存（清单自本地版 v1.16 起随底图生成一起保存）——在第一站重新生成一次底图后即可发送。")}
        </p>
      )}
      <Button
        size="sm"
        variant="outline"
        className="w-full"
        disabled={importingResult}
        onClick={() => resultFileRef.current?.click()}
        data-testid="survey-result-import-button"
        title={t("导入手机「实勘助手」导出的判读包：判读结论、新增地物、区域和照片一次落图")}
      >
        {importingResult ? <Loader2 className="size-4 animate-spin" /> : <PackageOpen className="size-4" />} {t("导入判读包")}
      </Button>
      {resultReport && (
        <div className="space-y-0.5 rounded-md bg-slate-50 px-2.5 py-2 text-[11px] leading-relaxed text-slate-600" data-testid="survey-result-report">
          <p className="font-medium text-slate-700">{t("判读包导入结果")}</p>
          <p>{t("判读结论：落图 {a} 项，跳过 {b} 项", { a: resultReport.verdictsApplied, b: resultReport.verdictsSkipped })}</p>
          <p>
            {t("新增地物：{a} 个（其中线状端点 {e} 个，已按点落图，待在图上连成线），重复 {d} 个，跳过 {s} 个", {
              a: resultReport.featuresCreated,
              e: resultReport.featureEndpoints,
              d: resultReport.featuresDuplicate,
              s: resultReport.featuresSkipped,
            })}
          </p>
          <p>
            {t("新增区域：{a} 个，重复 {d} 个，跳过 {s} 个", {
              a: resultReport.areasCreated,
              d: resultReport.areasDuplicate,
              s: resultReport.areasSkipped,
            })}
          </p>
          <p>
            {t("照片：导入 {a} 张，已有同位置照片跳过 {b} 张，失败 {c} 张", {
              a: resultReport.photosImported,
              b: resultReport.photosSkipped,
              c: resultReport.photosFailed,
            })}
          </p>
        </div>
      )}
      <input
        ref={fileRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,.heic,.heif"
        multiple
        className="hidden"
        data-testid="photo-import-input"
        onChange={(e) => {
          const fs = Array.from(e.target.files ?? []);
          e.target.value = "";
          void importFiles(fs);
        }}
      />
      <input
        ref={verdictFileRef}
        type="file"
        accept=".json,application/json"
        className="hidden"
        data-testid="photo-verdict-import-input"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void importVerdicts(f);
        }}
      />
      <input
        ref={resultFileRef}
        type="file"
        accept=".json,application/json"
        className="hidden"
        data-testid="survey-result-import-input"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void importSurveyResult(f);
        }}
      />

      {!anchor && (
        <p className="prose-hint rounded-md bg-amber-50 px-2.5 py-1.5 text-[11px] leading-snug text-amber-800" data-testid="photo-no-anchor-note">
          {t("本图没有地理锚点（底图不是在第一站生成的）：照片不会自动落位，导入后在列表里点「放到图中央」，再在图上把标记拖到正确位置。")}
        </p>
      )}
      {anchor && anchor.declination === null && (
        <p className="prose-hint rounded-md bg-amber-50 px-2.5 py-1.5 text-[11px] leading-snug text-amber-800" data-testid="photo-no-decl-note">
          {t("本图锚点缺磁偏角数据，照片不会自动落位（落位需手动，见上）。")}
        </p>
      )}

      {photos.length > 0 && (
        <ul className="max-h-56 space-y-0.5 overflow-y-auto pr-0.5" data-testid="photo-list">
          {photos.map((p, i) => {
            const placed = p.x !== null && p.y !== null;
            return (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => onSelectPhoto(p.id)}
                  data-testid={`photo-item-${p.id}`}
                  className={`flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs transition-colors ${
                    sel?.id === p.id ? "bg-pink-50 text-slate-900" : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  <img src={photoImageUrl(doc.id, p.id)} alt="" className="size-8 shrink-0 rounded object-cover" loading="lazy" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">
                      {i + 1}. {p.filename || t("照片")}
                    </span>
                    <span className="block text-[10px] text-slate-400">
                      {placed ? (p.placed === "gps" ? t("GPS 落位") : t("手动落位")) : t("未定位")}
                      {p.verdict.applied_feature_id ? t(" · 已应用") : p.verdict.kind ? t(" · 已判读") : ""}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {photos.length === 0 && (
        <p className="prose-hint px-1 text-xs text-slate-400" data-testid="photo-empty">{t("还没有导入照片。实勘时用手机拍照（开定位），回来在这里导入。")}</p>
      )}

      {sel && (
        <div className="space-y-2.5 border-t border-slate-100 pt-3" data-testid="photo-detail">
          <div className="flex items-start gap-2">
            <button type="button" onClick={() => setLightbox(true)} className="shrink-0" title={t("点击放大")} data-testid="photo-thumb">
              <img src={photoImageUrl(doc.id, sel.id)} alt={sel.filename} className="h-20 w-24 rounded-md object-cover ring-1 ring-slate-200" />
            </button>
            <div className="min-w-0 flex-1 text-[11px] leading-relaxed text-slate-500">
              <p className="truncate font-medium text-slate-700" data-testid="photo-filename">
                {selIdx + 1}. {sel.filename || t("照片")}
              </p>
              <p data-testid="photo-meta-coords">
                {sel.lat !== null && sel.lon !== null ? `GPS ${sel.lat.toFixed(6)}, ${sel.lon.toFixed(6)}` : t("无 GPS 坐标")}
                {sel.heading !== null ? t(" · 朝向 {deg}°", { deg: Math.round(sel.heading) }) : ""}
              </p>
              <p>{sel.taken_at ? t("拍摄 {time}", { time: sel.taken_at.replace("T", " ") }) : t("无拍摄时间")}</p>
              <p data-testid="photo-meta-pos">
                {sel.x !== null && sel.y !== null
                  ? sel.placed === "gps"
                    ? t("图上位置 {x}, {y}（GPS 投影，可拖动修正）", { x: sel.x, y: sel.y })
                    : t("图上位置 {x}, {y}（手动落位）", { x: sel.x, y: sel.y })
                  : t("尚未落位")}
              </p>
              {sel.verdict.applied_feature_id && (
                <p className="font-semibold text-emerald-600" data-testid="photo-applied-chip">
                  {appliedTarget && "symbol" in appliedTarget
                    ? t("已应用：{name}", { name: symbolName((appliedTarget as Feature).symbol) })
                    : appliedTarget
                      ? (appliedTarget as Control).kind === "control"
                        ? t("已应用：检查点 {code}", { code: (appliedTarget as Control).code ?? "" })
                        : (appliedTarget as Control).kind === "start"
                          ? t("已应用：起点 ▲")
                          : t("已应用：终点 ◎")
                      : t("已应用")}
                </p>
              )}
            </div>
            <Button size="icon-sm" variant="ghost" onClick={() => void deletePhoto(sel)} title={t("删除这张照片")} data-testid="photo-delete">
              <Trash2 className="size-4 text-slate-400" />
            </Button>
          </div>

          {sel.x === null || sel.y === null ? (
            <Button
              size="sm"
              variant="outline"
              className="w-full"
              data-testid="photo-place-center"
              onClick={() => setPhoto(sel.id, { x: round1(doc.width / 2), y: round1(doc.height / 2), placed: "manual" })}
            >
              <MapPin className="size-4" /> {t("放到图中央（再到图上拖到正确位置）")}
            </Button>
          ) : null}

          <div>
            <p className="mb-1.5 text-xs font-medium text-slate-500">{t("判读类型")}</p>
            <div className="grid grid-cols-4 gap-1" role="radiogroup" aria-label={t("判读类型")}>
              {(
                [
                  ["vegetation", "植被"],
                  ["feature", "地物"],
                  ["road", "道路"],
                  ["control", "设点"],
                ] as const
              ).map(([kind, name]) => (
                <button
                  key={kind}
                  type="button"
                  role="radio"
                  aria-checked={sel.verdict.kind === kind}
                  onClick={() => setVerdict(sel.id, { kind })}
                  data-testid={`photo-kind-${kind}`}
                  className={`rounded-md px-1 py-1.5 text-xs font-medium transition-colors ${
                    sel.verdict.kind === kind ? "bg-[#BE185D] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {t(name)}
                </button>
              ))}
            </div>
          </div>

          {sel.verdict.kind === "vegetation" && (
            <div className="space-y-2" data-testid="photo-verdict-vegetation">
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-500">{t("植被等级")}</span>
                <select className={selCls} value={sel.verdict.grade ?? ""} onChange={(e) => setVerdict(sel.id, { grade: e.target.value || null })} data-testid="photo-grade-select">
                  <option value="">{t("选择等级…")}</option>
                  {VEG_GRADES.map((g) => (
                    <option key={g.grade} value={g.grade}>
                      {g.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-500">{t("灌木高度（判读依据）")}</span>
                <select className={selCls} value={sel.verdict.shrub ?? ""} onChange={(e) => setVerdict(sel.id, { shrub: e.target.value || null })} data-testid="photo-shrub-select">
                  <option value="">{t("未记录")}</option>
                  {SHRUB_BANDS.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-500">{t("生成面半径（图上单位，5 = 1 mm）")}</span>
                <input type="number" min={5} max={200} step={5} className={selCls} value={radius} onChange={(e) => setRadius(Number(e.target.value) || 25)} data-testid="photo-radius-input" />
              </label>
            </div>
          )}

          {sel.verdict.kind === "feature" && (
            <div className="space-y-2" data-testid="photo-verdict-feature">
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-500">{t("地物类型")}</span>
                <select className={selCls} value={sel.verdict.symbol ?? ""} onChange={(e) => setVerdict(sel.id, { symbol: e.target.value || null })} data-testid="photo-symbol-select">
                  <option value="">{t("选择地物…")}</option>
                  {FEATURE_SYMBOL_CODES.map((code) => (
                    <option key={code} value={code}>
                      {symbolName(code)}（{SYMBOL_BY_CODE[code]?.isom ?? ""}）
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-500">{t("大小")}</span>
                <select className={selCls} value={sel.verdict.size ?? "中"} onChange={(e) => setVerdict(sel.id, { size: e.target.value })} data-testid="photo-size-select">
                  {SIZE_BANDS.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <p className="prose-hint text-[11px] leading-snug text-slate-400">{t("点符号按 ISOM 标准尺寸绘制，大小档记入判读；建筑物按大小档生成方形草稿，可继续改形。")}</p>
            </div>
          )}

          {sel.verdict.kind === "road" && (
            <div className="space-y-2" data-testid="photo-verdict-road">
              <p className="text-xs font-medium text-slate-500">{t("道路宽窄")}</p>
              <div className="grid grid-cols-3 gap-1" role="radiogroup" aria-label={t("道路宽窄")}>
                {ROAD_BANDS.map((b) => (
                  <button
                    key={b.symbol}
                    type="button"
                    role="radio"
                    aria-checked={sel.verdict.width === b.symbol}
                    onClick={() => setVerdict(sel.id, { width: b.symbol })}
                    data-testid={`photo-width-${b.symbol}`}
                    className={`rounded-md px-1 py-1.5 text-xs font-medium transition-colors ${
                      sel.verdict.width === b.symbol ? "bg-[#BE185D] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {b.name}
                  </button>
                ))}
              </div>
              <p className="text-[11px] leading-snug text-slate-400" data-testid="photo-road-near">
                {sel.x === null || sel.y === null
                  ? t("照片落位后，应用会改离它最近的一条道路线。")
                  : selRoadNear
                    ? t("将改最近的道路：{name}（距照片约 {mm} mm）", { name: symbolName(selRoadNear.feature.symbol), mm: (selRoadNear.dist / 5).toFixed(1) })
                    : t("照片附近 12 mm 内没有道路线地物——先在图上画出这条路，再应用。")}
              </p>
            </div>
          )}

          {sel.verdict.kind === "control" && (
            <div className="space-y-2" data-testid="photo-verdict-control">
              <p className="text-xs font-medium text-slate-500">{t("这个位置是")}</p>
              <div className="grid grid-cols-3 gap-1" role="radiogroup" aria-label={t("设点用途")}>
                {CONTROL_ROLES.map((r) => (
                  <button
                    key={r.role}
                    type="button"
                    role="radio"
                    aria-checked={sel.verdict.role === r.role}
                    onClick={() => setVerdict(sel.id, { role: r.role })}
                    data-testid={`photo-role-${r.role}`}
                    className={`rounded-md px-1 py-1.5 text-xs font-medium transition-colors ${
                      sel.verdict.role === r.role ? "bg-[#BE185D] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {r.name}
                  </button>
                ))}
              </div>
              {sel.verdict.role === "control" && (
                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-slate-500">{t("检查点编号（可空，第三站可补）")}</span>
                  <input
                    type="number"
                    min={1}
                    max={999}
                    className={selCls}
                    value={sel.verdict.code ?? ""}
                    placeholder={t("留空自动编号")}
                    onChange={(e) => setVerdict(sel.id, { code: e.target.value ? Number(e.target.value) : null })}
                    data-testid="photo-code-input"
                  />
                </label>
              )}
              <p className="prose-hint text-[11px] leading-snug text-slate-400">
                {t("应用后写入本图的检查点数据（与第三站「线路设计」同一套）：第三站能直接改编号、补说明表、连线。起点/终点已有时，应用会把它移到照片位置。")}
              </p>
            </div>
          )}

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-500">{t("备注")}</span>
            <textarea
              className="min-h-12 w-full rounded-md border border-slate-200 bg-white px-1.5 py-1 text-xs outline-none focus:ring-2 focus:ring-pink-200"
              value={sel.verdict.note}
              placeholder={t("现场备注，如：倒木旁的大石，约 1.2 米高")}
              onChange={(e) => setVerdict(sel.id, { note: e.target.value })}
              data-testid="photo-note-input"
            />
          </label>

          <Button
            size="sm"
            className="w-full"
            disabled={!canApply(sel) || sel.verdict.applied_feature_id !== null}
            onClick={applyCurrent}
            data-testid="photo-apply"
          >
            <Camera className="size-4" />
            {sel.verdict.applied_feature_id !== null ? t("已应用到地图") : sel.x === null || sel.y === null ? t("先落位再应用") : t("应用到地图")}
          </Button>
        </div>
      )}

      {/* Whiteout brush (local v1.20): the same doc.whiteout_strokes
          the station-4 brush edits, exposed here because survey
          correction is where wrong base lines get erased — before
          v1.20 the only brush sat in the layout station, breaking
          the correction flow. The Editor canvas runs the brush
          while brushMode is on. */}
      <div className="space-y-2 border-t border-slate-100 pt-3" data-testid="survey-brush-section">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs font-medium text-slate-500">{t("图白刷（擦除底图错线）")}</p>
          <Button
            size="sm"
            variant={brushMode ? "default" : "outline"}
            onClick={() => onBrushModeChange(!brushMode)}
            data-testid="survey-brush-toggle"
          >
            <Brush className="size-4" /> {brushMode ? t("刷白中…点此退出") : t("开始刷白")}
          </Button>
        </div>
        <div className="space-y-1">
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span>{t("笔尖大小")}</span>
            <span className="font-mono">{t("直径 ≈ {d} mm", { d: ((brushRadius * 2) / 5).toFixed(1) })}</span>
          </div>
          <input
            type="range"
            min={4}
            max={90}
            step={2}
            value={brushRadius}
            onChange={(e) => onBrushRadiusChange(Number(e.target.value))}
            className="w-full accent-[#BE185D]"
            data-testid="survey-brush-size"
          />
          <div className="flex justify-between text-[10px] text-slate-400">
            <span>{t("小 · 修细节")}</span>
            <span>{t("中 · 刷边角")}</span>
            <span>{t("大 · 整片清场")}</span>
          </div>
        </div>
        {brushMode && (
          <p className="prose-hint text-[11px] leading-relaxed text-slate-400" data-testid="survey-brush-hint">
            {t("在中间图上按住拖动刷白，松手即成一笔；Esc 退出刷白。刷白只盖底图，之后在原处描对的线即可。")}
          </p>
        )}
        {strokes.length > 0 && (
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5">
            <span className="text-[11px] text-slate-600" data-testid="survey-brush-status">
              {t("已刷 {n} 笔", { n: strokes.length })}
            </span>
            <span className="flex gap-1">
              <Button
                variant="ghost"
                size="sm"
                className="h-6 text-[11px] text-slate-500"
                data-testid="survey-brush-undo"
                onClick={() => apply((d) => ({ ...d, whiteout_strokes: whiteoutStrokesOf(d).slice(0, -1) }))}
              >
                {t("撤销上一笔")}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-6 text-[11px] text-red-500"
                data-testid="survey-brush-clear"
                onClick={() => {
                  apply((d) => ({ ...d, whiteout_strokes: [] }));
                  toast.success(t("已清除全部刷白，地图内容恢复"));
                }}
              >
                {t("全部清除")}
              </Button>
            </span>
          </div>
        )}
      </div>

      {/* Survey checklist verdict status (local v1.20): the items
          station 1 stored and 发送实勘文件 sends out — after a
          判读包 import their verdicts land here. */}
      {surveyItems.length > 0 && (
        <div className="space-y-1.5 border-t border-slate-100 pt-3" data-testid="survey-items-section">
          <p className="text-xs font-medium text-slate-500">{t("实勘清单判读状态")}</p>
          <p className="text-[11px] text-slate-500" data-testid="survey-items-summary">
            {t("已判读 {done} / 共 {total} 项", { done: judgedCount, total: surveyItems.length })}
          </p>
          <ul className="max-h-64 space-y-0.5 overflow-y-auto pr-0.5" data-testid="survey-items-list">
            {surveyItems.map((it) => (
              <li
                key={it.id}
                data-testid={`survey-item-${it.id}`}
                className="flex items-center gap-1.5 rounded px-1.5 py-0.5 text-[11px] text-slate-600"
              >
                <span className="shrink-0 font-mono text-slate-400">{it.id}</span>
                <span className="min-w-0 flex-1 truncate">
                  {it.type}
                  {it.grade ? ` ${it.grade}` : ""}
                </span>
                {it.verdict ? (
                  <span className="shrink-0 rounded bg-emerald-50 px-1 py-px font-medium text-emerald-700">{it.verdict}</span>
                ) : (
                  <span className="shrink-0 text-slate-300">{t("未判读")}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      <Dialog
        open={sendOpen}
        onOpenChange={(o) => {
          setSendOpen(o);
          if (!o) stopSendPoll();
        }}
      >
        <DialogContent data-testid="survey-send-dialog">
          <DialogHeader>
            <DialogTitle>{t("发送实勘文件")}</DialogTitle>
            <DialogDescription>
              {t("用手机扫下面的二维码（或在手机浏览器打开地址）下载本图的实勘包；下载完成后，在手机的「实勘助手」里导入该文件即可开始实勘。")}
            </DialogDescription>
          </DialogHeader>
          {sendSent ? (
            <div className="flex items-center gap-2 rounded-md bg-emerald-50 px-3 py-2.5 text-sm text-emerald-800" data-testid="survey-send-done">
              <CheckCircle2 className="size-5 shrink-0" />
              {t("已发送 — 手机已下载实勘包。")}
            </div>
          ) : (
            <>
              <div className="flex flex-col items-center gap-1.5">
                <canvas ref={drawSendQr} data-testid="survey-send-qr" className="rounded-md bg-white" />
                <p className="prose-hint text-xs text-slate-500">{t("手机扫码打开 — 地址固定不变，每次发送都是这个地址")}</p>
              </div>
              <p className="rounded-md bg-slate-100 px-3 py-2.5 font-mono text-base break-all select-all" data-testid="survey-send-address">
                {sendAddress}
              </p>
              <p className="flex items-center gap-2 text-sm text-slate-600" data-testid="survey-send-waiting">
                <Loader2 className="size-4 shrink-0 animate-spin" />
                {t("等待手机打开地址下载…（手机需与电脑在同一网络，且 Tailscale 已连接）")}
              </p>
            </>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setSendOpen(false);
                stopSendPoll();
              }}
            >
              {sendSent ? t("完成") : t("取消")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {lightbox && sel && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-6" onClick={() => setLightbox(false)} data-testid="photo-lightbox">
          <img src={photoImageUrl(doc.id, sel.id)} alt={sel.filename} className="max-h-full max-w-full rounded-lg object-contain" />
          <button type="button" className="absolute right-4 top-4 rounded-full bg-white/90 p-1.5 text-slate-700" onClick={() => setLightbox(false)} aria-label={t("关闭大图")}>
            <X className="size-5" />
          </button>
        </div>
      )}
    </div>
  );
}
