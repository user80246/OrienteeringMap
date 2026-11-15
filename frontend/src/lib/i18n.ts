// Bilingual UI (local v1.18): 中文 / English toggle.
//
// Design: the Chinese source string IS the dictionary key. In zh mode
// t() returns the key itself; in en mode it returns the English entry
// from the merged fragment dictionaries (falling back to the key, so a
// missing translation degrades to Chinese, never to a blank). The
// language lives in a tiny external store: React components subscribe
// via useLang() (useSyncExternalStore) so flipping the toggle
// re-renders the whole tree; plain lib code reads the current value
// through tNow()/getLang() at call time.
//
// Persistence: localStorage "omap-lang". First run default: browser
// language — zh* → Chinese, anything else → English (so an English
// tester's first open is already English, Lijian's stays Chinese).
import { useSyncExternalStore } from "react";
import { fragEditor } from "./i18n/frag-editor";
import { fragLayout } from "./i18n/frag-layout";
import { fragPanels } from "./i18n/frag-panels";
import { fragPhoto } from "./i18n/frag-photo";
import { fragPages } from "./i18n/frag-pages";
import { fragSheet } from "./i18n/frag-sheet";
import { fragLib } from "./i18n/frag-lib";

export type Lang = "zh" | "en";
export type Vars = Record<string, string | number>;
type Frag = { zh?: Record<string, string>; en?: Record<string, string> };

const ZH: Record<string, string> = {};
const EN: Record<string, string> = {};
for (const f of [fragEditor, fragLayout, fragPanels, fragPhoto, fragPages, fragSheet, fragLib] as Frag[]) {
  if (f.zh) Object.assign(ZH, f.zh);
  if (f.en) Object.assign(EN, f.en);
}

const STORAGE_KEY = "omap-lang";

function initialLang(): Lang {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "zh" || saved === "en") return saved;
  } catch {
    /* storage unavailable — fall through to the browser language */
  }
  const nav = (typeof navigator !== "undefined" ? navigator.language : "en") || "en";
  return nav.toLowerCase().startsWith("zh") ? "zh" : "en";
}

let current: Lang = initialLang();
const listeners = new Set<() => void>();

export function getLang(): Lang {
  return current;
}

export function setLang(l: Lang): void {
  if (l === current) return;
  current = l;
  try {
    window.localStorage.setItem(STORAGE_KEY, l);
  } catch {
    /* persistence is best-effort */
  }
  listeners.forEach((fn) => fn());
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export function translate(lang: Lang, key: string, vars?: Vars): string {
  let s = lang === "en" ? (EN[key] ?? key) : (ZH[key] ?? key);
  if (vars) {
    for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v));
  }
  return s;
}

/** Translate for non-React code (lib modules): reads the live language. */
export function tNow(key: string, vars?: Vars): string {
  return translate(current, key, vars);
}

/** React hook: subscribes the component so a toggle re-renders it. */
export function useLang(): {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (key: string, vars?: Vars) => string;
} {
  const lang = useSyncExternalStore(subscribe, getLang, getLang);
  return {
    lang,
    setLang,
    t: (key: string, vars?: Vars) => translate(lang, key, vars),
  };
}
