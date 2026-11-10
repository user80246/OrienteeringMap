import { Link } from "react-router-dom";
import { ArrowRight, FileDown, Flag, Layers, PenTool } from "lucide-react";
import Logo from "@/components/Logo";
import { MapStatic } from "@/components/MapSheet";
import DescriptionSheet from "@/components/DescriptionSheet";
import { buttonVariants } from "@/components/ui/button";
import { SAMPLE_MAP } from "@/lib/sample";
import { useMe } from "@/lib/useMe";
import { cn } from "@/lib/utils";

const FEATURES = [
  { icon: PenTool, title: "ISOM 符号绘制", text: "等高线、植被、水系、道路……31 个 ISOM 常用符号，点击逐点或自由手绘，平滑曲线自动生成。", color: "text-[#C85A17]" },
  { icon: Layers, title: "底图描绘", text: "上传扫描图、卫星影像或旧地图，调整透明度，在上面一层一层描出新地图。", color: "text-[#0088CE]" },
  { icon: Flag, title: "路线设计", text: "起点三角、检查点圆圈、终点双圆，自动编号、连线并计算路线长度。", color: "text-[#D9148C]" },
  { icon: FileDown, title: "说明表与导出", text: "按 IOF 规范自动生成检查点说明表，一键导出 PNG / SVG 或直接打印。", color: "text-slate-900" },
];

export default function Landing() {
  const me = useMe();
  const authed = !!me.data && !me.isError;

  return (
    <div className="min-h-svh bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-slate-50/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
          <Logo />
          <nav className="flex items-center gap-2">
            {authed ? (
              <Link to="/maps" className={buttonVariants()} data-testid="nav-my-maps">
                我的地图
              </Link>
            ) : (
              <>
                <Link to="/login" className={buttonVariants({ variant: "ghost" })} data-testid="nav-login">
                  登录
                </Link>
                <Link to="/register" className={buttonVariants()} data-testid="nav-register">
                  免费注册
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
            <p className="font-mono text-xs font-semibold tracking-[0.2em] text-pink-700 uppercase">ISOM 2017-2 · IOF 检查点说明</p>
            <h1 className="mt-5 font-heading text-4xl leading-[1.08] font-bold tracking-tight sm:text-5xl lg:text-6xl" data-testid="hero-title">
              在浏览器里，
              <br />
              绘制你的<span className="relative whitespace-nowrap text-[#D9148C]">定向地图<svg className="absolute -bottom-2 left-0 w-full" viewBox="0 0 200 10" preserveAspectRatio="none"><path d="M2 7 Q 100 0 198 6" stroke="#D9148C" strokeWidth="3" fill="none" /></svg></span>
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-slate-600">
              从空白画布或底图描绘开始，用标准定向符号完成制图，再设计比赛路线、生成检查点说明表，导出即可打印上赛场。
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link to={authed ? "/maps" : "/register"} className={cn(buttonVariants({ size: "lg" }), "h-12 px-6 text-base")} data-testid="hero-cta-start">
                开始制图 <ArrowRight className="size-4" />
              </Link>
              <Link to="/login" className={cn(buttonVariants({ variant: "outline", size: "lg" }), "h-12 bg-white px-6 text-base")} data-testid="hero-cta-demo">
                用演示账号体验
              </Link>
            </div>
            <dl className="mt-12 grid max-w-md grid-cols-3 gap-6 border-t border-slate-200 pt-6">
              {[
                ["31", "ISOM 符号"],
                ["1:4000+", "多种比例尺"],
                ["A4/A3", "打印版面"],
              ].map(([v, l]) => (
                <div key={l}>
                  <dt className="font-heading text-2xl font-bold">{v}</dt>
                  <dd className="mt-1 text-xs text-slate-500">{l}</dd>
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
              <p className="mt-0.5 text-sm font-semibold">土丘 · 北侧</p>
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
              <h3 className="mt-5 font-heading text-lg font-semibold">{f.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{f.text}</p>
            </div>
          ))}
        </div>
      </section>
      <footer className="border-t border-slate-200 py-8 text-center text-xs text-slate-500">定向制图室 · 为定向运动爱好者与赛事组织者打造</footer>
    </div>
  );
}
