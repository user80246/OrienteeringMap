import { Link } from "react-router-dom";
import { useLang } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export default function Logo({ className, dark }: { className?: string; dark?: boolean }) {
  const { t } = useLang();
  return (
    <Link to="/" data-testid="brand-logo" className={cn("group inline-flex items-center gap-2.5", className)}>
      <svg viewBox="0 0 32 32" className="size-8 transition-transform duration-300 group-hover:rotate-12">
        <rect x="1" y="1" width="30" height="30" rx="7" fill={dark ? "#F8FAFC" : "#0F172A"} />
        <path d="M1 1 L31 31 L31 8 Q31 1 24 1 Z" fill="#FF8A00" />
        <circle cx="16" cy="16" r="7.5" fill="none" stroke="#D9148C" strokeWidth="2.4" />
      </svg>
      <span className="leading-none">
        <span className={cn("block font-heading text-[17px] font-bold tracking-tight", dark ? "text-white" : "text-slate-900")}>
          {t("定向制图室")}
        </span>
        <span className={cn("block font-mono text-[10px] tracking-[0.18em] uppercase", dark ? "text-slate-400" : "text-slate-500")}>
          O-Map Studio
        </span>
      </span>
    </Link>
  );
}
