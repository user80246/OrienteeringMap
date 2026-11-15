import type { ReactNode } from "react";
import Logo from "@/components/Logo";
import { useLang } from "@/lib/i18n";
import { MapStatic } from "@/components/MapSheet";
import { SAMPLE_MAP } from "@/lib/sample";

const POINTS = ["ISOM 简化符号库，点 / 线 / 面一键绘制", "上传扫描图或卫星图，半透明描绘", "IOF 检查点说明表自动生成", "PNG / SVG 导出与打印"];

export default function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  const { t } = useLang();
  return (
    <div className="grid min-h-svh lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-slate-950 p-12 text-white lg:flex lg:flex-col">
        <Logo dark />
        <div className="pointer-events-none absolute -right-24 top-24 w-[560px] rotate-[8deg] opacity-90 shadow-2xl shadow-black/60">
          <MapStatic map={SAMPLE_MAP} className="w-full rounded-sm" />
        </div>
        <div className="absolute inset-0 bg-gradient-to-r from-slate-950 via-slate-950/85 to-transparent" />
        <div className="relative mt-auto max-w-sm">
          <p className="font-mono text-xs tracking-[0.2em] text-pink-400 uppercase">Orienteering cartography</p>
          <h2 className="mt-3 font-heading text-3xl font-bold tracking-tight">{t("从一张白纸，到一条好路线。")}</h2>
          <ul className="mt-8 space-y-3 text-sm text-slate-300">
            {POINTS.map((p) => (
              <li key={p} className="flex items-start gap-3">
                <span className="mt-1.5 size-2 shrink-0 rounded-full border-2 border-pink-500" />
                {t(p)}
              </li>
            ))}
          </ul>
        </div>
      </aside>
      <main className="flex flex-col bg-slate-50 px-6 py-10 sm:px-12">
        <div className="lg:hidden">
          <Logo />
        </div>
        <div className="my-auto w-full max-w-md animate-rise self-center py-10">
          <h1 className="font-heading text-3xl font-bold tracking-tight text-slate-900">{title}</h1>
          <p className="mt-2 text-sm text-slate-600">{subtitle}</p>
          <div className="mt-8">{children}</div>
        </div>
      </main>
    </div>
  );
}
