import { Link, Navigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FileDown, Flag, Layers, Loader2, PenTool } from "lucide-react";
import Logo from "@/components/Logo";
import { MapStatic } from "@/components/MapSheet";
import DescriptionSheet from "@/components/DescriptionSheet";
import { buttonVariants } from "@/components/ui/button";
import { SAMPLE_MAP } from "@/lib/sample";
import { apiGet } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { directTargetPath } from "@/lib/directTarget";
import { loadLastMapId } from "@/lib/lastMapStore";
import { useMe } from "@/lib/useMe";
import type { MapSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

const FEATURES = [
  { icon: PenTool, title: "ISOM 符号绘制", text: "等高线、植被、水系、道路……34 个 ISOM 地图符号加文字注记，点击逐点或自由手绘，平滑曲线自动生成。", color: "text-[#C85A17]" },
  { icon: Layers, title: "底图描绘", text: "上传扫描图、卫星影像或旧地图作底图：可拖动对齐、缩放配准、调透明度，在上面描出新图；OOM 精修过的图还能一键回程对齐导入。", color: "text-[#0088CE]" },
  { icon: Flag, title: "路线设计", text: "起点三角、检查点圆圈、终点双圆，自动编号、连线并计算路线长度。", color: "text-[#D9148C]" },
  { icon: FileDown, title: "说明表与导出", text: "检查点说明表按 IOF 图形符号自动生成，C–H 各列可点格选符号；一键导出 PNG / SVG / PDF 或直接打印。", color: "text-slate-900" },
];

export default function Landing({ preview = false }: { preview?: boolean }) {
  const { t } = useLang();
  const me = useMe();
  const authed = !!me.data && !me.isError;
  const local = !!me.data?.local_mode;
  const mapsQ = useQuery({
    queryKey: ["maps"],
    queryFn: () => apiGet<MapSummary[]>("/maps"),
    enabled: local && !preview,
    retry: false,
  });

  // Local edition only: /auth/me has already auto-signed-in the demo
  // account and reports local_mode, so skip the landing page entirely
  // and land in the editor — the last opened map if it still exists,
  // else the most recently updated one, else the map list. The
  // online deployment never sets local_mode, so this branch (and the
  // maps query above, disabled unless local) is inert there.
  //
  // The /welcome route passes preview: the page then renders in full
  // even in the local edition, so the shop window of the online
  // product can be inspected locally (entries 「网站首页」 in the
  // dashboard header and the editor top bar point there). Its calls
  // to action still flow into the app: the account is already
  // auto-signed-in, so the nav shows 「我的地图」, the main CTA goes
  // to the map list, and the demo CTA goes to "/" — the direct-entry
  // redirect above — instead of a login form.
  if (local && !preview) {
    if (mapsQ.isError) return <Navigate to="/maps" replace />;
    if (!mapsQ.data) {
      return (
        <div className="flex min-h-svh items-center justify-center bg-slate-50" data-testid="local-direct-loading">
          <Loader2 className="size-6 animate-spin text-slate-400" />
        </div>
      );
    }
    return <Navigate to={directTargetPath(mapsQ.data, loadLastMapId())} replace />;
  }

  return (
    <div className="min-h-svh bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-slate-50/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
          <Logo />
          <nav className="flex items-center gap-2">
            {authed ? (
              <Link to="/maps" className={buttonVariants()} data-testid="nav-my-maps">
                {t("我的地图")}
              </Link>
            ) : (
              <>
                <Link to="/login" className={buttonVariants({ variant: "ghost" })} data-testid="nav-login">
                  {t("登录")}
                </Link>
                <Link to="/register" className={buttonVariants()} data-testid="nav-register">
                  {t("免费注册")}
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      <section className="relative overflow-hidden">
        <svg className="pointer-events-none absolute inset-0 h-full w-full opacity-[0.35]" preserveAspectRatio="none" viewBox="0 0 1200 700" aria-hidden>
          {[0, 1, 2, 3, 4, 5, 6].map((i) => (
            <path
              key={i}
              className="animate-draw"
              style={{ animationDelay: `${i * 0.15}s` }}
              d={`M-20 ${520 - i * 46} C 220 ${430 - i * 52}, 380 ${600 - i * 40}, 620 ${480 - i * 50} S 980 ${330 - i * 30}, 1240 ${420 - i * 48}`}
              fill="none"
              stroke="#C85A17"
              strokeWidth={i % 5 === 0 ? 2 : 1}
            />
          ))}
        </svg>
        <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-6 pb-20 pt-14 lg:grid-cols-[1.05fr_1fr] lg:pt-20">
          <div className="animate-rise">
            <p className="font-mono text-xs font-semibold tracking-[0.2em] text-pink-700 uppercase">{t("ISOM 2017-2 · IOF 检查点说明")}</p>
            <h1 className="mt-5 font-heading text-4xl leading-[1.08] font-bold tracking-tight sm:text-5xl lg:text-6xl" data-testid="hero-title">
              {t("在浏览器里，")}
              <br />
              {t("绘制你的")}<span className="relative whitespace-nowrap text-[#D9148C]">{t("定向地图")}<svg className="absolute -bottom-2 left-0 w-full" viewBox="0 0 200 10" preserveAspectRatio="none"><path d="M2 7 Q 100 0 198 6" stroke="#D9148C" strokeWidth="3" fill="none" /></svg></span>
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-slate-600">
              {t("跟着「制作地图 → 实勘修图 → 线路设计 → 版面设计」四步流程走完一张图：从空白画布或底图描绘开始，用标准定向符号制图，设计比赛路线、生成检查点说明表，最后拼出能打印上赛场的成品图。")}
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link to={authed ? "/maps" : "/register"} className={cn(buttonVariants({ size: "lg" }), "h-12 px-6 text-base")} data-testid="hero-cta-start">
                {t("开始制图")} <ArrowRight className="size-4" />
              </Link>
              {/* Online: the demo account signs in on the login page.
                  Local preview: the demo account is already auto
                  signed in, so the button goes to "/" and the
                  direct-entry redirect lands in the editor. */}
              <Link to={local ? "/" : "/login"} className={cn(buttonVariants({ variant: "outline", size: "lg" }), "h-12 bg-white px-6 text-base")} data-testid="hero-cta-demo">
                {t("用演示账号体验")}
              </Link>
            </div>
            <dl className="mt-12 grid max-w-md grid-cols-3 gap-6 border-t border-slate-200 pt-6">
              {[
                ["34", "ISOM 地图符号"],
                ["5", "档比例尺 · 1:4000 起"],
                ["A4/A3", "横竖打印版面"],
              ].map(([v, l]) => (
                <div key={l}>
                  <dt className="font-heading text-2xl font-bold">{v}</dt>
                  <dd className="mt-1 text-xs text-slate-500">{t(l)}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="relative mx-auto w-full max-w-[520px] lg:ml-auto">
            <div className="relative rotate-[2.5deg] rounded-sm bg-white p-2 shadow-[0_30px_60px_-20px_rgba(15,23,42,0.45)] ring-1 ring-slate-200 transition-transform duration-500 hover:rotate-0">
              <MapStatic map={SAMPLE_MAP} className="w-full" testId="hero-map-preview" />
            </div>
            <div className="absolute -left-6 top-24 hidden rounded-lg border border-white/60 bg-white/80 px-4 py-3 shadow-lg backdrop-blur-md sm:block">
              <p className="font-mono text-[10px] tracking-widest text-slate-500 uppercase">Control 1 · 31</p>
              <p className="mt-0.5 text-sm font-semibold">{t("土丘 · 北侧")}</p>
            </div>
            <div className="absolute -right-4 bottom-16 hidden w-64 rotate-[-2deg] shadow-xl sm:block">
              <DescriptionSheet name={SAMPLE_MAP.name} scale={SAMPLE_MAP.scale} controls={SAMPLE_MAP.controls} compact />
            </div>
          </div>
        </div>
      </section>

      <section className="border-t border-slate-200 bg-white">
        <div className="mx-auto grid max-w-7xl gap-px bg-slate-200 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map((f) => (
            <div key={f.title} className="group bg-white p-8 transition-colors duration-300 hover:bg-slate-50">
              <f.icon className={cn("size-6 transition-transform duration-300 group-hover:-translate-y-0.5", f.color)} />
              <h3 className="mt-5 font-heading text-lg font-semibold">{t(f.title)}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{t(f.text)}</p>
            </div>
          ))}
        </div>
      </section>
      <footer className="border-t border-slate-200 py-8 text-center text-xs text-slate-500">{t("定向制图室 · 为定向运动爱好者与赛事组织者打造")}</footer>
    </div>
  );
}
