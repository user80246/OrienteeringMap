// Purple Pen-style symbol picker for one pictorial description column
// (Phase G). The field's button shows the current symbol (or its text);
// clicking opens a palette of the column's FULL IOF symbol set, built
// from the symbol data (lib/iofDesc.paletteFor), not from the vocab
// lists. Picking a tile writes back both representations: the explicit
// symbol id (c_sym..h_sym) always, and the vocab text — the twin vocab
// label when the symbol has one, else the symbol's Chinese name — so
// text mode and the text-only PDF table stay truthful.

import { useState } from "react";
import { ChevronDown, Eraser } from "lucide-react";
import IofSymbol from "@/components/IofSymbol";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  SYM_FIELD,
  cellSymbolId,
  cellTextValue,
  iofSymbolName,
  paletteFor,
  vocabLabelForSymbol,
  type PictorialColumn,
} from "@/lib/iofDesc";
import { useLang } from "@/lib/i18n";
import type { IofSymbolEntry } from "@/lib/iof-symbols";
import type { Control } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Props {
  label: string;
  col: PictorialColumn;
  control: Control;
  onChange: (patch: Partial<Control>) => void;
  testId: string;
}

export default function DescSymbolField({ label, col, control, onChange, testId }: Props) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const currentId = cellSymbolId(control, col);
  const currentText = cellTextValue(control, col);
  const groups = paletteFor(col);

  const pick = (entry: IofSymbolEntry | null) => {
    if (entry === null) {
      onChange({ [col]: "", [SYM_FIELD[col]]: null } as Partial<Control>);
    } else {
      const twin = vocabLabelForSymbol(col, entry.id);
      onChange({
        [col]: twin ?? entry.name_zh_cn,
        [SYM_FIELD[col]]: entry.id,
      } as Partial<Control>);
    }
    setOpen(false);
  };

  return (
    <div className="space-y-1">
      <Label className="text-xs text-slate-500">{label}</Label>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          type="button"
          data-testid={testId}
          className="flex h-8 w-full items-center justify-between gap-1 rounded-md border border-slate-300 bg-white px-2 text-sm shadow-xs transition-colors hover:border-slate-400"
        >
          <span className="flex min-w-0 items-center gap-1.5">
            {currentId ? (
              <>
                <IofSymbol id={currentId} height={17} />
                <span className="truncate text-slate-700">{currentText}</span>
              </>
            ) : currentText ? (
              <span className="truncate text-slate-700">{currentText}</span>
            ) : (
              <span className="text-slate-400">—</span>
            )}
          </span>
          <ChevronDown className="size-3.5 shrink-0 text-slate-400" />
        </PopoverTrigger>
        <PopoverContent align="start" className="w-[22rem] max-w-[92vw] p-2" data-testid={`${testId}-palette`}>
          <div className="max-h-[48vh] overflow-y-auto">
            <button
              type="button"
              onClick={() => pick(null)}
              data-testid={`${testId}-clear`}
              className={cn(
                "mb-1 flex w-full items-center gap-2 rounded px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100",
                !currentId && !currentText && "bg-pink-50 ring-1 ring-[#BE185D]/40",
              )}
            >
              <Eraser className="size-3.5" /> {t("清除（空）")}
            </button>
            {groups.map((group, gi) => (
              <div key={gi} className="mt-1">
                {group.title && (
                  <p className="px-0.5 pt-1 pb-1 font-mono text-[10px] tracking-widest text-slate-400 uppercase">
                    {t(group.title)}
                  </p>
                )}
                <div className="grid grid-cols-8 gap-1">
                  {group.symbols.map((entry) => {
                    const selected = entry.id === currentId;
                    return (
                      <button
                        key={entry.id}
                        type="button"
                        title={`${entry.id} ${iofSymbolName(entry.id)}`}
                        onClick={() => pick(entry)}
                        data-testid={`${testId}-sym-${entry.id}`}
                        className={cn(
                          "flex flex-col items-center gap-0.5 rounded p-1 transition-colors hover:bg-slate-100",
                          selected && "bg-pink-100 ring-1 ring-[#BE185D]",
                        )}
                      >
                        <IofSymbol id={entry.id} height={20} />
                        <span className="w-full truncate text-center text-[9px] leading-tight text-slate-600">
                          {iofSymbolName(entry.id)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          <p className="prose-hint px-0.5 pt-1 text-[10px] leading-snug text-slate-400">
            {t("符号为 IOF 检查点说明标准（2018/2024）图形符号；选中即同时写入图形与文字。")}
          </p>
        </PopoverContent>
      </Popover>
    </div>
  );
}
