import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import AuthShell from "@/components/AuthShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiPost } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { beginSession } from "@/lib/session";
import { queryClient } from "@/lib/queryClient";
import type { User } from "@/lib/types";
import { errorMessage } from "@/pages/Login";

export default function Register() {
  const { t } = useLang();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const register = useMutation({
    mutationFn: () => apiPost<User>("/auth/register", { name, email, password }),
    onSuccess: (user) => {
      beginSession();
      queryClient.setQueryData(["me"], user);
      navigate("/maps", { replace: true });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    register.mutate();
  };

  return (
    <AuthShell title={t("创建制图账号")} subtitle={t("注册后会自动为你准备一张示例地图")}>
      <form onSubmit={submit} className="space-y-5" data-testid="register-form">
        <div className="space-y-2">
          <Label htmlFor="name">{t("昵称")}</Label>
          <Input id="name" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("例如：林间制图师")} data-testid="register-name-input" className="h-11 bg-white" />
        </div>
        <div className="space-y-2">
          <Label htmlFor="email">{t("邮箱")}</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" data-testid="register-email-input" className="h-11 bg-white" />
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">{t("密码（至少 6 位）")}</Label>
          <Input id="password" type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} data-testid="register-password-input" className="h-11 bg-white" />
        </div>
        {register.isError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="register-error">
            {errorMessage(register.error, t("注册失败，请稍后再试"))}
          </p>
        )}
        <Button type="submit" className="h-11 w-full text-base" disabled={register.isPending} data-testid="register-submit-button">
          {register.isPending && <Loader2 className="size-4 animate-spin" />}{t("注册并开始制图")}
        </Button>
        <p className="text-center text-sm text-slate-600">
          {t("已有账号？")}
          <Link to="/login" className="font-semibold text-sky-700 hover:underline" data-testid="goto-login-link">
            {t("去登录")}
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
