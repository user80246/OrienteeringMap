import { Check } from "lucide-react";
import { useLang } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export type Station = 1 | 2 | 3 | 4;

export const STATIONS: { n: Station; name: string; hint: string }[] = [
  { n: 1, name: "制作地图", hint: "底图与地图设置" },
  { n: 2, name: "实勘修图", hint: "补画实勘地物" },
  { n: 3, name: "线路设计", hint: "布点与说明表" },
  { n: 4, name: "版面设计", hint: "成品图版面" },
];

/**
 * Pipeline stepper (Phase H). The four stations are a recommended order,
 * NOT a gated sequence — Lijian's rule: stations 2–4 may be skipped
 * freely and the sheet can be printed from any station (the header's
 * 打印出图 button is always present). So every station button is always
 * enabled; the track only shows where you are: done stations are filled
 * dark with a check, the current station is magenta (#D9148C, the course
 * colour), upcoming stations are hollow nodes, and the connectors carry
 * an animated dash flow toward the next station.
 */
export default function StationStepper({
  station,
  onStation,
}: {
  station: Station;
  onStation: (s: Station) => void;
}) {
  const { t } = useLang();
  return (
    <nav aria-label={t("制作流水线")} data-testid="station-stepper" className="flex items-center max-md:w-max">
      {STATIONS.map((s, i) => {
        const state = s.n < station ? "done" : s.n === station ? "current" : "todo";
        return (
          <div key={s.n} className="flex items-center">
            {i > 0 && (
              <svg width="26" height="10" viewBox="0 0 26 10" aria-hidden className="mx-0.5 shrink-0">
                <line
                  x1="1"
                  y1="5"
                  x2="21"
                  y2="5"
                  stroke={s.n <= station ? "#D9148C" : "#cbd5e1"}
                  strokeWidth="2"
                  strokeDasharray="4 3"
                  className="station-flow-line"
                />
                <path
                  d="M20 1.5 L25 5 L20 8.5 Z"
                  fill={s.n <= station ? "#D9148C" : "#cbd5e1"}
                />
              </svg>
            )}
            <button
              type="button"
              onClick={() => onStation(s.n)}
              data-testid={`station-${s.n}`}
              data-state={state}
              aria-current={state === "current" ? "step" : undefined}
              title={`${t(s.name)} · ${t(s.hint)}${t("（可自由跳转）")}`}
              className={cn(
                "group flex items-center gap-1.5 rounded-full py-1 pr-2.5 pl-1 transition-colors duration-150",
                state === "current" ? "bg-pink-50" : "hover:bg-slate-100",
              )}
            >
              <span
                className={cn(
                  "relative flex size-6 items-center justify-center rounded-full text-[11px] font-bold",
                  state === "done" && "bg-slate-900 text-white",
                  state === "current" && "bg-[#D9148C] text-white",
                  state === "todo" && "bg-white text-slate-500 ring-2 ring-slate-300 group-hover:ring-slate-400",
                )}
              >
                {state === "current" && (
                  <span className="station-node-pulse absolute inset-0 rounded-full bg-[#D9148C]" aria-hidden />
                )}
                <span className="relative">{state === "done" ? <Check className="size-3.5" /> : s.n}</span>
              </span>
              <span
                className={cn(
                  // v1.16: station names stay hidden in the mid range
                  // (768–1023 px, as before) but are shown again on
                  // phones, where the stepper gets its own full-width
                  // row — a bare numbered circle was not recognisable
                  // as a station switcher there.
                  "text-[13px] whitespace-nowrap md:hidden lg:inline",
                  state === "current" && "font-semibold text-[#BE185D]",
                  state === "done" && "font-medium text-slate-700",
                  state === "todo" && "text-slate-500",
                )}
              >
                {t(s.name)}
              </span>
            </button>
          </div>
        );
      })}
    </nav>
  );
}
