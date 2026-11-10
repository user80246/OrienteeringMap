// Minimal, dependency-free PDF 1.4 writer: each page carries one JPEG image
// placed at an exact physical size. Written for the PDF export (gap #4):
// jsPDF / svg2pdf.js are not in this project's offline package mirror, and a
// vector route via jsPDF's stock fonts would drop the Chinese glyphs that
// appear in map names and marginalia — so the export rasterises in the
// browser (which renders the real fonts) at 300 dpi and embeds JPEG here.
// Fidelity note: pages are raster images at true physical size, not vector.

export interface PdfImagePage {
  pageWidthMm: number;
  pageHeightMm: number;
  jpeg: Uint8Array;
  imgWidthPx: number;
  imgHeightPx: number;
  /** Placement rectangle in mm, origin at the page's TOP-left corner. */
  xMm: number;
  yMm: number;
  widthMm: number;
  heightMm: number;
}

const MM_TO_PT = 72 / 25.4;
const encoder = new TextEncoder();

/** Up to 2 decimals, no trailing-zero noise. */
function num(n: number): string {
  return String(Math.round(n * 100) / 100);
}

export function buildPdf(pages: PdfImagePage[]): Blob {
  const parts: BlobPart[] = [];
  let offset = 0;
  const push = (data: string | Uint8Array) => {
    if (typeof data === "string") {
      parts.push(data);
      offset += encoder.encode(data).length;
    } else {
      parts.push(data as Uint8Array<ArrayBuffer>);
      offset += data.length;
    }
  };
  const objOffsets = new Map<number, number>();
  const beginObj = (id: number) => {
    objOffsets.set(id, offset);
    push(`${id} 0 obj\n`);
  };

  // Header + binary comment line (marks the file as binary for tools).
  push("%PDF-1.4\n");
  push(new Uint8Array([0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a]));

  const kids = pages.map((_, i) => `${3 + i * 3} 0 R`).join(" ");

  beginObj(1);
  push("<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");

  beginObj(2);
  push(`<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>\nendobj\n`);

  pages.forEach((p, i) => {
    const pageId = 3 + i * 3;
    const contentId = pageId + 1;
    const imageId = pageId + 2;
    const pageWPt = p.pageWidthMm * MM_TO_PT;
    const pageHPt = p.pageHeightMm * MM_TO_PT;
    // PDF origin is bottom-left; convert the top-left placement rect.
    const xPt = p.xMm * MM_TO_PT;
    const yPt = pageHPt - (p.yMm + p.heightMm) * MM_TO_PT;
    const wPt = p.widthMm * MM_TO_PT;
    const hPt = p.heightMm * MM_TO_PT;
    const content = `q\n${num(wPt)} 0 0 ${num(hPt)} ${num(xPt)} ${num(yPt)} cm\n/Im${i} Do\nQ\n`;

    beginObj(pageId);
    push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${num(pageWPt)} ${num(pageHPt)}] ` +
        `/Resources << /XObject << /Im${i} ${imageId} 0 R >> >> /Contents ${contentId} 0 R >>\nendobj\n`,
    );

    beginObj(contentId);
    push(`<< /Length ${encoder.encode(content).length} >>\nstream\n${content}endstream\nendobj\n`);

    beginObj(imageId);
    push(
      `<< /Type /XObject /Subtype /Image /Width ${p.imgWidthPx} /Height ${p.imgHeightPx} ` +
        `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${p.jpeg.length} >>\nstream\n`,
    );
    push(p.jpeg);
    push("\nendstream\nendobj\n");
  });

  const totalObjects = 2 + pages.length * 3;
  const xrefOffset = offset;
  let xref = `xref\n0 ${totalObjects + 1}\n0000000000 65535 f \n`;
  for (let id = 1; id <= totalObjects; id++) {
    xref += `${String(objOffsets.get(id) ?? 0).padStart(10, "0")} 00000 n \n`;
  }
  push(xref);
  push(`trailer\n<< /Size ${totalObjects + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`);

  return new Blob(parts, { type: "application/pdf" });
}
