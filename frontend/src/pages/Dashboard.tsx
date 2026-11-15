import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";
import { enUS, zhCN } from "date-fns/locale";
import { Copy, Home, ImageIcon, Loader2, LogOut, MoreHorizontal, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { LangToggle } from "@/components/LangToggle";
import Logo from "@/components/Logo";
import { MapStatic } from "@/components/MapSheet";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { apiDelete, apiGet, apiPost } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { endSession } from "@/lib/session";
import { useMe } from "@/lib/useMe";
import { PAPERS, SCALES } from "@/lib/symbols";
import { courseLengthMeters, formatDistance } from "@/lib/course";
import type { MapCreate, MapDoc, MapSummary } from "@/lib/types";

export default function Dashboard() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const maps = useQuery({ queryKey: ["maps"], queryFn: () => apiGet<MapSummary[]>("/maps") });
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [scale, setScale] = useState("10000");
  const [paper, setPaper] = useState("a4p");
  const [contourInterval, setContourInterval] = useState("5");
  const [toDelete, setToDelete] = useState<MapSummary | null>(null);

  const create = useMutation({
    mutationFn: (body: MapCreate) => apiPost<MapDoc>("/maps", body),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["maps"] });
      navigate(`/maps/${m.id}`);
    },
    onError: () => toast.error(t("创建失败")),
  });
  const duplicate = useMutation({
    mutationFn: (id: string) => apiPost<MapSummary>(`/maps/${id}/duplicate`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["maps"] });
      toast.success(t("已复制地图"));
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiDelete<{ ok: boolean }>(`/maps/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["maps"] });
      setToDelete(null);
      toast.success(t("地图已删除"));
    },
  });

  const submitCreate = (e: FormEvent) => {
    e.preventDefault();
    const p = PAPERS.find((x) => x.key === paper) ?? PAPERS[0];
    const ci = Number(contourInterval);
    create.mutate({
      name: name.trim() || t("未命名地图"),
      scale: Number(scale),
      width: p.width,
      height: p.height,
      contour_interval: ci > 0 && ci <= 50 ? ci : 5,
    });
  };

  const list = maps.isError ? [] : (maps.data ?? []);
  const totalControls = list.reduce((s, m) => s + m.controls.filter((c) => c.kind === "control").length, 0);
  const totalFeatures = list.reduce((s, m) => s + m.features.length, 0);

  return (
    <div className="min-h-svh bg-slate-50">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
          <Logo />
          <div className="flex items-center gap-3">
            {/* Local edition: a way back to the product's shop window
                (/welcome renders the landing page in preview form);
                online visitors reach it at "/" anyway. */}
            {me.data?.local_mode && (
              <Link to="/welcome" className={buttonVariants({ variant: "ghost", size: "sm" })} data-testid="dashboard-welcome-link">
                <Home className="size-4" /> {t("网站首页")}
              </Link>
            )}
            <LangToggle />
            <span className="hidden text-sm text-slate-600 sm:inline" data-testid="user-name">
              {me.data?.name}
            </span>
            {/* Local edition: /auth/me auto-signs-in on the next visit,
                so 退出 would bounce straight back in — hide it there. */}
            {!me.data?.local_mode && (
              <Button variant="ghost" size="sm" onClick={() => endSession("/")} data-testid="logout-button">
                <LogOut className="size-4" /> {t("退出")}
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-10">
        <div className="flex flex-wrap items-end justify-between gap-6">
          <div>
            <p className="font-mono text-xs tracking-[0.2em] text-slate-500 uppercase">Workspace</p>
            <h1 className="mt-2 font-heading text-4xl font-bold tracking-tight text-slate-900">{t("我的地图")}</h1>
          </div>
          <Button size="lg" className="h-11 px-5" onClick={() => setCreateOpen(true)} data-testid="new-map-button">
            <Plus className="size-4" /> {t("新建地图")}
          </Button>
        </div>

        <div className="mt-8 grid grid-cols-3 divide-x divide-slate-200 rounded-xl border border-slate-200 bg-white">
          {[
            ["地图", list.length, "stat-maps"],
            ["检查点", totalControls, "stat-controls"],
            ["地物符号", totalFeatures, "stat-features"],
          ].map(([l, v, id]) => (
            <div key={id} className="px-6 py-5">
              <p className="text-xs text-slate-500">{t(l as string)}</p>
              <p className="mt-1 font-heading text-3xl font-bold text-slate-900" data-testid={id}>
                {v}
              </p>
            </div>
          ))}
        </div>

        {maps.isPending && (
          <div className="mt-16 flex justify-center text-slate-400" data-testid="maps-loading">
            <Loader2 className="size-6 animate-spin" />
          </div>
        )}

        {!maps.isPending && list.length === 0 && (
          <div className="mt-10 rounded-xl border-2 border-dashed border-slate-300 p-16 text-center" data-testid="maps-empty">
            <p className="font-heading text-xl font-semibold">{t("还没有地图")}</p>
            <p className="mt-2 text-sm text-slate-600">{t("新建一张空白地图，或上传底图开始描绘。")}</p>
            <Button className="mt-6" onClick={() => setCreateOpen(true)} data-testid="empty-new-map-button">
              <Plus className="size-4" /> {t("新建地图")}
            </Button>
          </div>
        )}

        <div className="mt-10 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {list.map((m, i) => (
            <article
              key={m.id}
              data-testid={`map-card-${m.id}`}
              className="group animate-rise overflow-hidden rounded-xl border border-slate-200 bg-white transition-[box-shadow,transform] duration-300 hover:-translate-y-1 hover:shadow-xl hover:shadow-slate-900/10"
              style={{ animationDelay: `${i * 50}ms` }}
            >
              <Link to={`/maps/${m.id}`} className="block bg-slate-100 p-4" data-testid={`map-card-open-${m.id}`}>
                <div className="mx-auto aspect-[3/4] max-h-64 overflow-hidden bg-white shadow-sm ring-1 ring-slate-200">
                  <MapStatic map={m} className="h-full w-full" showMarginalia={false} />
                </div>
              </Link>
              <div className="flex items-start justify-between gap-2 p-4">
                <div className="min-w-0">
                  <h3 className="truncate font-heading font-semibold text-slate-900" data-testid={`map-card-name-${m.id}`}>
                    {m.name}
                  </h3>
                  <p className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
                    <span className="font-mono">1:{m.scale.toLocaleString()}</span>
                    <span>·</span>
                    <span>{t("{n} 个检查点", { n: m.controls.filter((c) => c.kind === "control").length })}</span>
                    <span>·</span>
                    <span>{formatDistance(courseLengthMeters(m.controls, m.scale))}</span>
                    {m.has_base_image && <ImageIcon className="size-3 text-sky-600" aria-label={t("含底图")} />}
                  </p>
                  <p className="mt-1 text-xs text-slate-400">
                    {formatDistanceToNow(new Date(m.updated_at), { addSuffix: true, locale: lang === "en" ? enUS : zhCN })}{t("更新")}
                  </p>
                </div>
                <DropdownMenu>
                  <DropdownMenuTrigger
                    render={<Button variant="ghost" size="icon-sm" data-testid={`map-card-menu-${m.id}`} aria-label={t("更多操作")} />}
                  >
                    <MoreHorizontal className="size-4" />
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onClick={() => duplicate.mutate(m.id)} data-testid={`map-card-duplicate-${m.id}`}>
                      <Copy className="size-4" /> {t("复制")}
                    </DropdownMenuItem>
                    <DropdownMenuItem variant="destructive" onClick={() => setToDelete(m)} data-testid={`map-card-delete-${m.id}`}>
                      <Trash2 className="size-4" /> {t("删除")}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </article>
          ))}
        </div>
      </main>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent data-testid="create-map-dialog">
          <form onSubmit={submitCreate} className="space-y-5">
            <DialogHeader>
              <DialogTitle className="font-heading">{t("新建地图")}</DialogTitle>
              <DialogDescription>{t("选择比例尺和纸张，创建后可在编辑器中上传底图。")}</DialogDescription>
            </DialogHeader>
            <div className="grid grid-cols-[1fr_7rem] gap-4">
              <div className="space-y-2">
                <Label htmlFor="map-name">{t("地图名称")}</Label>
                <Input id="map-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder={t("例如：森林公园中距离")} data-testid="create-map-name-input" />
              </div>
              <div className="space-y-2">
                <Label htmlFor="map-contour">{t("等高距（米）")}</Label>
                <Input
                  id="map-contour"
                  type="number"
                  min={0.5}
                  max={50}
                  step={0.5}
                  value={contourInterval}
                  onChange={(e) => setContourInterval(e.target.value)}
                  data-testid="create-map-contour-input"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>{t("比例尺")}</Label>
                <Select value={scale} onValueChange={setScale}>
                  <SelectTrigger className="w-full" data-testid="create-map-scale-select">
                    <SelectValue>{(v) => `1:${Number(v).toLocaleString()}`}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {SCALES.map((s) => (
                      <SelectItem key={s} value={String(s)} data-testid={`scale-option-${s}`}>
                        1:{s.toLocaleString()}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label>{t("纸张")}</Label>
                <Select value={paper} onValueChange={setPaper}>
                  <SelectTrigger className="w-full" data-testid="create-map-paper-select">
                    <SelectValue>{(v) => PAPERS.find((p) => p.key === v)?.name}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {PAPERS.map((p) => (
                      <SelectItem key={p.key} value={p.key} data-testid={`paper-option-${p.key}`}>
                        {p.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)} data-testid="create-map-cancel">
                {t("取消")}
              </Button>
              <Button type="submit" disabled={create.isPending} data-testid="create-map-submit">
                {create.isPending && <Loader2 className="size-4 animate-spin" />}{t("创建并打开")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)}>
        <DialogContent data-testid="delete-map-dialog">
          <DialogHeader>
            <DialogTitle className="font-heading">{t("删除地图？")}</DialogTitle>
            <DialogDescription>{t("「{name}」将被永久删除，无法恢复。", { name: toDelete?.name ?? "" })}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setToDelete(null)} data-testid="delete-map-cancel">
              {t("取消")}
            </Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => toDelete && remove.mutate(toDelete.id)} data-testid="delete-map-confirm">
              {t("删除")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
