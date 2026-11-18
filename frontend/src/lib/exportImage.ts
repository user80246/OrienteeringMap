import { tNow } from "@/lib/i18n";
import { buildPdf } from "@/lib/pdf";
import { controlNumbers, courseLengthMeters, courseSequence, formatDistance, unitsToMeters, U_PER_MM } from "@/lib/course";
import { cellTextValue as descText } from "@/lib/iofDesc";
import { ISOM } from "@/lib/symbols";
import { hasLayoutContent, layoutOf, type MapDoc } from "@/lib/types";
import { swapBaseHref } from "@/lib/baseFull";

function download(url: string, filename: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function serialize(svg: SVGSVGElement, width: number, height: number, fullRes?: string | null): string {
  const clone = svg.cloneNode(true) as SVGSVGElement;
  // Full-res base swap (local v1.27): exports serialise a clone,
  // so the stored original replaces the preview here without
  // touching the live sheet.
  if (fullRes) swapBaseHref(clone, fullRes);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  clone.removeAttribute("class");
  return new XMLSerializer().serializeToString(clone);
}

export function exportSvg(svg: SVGSVGElement, filename: string, fullRes?: string | null) {
  const vb = svg.viewBox.baseVal;
  const blob = new Blob([serialize(svg, vb.width, vb.height, fullRes)], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  download(url, filename);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Rasterise a sheet SVG (5 units/mm) to PNG. pxPerUnit=2 ≈ 254 dpi. */
export async function exportPng(svg: SVGSVGElement, filename: string, pxPerUnit = 2, fullRes?: string | null): Promise<void> {
  const vb = svg.viewBox.baseVal;
  const w = Math.round(vb.width * pxPerUnit);
  const h = Math.round(vb.height * pxPerUnit);
  const blob = new Blob([serialize(svg, w, h, fullRes)], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error(tNow("无法渲染地图")));
      img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error(tNow("浏览器不支持 Canvas"));
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0, w, h);
    const png = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!png) throw new Error(tNow("导出失败"));
    const pngUrl = URL.createObjectURL(png);
    download(pngUrl, filename);
    setTimeout(() => URL.revokeObjectURL(pngUrl), 1000);
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Rasterise a sheet SVG to JPEG bytes at the given pixels-per-unit. */
async function rasterizeJpeg(
  svg: SVGSVGElement,
  pxPerUnit: number,
  fullRes?: string | null,
): Promise<{ bytes: Uint8Array; w: number; h: number }> {
  const vb = svg.viewBox.baseVal;
  const w = Math.round(vb.width * pxPerUnit);
  const h = Math.round(vb.height * pxPerUnit);
  const blob = new Blob([serialize(svg, w, h, fullRes)], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error(tNow("无法渲染地图")));
      img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error(tNow("浏览器不支持 Canvas"));
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0, w, h);
    const jpg = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
    if (!jpg) throw new Error(tNow("导出失败"));
    return { bytes: new Uint8Array(await jpg.arrayBuffer()), w, h };
  } finally {
    URL.revokeObjectURL(url);
  }
}

const DESC_COLS = ["c", "d", "e", "f", "g", "h"] as const;
const SANS = "'Geist Variable', 'PingFang SC', 'Microsoft YaHei', sans-serif";
const MONO = "'Geist Mono Variable', 'JetBrains Mono Variable', monospace";

/**
 * Draw the control description table (same content/layout as
 * DescriptionSheet) onto a canvas and return it as JPEG bytes. Canvas text
 * uses the browser's real fonts, so Chinese cell values render correctly —
 * the reason the PDF export rasterises instead of embedding vector text.
 *
 * NOTE (gap #8): this PDF page 2 deliberately stays in TEXT mode even when
 * the on-screen/print description table is switched to pictorial mode -
 * this hand-written canvas mirror does not draw the IOF pictorial symbols.
 * The browser print area uses DescriptionSheet itself and honours the
 * 图形/文字 toggle; only this exported PDF table is text-only.
 *
 * Phase G: cell text goes through lib/iofDesc's resolution (vocab text,
 * or the picked symbol's Chinese name when only a symbol id is stored),
 * so palette-picked symbols still read truthfully on this text page.
 */
async function descriptionJpeg(
  doc: MapDoc,
  dpi: number,
): Promise<{ bytes: Uint8Array; w: number; h: number }> {
  const pxMm = dpi / 25.4; // px per mm
  const pageWmm = doc.width / U_PER_MM;
  const tableWmm = Math.min(120, pageWmm - 16);
  const rowHmm = 9;
  const colFrac = [0.08, 0.08, 0.14, 0.14, 0.14, 0.14, 0.14, 0.14];
  const colX: number[] = [0];
  colFrac.forEach((f) => colX.push(colX[colX.length - 1] + f * tableWmm));

  const seq = courseSequence(doc.controls);
  const nums = controlNumbers(doc.controls);
  const length = courseLengthMeters(doc.controls, doc.scale);
  const finish = seq.find((c) => c.kind === "finish");
  const lastBeforeFinish = finish ? seq[seq.length - 2] : undefined;
  const finishLeg =
    finish && lastBeforeFinish
      ? unitsToMeters(Math.hypot(finish.x - lastBeforeFinish.x, finish.y - lastBeforeFinish.y), doc.scale)
      : null;
  const bodyRows = seq.filter((c) => c.kind !== "finish");
  const rowCount = 3 + (seq.length === 0 ? 1 : bodyRows.length) + (finish ? 1 : 0);

  const W = Math.round(tableWmm * pxMm);
  const H = Math.round(rowCount * rowHmm * pxMm);
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error(tNow("浏览器不支持 Canvas"));
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, W, H);

  const ink = "#0f172a"; // slate-900, matches DescriptionSheet borders/text
  ctx.strokeStyle = ink;
  ctx.fillStyle = ink;
  ctx.lineWidth = Math.max(1, 0.25 * pxMm);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  const setFont = (mm: number, weight: number, family = SANS) => {
    ctx.font = `${weight} ${mm * pxMm}px ${family}`;
  };
  const fitText = (text: string, maxWmm: number, mm: number, weight: number, family = SANS) => {
    let size = mm;
    setFont(size, weight, family);
    const w = ctx.measureText(text).width;
    const max = maxWmm * pxMm;
    if (w > max && w > 0) {
      size = Math.max(1.8, (size * max) / w);
      setFont(size, weight, family);
    }
    return size;
  };
  const cellText = (
    text: string,
    colFrom: number,
    colTo: number,
    row: number,
    mm: number,
    weight: number,
    family = SANS,
    align: "center" | "left" = "center",
  ) => {
    const x0 = colX[colFrom];
    const x1 = colX[colTo];
    const y = (row + 0.5) * rowHmm * pxMm;
    fitText(text, x1 - x0 - 1.5, mm, weight, family);
    if (align === "left") {
      ctx.textAlign = "left";
      ctx.fillText(text, (x0 + 2) * pxMm, y);
      ctx.textAlign = "center";
    } else {
      ctx.fillText(text, ((x0 + x1) / 2) * pxMm, y);
    }
  };
  const cellRect = (colFrom: number, colTo: number, row: number, fill?: string) => {
    const x = colX[colFrom] * pxMm;
    const y = row * rowHmm * pxMm;
    const w = (colX[colTo] - colX[colFrom]) * pxMm;
    const h = rowHmm * pxMm;
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = ink;
    }
    ctx.strokeRect(x, y, w, h);
  };
  const spanRect = (colFrom: number, colTo: number, row: number, fill?: string) => cellRect(colFrom, colTo, row, fill);
  const gridRow = (row: number, fill?: string) => {
    for (let c = 0; c < 8; c++) cellRect(c, c + 1, row, fill);
  };

  // Row 0: map name. Row 1: course summary. Row 2: A–H headers.
  spanRect(0, 8, 0);
  cellText(doc.name, 0, 8, 0, 4.2, 700);
  spanRect(0, 3, 1);
  spanRect(3, 6, 1);
  spanRect(6, 8, 1);
  cellText(tNow("路线 A"), 0, 3, 1, 3.7, 600);
  cellText(formatDistance(length), 3, 6, 1, 3.7, 600, MONO);
  cellText(tNow("{count} 点", { count: bodyRows.filter((c) => c.kind === "control").length }), 6, 8, 1, 3.7, 400, MONO);
  gridRow(2, "#f1f5f9");
  ["A", "B", "C", "D", "E", "F", "G", "H"].forEach((t, i) => cellText(t, i, i + 1, 2, 3.7, 600));

  let row = 3;
  if (seq.length === 0) {
    spanRect(0, 8, row);
    ctx.fillStyle = "#64748b";
    cellText(tNow("在画布上放置起点、检查点和终点后自动生成"), 0, 8, row, 3.7, 400);
    ctx.fillStyle = ink;
    row++;
  }
  for (const c of bodyRows) {
    gridRow(row);
    if (c.kind === "start") {
      // Start triangle, stroked like CourseSwatch.
      const cx = ((colX[0] + colX[1]) / 2) * pxMm;
      const cy = (row + 0.5) * rowHmm * pxMm;
      const r = 2.6 * pxMm;
      ctx.strokeStyle = ISOM.course;
      ctx.lineWidth = 0.45 * pxMm;
      ctx.beginPath();
      ctx.moveTo(cx, cy - r);
      ctx.lineTo(cx + r * 0.87, cy + r * 0.5);
      ctx.lineTo(cx - r * 0.87, cy + r * 0.5);
      ctx.closePath();
      ctx.stroke();
      ctx.strokeStyle = ink;
      cellText(tNow("起点"), 1, 8, row, 3.7, 500, SANS, "left");
    } else {
      cellText(String(nums[c.id] ?? ""), 0, 1, row, 3.7, 700);
      cellText(c.code != null ? String(c.code) : "", 1, 2, row, 3.7, 400, MONO);
      DESC_COLS.forEach((k, i) => cellText(descText(c, k), i + 2, i + 3, row, 3.7, 400));
    }
    row++;
  }
  if (finish) {
    spanRect(0, 8, row);
    cellText(
      finishLeg !== null
        ? tNow("○ - - - - ◎  导航至终点 {dist} m", { dist: Math.round(finishLeg) })
        : tNow("○ - - - - ◎  导航至终点"),
      0,
      8,
      row,
      3.7,
      500,
    );
    row++;
  }

  const jpg = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
  if (!jpg) throw new Error(tNow("导出失败"));
  return { bytes: new Uint8Array(await jpg.arrayBuffer()), w: W, h: H };
}

/**
 * Print-faithful PDF export (gap #4): page 1 is the map sheet at its true
 * paper size, page 2 is the description table on the same paper. Raster
 * route at 300 dpi — see lib/pdf.ts for the rationale. The browser print
 * path (gap #3) remains the vector alternative.
 *
 * Phase H: when the map's finished-sheet layout is configured and puts
 * the description table on the sheet itself, the PDF is the single
 * finished-sheet page — the rasterised sheet SVG already contains the
 * pictorial on-sheet table, so a text-mode page 2 would only duplicate
 * it (and in the wrong mode). Unconfigured layouts keep the two pages.
 */
export async function exportPdf(svg: SVGSVGElement, doc: MapDoc, filename: string, fullRes?: string | null): Promise<void> {
  const DPI = 300;
  const pageWmm = doc.width / U_PER_MM;
  const pageHmm = doc.height / U_PER_MM;
  const sheet = await rasterizeJpeg(svg, DPI / (U_PER_MM * 25.4), fullRes);
  const layout = layoutOf(doc);
  const sheetPage = {
    pageWidthMm: pageWmm,
    pageHeightMm: pageHmm,
    jpeg: sheet.bytes,
    imgWidthPx: sheet.w,
    imgHeightPx: sheet.h,
    xMm: 0,
    yMm: 0,
    widthMm: pageWmm,
    heightMm: pageHmm,
  };
  if (hasLayoutContent(layout) && layout.show_desc) {
    const url = URL.createObjectURL(buildPdf([sheetPage]));
    download(url, filename);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  const desc = await descriptionJpeg(doc, DPI);
  const pxMm = DPI / 25.4;
  const descWmm = desc.w / pxMm;
  const descHmm = desc.h / pxMm;
  const blob = buildPdf([
    sheetPage,
    {
      pageWidthMm: pageWmm,
      pageHeightMm: pageHmm,
      jpeg: desc.bytes,
      imgWidthPx: desc.w,
      imgHeightPx: desc.h,
      xMm: (pageWmm - descWmm) / 2,
      yMm: 12,
      widthMm: descWmm,
      heightMm: descHmm,
    },
  ]);
  const url = URL.createObjectURL(blob);
  download(url, filename);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Read an image file and downscale it to a JPEG data URL (keeps the Mongo doc small). */
export function fileToDataUrl(file: File, maxSide = 2400): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(tNow("读取文件失败")));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error(tNow("无法识别的图片")));
      img.onload = () => {
        const k = Math.min(1, maxSide / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * k);
        canvas.height = Math.round(img.height * k);
        const ctx = canvas.getContext("2d");
        if (!ctx) return reject(new Error(tNow("浏览器不支持 Canvas")));
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
  });
}
