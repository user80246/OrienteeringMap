import { useLang } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/**
 * 中 / EN header toggle (local v1.18). One click flips the whole UI;
 * the choice persists in localStorage (see lib/i18n.ts). Rendered as a
 * compact segmented pill so both languages stay visible — an English
 * tester landing on a Chinese UI can find it without reading Chinese.
 */
export function LangToggle() {
  const { lang, setLang } = useLang();
  return (
    <div
      className="flex items-center rounded-md ring-1 ring-slate-200"
      role="group"
      aria-label="Language / 语言"
      data-testid="lang-toggle"
    >
      <button
        type="button"
        onClick={() => setLang("zh")}
        data-testid="lang-zh"
        data-active={lang === "zh"}
        className={cn(
          "px-2 py-1 text-xs font-medium rounded-l-md transition-colors",
          lang === "zh" ? "bg-slate-800 text-white" : "text-slate-500 hover:bg-slate-100",
        )}
      >
        中文
      </button>
      <button
        type="button"
        onClick={() => setLang("en")}
        data-testid="lang-en"
        data-active={lang === "en"}
        className={cn(
          "px-2 py-1 text-xs font-medium rounded-r-md transition-colors",
          lang === "en" ? "bg-slate-800 text-white" : "text-slate-500 hover:bg-slate-100",
        )}
      >
        EN
      </button>
    </div>
  );
}
