import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import AuthShell from "@/components/AuthShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiPost, ApiError } from "@/lib/api";
import { tNow, useLang } from "@/lib/i18n";
import { beginSession } from "@/lib/session";
import { queryClient } from "@/lib/queryClient";
import type { User } from "@/lib/types";

export function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const body = err.body as { detail?: unknown } | null;
    if (typeof body?.detail === "string") return body.detail;
    if (err.status === 422) return tNow("请检查输入内容（邮箱格式、密码至少 6 位）");
  }
  return fallback;
}

export default function Login() {
  const { t } = useLang();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/maps";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const login = useMutation({
    mutationFn: () => apiPost<User>("/auth/login", { email, password }),
    onSuccess: (user) => {
      beginSession();
      queryClient.setQueryData(["me"], user);
      navigate(from, { replace: true });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate();
  };

  return (
    <AuthShell title={t("欢迎回来")} subtitle={t("登录后继续编辑你的定向地图")}>
      <form onSubmit={submit} className="space-y-5" data-testid="login-form">
        <div className="space-y-2">
          <Label htmlFor="email">{t("邮箱")}</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" data-testid="login-email-input" className="h-11 bg-white" />
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">{t("密码")}</Label>
          <Input id="password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} data-testid="login-password-input" className="h-11 bg-white" />
        </div>
        {login.isError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="login-error">
            {errorMessage(login.error, t("登录失败，请稍后再试"))}
          </p>
        )}
        <Button type="submit" className="h-11 w-full text-base" disabled={login.isPending} data-testid="login-submit-button">
          {login.isPending && <Loader2 className="size-4 animate-spin" />}{t("登录")}
        </Button>
        <button
          type="button"
          data-testid="login-demo-fill"
          onClick={() => {
            setEmail("demo@omap.cn");
            setPassword("demo1234");
          }}
          className="w-full rounded-md border border-dashed border-slate-300 px-3 py-2.5 text-left text-xs text-slate-600 transition-colors duration-200 hover:border-pink-400 hover:text-slate-900"
        >
          <span className="font-semibold text-pink-700">{t("体验演示账号")}</span> · demo@omap.cn / demo1234
        </button>
        <p className="text-center text-sm text-slate-600">
          {t("还没有账号？")}
          <Link to="/register" className="font-semibold text-sky-700 hover:underline" data-testid="goto-register-link">
            {t("立即注册")}
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
