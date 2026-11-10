// Renders one IOF control-description symbol as inline SVG from the stroke
// data in lib/iof-symbols.ts (Purple Pen-derived, BSD - see that file's
// header). Vector output scales cleanly from screen to print.

import { getIofSymbol } from "@/lib/iofDesc";
import { symbolPaths, symbolViewBox } from "@/lib/iofGeometry";
import { cn } from "@/lib/utils";

interface Props {
  id: string;
  /** rendered height in px; width follows the symbol's box aspect */
  height: number;
  className?: string;
  title?: string;
}

export default function IofSymbol({ id, height, className, title }: Props) {
  const sym = getIofSymbol(id);
  if (!sym) return null;
  const width = (height * sym.box.width) / sym.box.height;
  return (
    <svg
      viewBox={symbolViewBox(sym)}
      width={width}
      height={height}
      className={cn("inline-block shrink-0", className)}
      role="img"
      aria-label={title ?? sym.name_zh_cn ?? sym.name_en ?? id}
      data-testid={`iof-symbol-${id}`}
    >
      {symbolPaths(sym).map((p, i) =>
        p.fill ? (
          <path key={i} d={p.d} fill="currentColor" stroke="none" />
        ) : (
          <path
            key={i}
            d={p.d}
            fill="none"
            stroke="currentColor"
            strokeWidth={p.width}
            strokeLinecap={p.cap ?? "round"}
            strokeLinejoin={p.join ?? "round"}
          />
        ),
      )}
    </svg>
  );
}
