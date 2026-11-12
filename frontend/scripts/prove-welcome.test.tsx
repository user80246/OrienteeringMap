// Local edition v1.5 proof — the landing page is back in the local
// package (view-only shop window at /welcome), without touching the
// v1.3 direct entry at "/".
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-welcome.test.tsx
//
// Covers:
//   1. pages/Landing.tsx with preview=true — renders in full in the
//      local edition (no redirect, no loading gate), and its calls
//      to action flow into the app via the auto-signed-in account:
//      nav 「我的地图」 -> /maps, main CTA -> /maps, demo CTA -> "/"
//      (the direct-entry redirect) instead of the login form.
//   2. The same preview online / for a visitor keeps the original
//      destinations (/login, /register) — online behaviour unchanged.
//   3. App routing: /welcome mounts the preview (hero present) even
//      with a local session; "/" is covered by prove-local-direct.
//   4. Entry points: Dashboard header and Editor top bar show the
//      「网站首页」 link only in local mode.
//   5. Writes proof-landing.html (visitor view, real component +
//      built app CSS) for the WeasyPrint screenshot pipeline
//      (scripts/prove-landing-shots.sh -> proof-landing.png).

import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import App from "@/App";
import Dashboard from "@/pages/Dashboard";
import Editor from "@/pages/Editor";
import Landing from "@/pages/Landing";
import type { MapSummary, User } from "@/lib/types";

const HERE = path.dirname(fileURLToPath(import.meta.url));

const meUser = (local_mode: boolean): User => ({
  id: "u1",
  email: "demo@omap.cn",
  name: "演示用户",
  created_at: "2026-01-01T00:00:00Z",
  local_mode,
});

function renderWithMe(node: ReactNode, me: User | null, maps?: MapSummary[]) {
  const qc = new QueryClient();
  qc.setQueryData(["me"], me as User);
  if (maps) qc.setQueryData(["maps"], maps);
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client: qc }, createElement(MemoryRouter, null, node)),
  );
}

/** href of the anchor carrying the given testid (react-router
 *  renders it right after the testid attribute). */
function anchorHref(html: string, testid: string): string {
  const i = html.indexOf(`data-testid="${testid}"`);
  expect(i, `anchor ${testid} must render`).toBeGreaterThan(0);
  const m = html.slice(i, i + 80).match(/href="([^"]*)"/);
  expect(m, `anchor ${testid} must carry an href`).not.toBeNull();
  return (m as RegExpMatchArray)[1];
}

const sampleList = [{ id: "sample-id" } as MapSummary];

describe("Landing preview: local edition renders the shop window, CTAs flow into the app", () => {
  it("local + preview -> full landing page (no redirect, no loading gate)", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), meUser(true), sampleList);
    expect(html).toContain("hero-title");
    expect(html).not.toContain("local-direct-loading");
    // Already auto-signed-in: the nav offers the map list, not login.
    expect(html).toContain("nav-my-maps");
    expect(html).not.toContain("nav-login");
  });
  it("local + preview -> main CTA goes to the map list", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), meUser(true), sampleList);
    expect(anchorHref(html, "hero-cta-start")).toBe("/maps");
  });
  it("local + preview -> demo CTA goes to '/' (direct entry), not the login form", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), meUser(true), sampleList);
    expect(anchorHref(html, "hero-cta-demo")).toBe("/");
  });
  it("current-feature copy is on the page (four stations, PDF export, symbol picker, OOM return)", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), meUser(true), sampleList);
    expect(html).toContain("制作地图 → 实勘修图 → 线路设计 → 版面设计");
    expect(html).toContain("PDF");
    expect(html).toContain("点格选符号");
    expect(html).toContain("回程对齐");
    expect(html).toContain("34 个 ISOM 地图符号加文字注记");
    expect(html).not.toContain("1:4000+");
    expect(html).not.toContain("一层一层");
  });
});

describe("Landing preview: online + visitor behaviour unchanged", () => {
  it("online signed-in + preview -> same destinations as '/' has always had", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), meUser(false));
    expect(html).toContain("hero-title");
    expect(html).toContain("nav-my-maps");
    expect(anchorHref(html, "hero-cta-start")).toBe("/maps");
    expect(anchorHref(html, "hero-cta-demo")).toBe("/login");
  });
  it("visitor + preview -> login/register nav and register CTA, as online", () => {
    const html = renderWithMe(createElement(Landing, { preview: true }), null);
    expect(html).toContain("hero-title");
    expect(html).toContain("nav-login");
    expect(html).toContain("nav-register");
    expect(anchorHref(html, "hero-cta-start")).toBe("/register");
    expect(anchorHref(html, "hero-cta-demo")).toBe("/login");
  });
});

describe("App routing: /welcome mounts the preview", () => {
  it("local session at /welcome -> hero renders (no direct-entry redirect)", () => {
    const qc = new QueryClient();
    qc.setQueryData(["me"], meUser(true));
    qc.setQueryData(["maps"], sampleList);
    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: qc },
        createElement(MemoryRouter, { initialEntries: ["/welcome"] }, createElement(App)),
      ),
    );
    expect(html).toContain("hero-title");
    expect(html).not.toContain("local-direct-loading");
  });
});

describe("Entry points: 「网站首页」 shows in local mode only", () => {
  it("Dashboard header: local -> link to /welcome; online -> absent", () => {
    const local = renderWithMe(createElement(Dashboard), meUser(true), []);
    expect(anchorHref(local, "dashboard-welcome-link")).toBe("/welcome");
    expect(local).toContain("网站首页");
    const online = renderWithMe(createElement(Dashboard), meUser(false), []);
    expect(online).not.toContain("dashboard-welcome-link");
    expect(online).toContain("logout-button");
  });
  it("Editor top bar: local -> link to /welcome; online -> absent", () => {
    // Editor reads useParams: render through a matched route.
    const qcLocal = new QueryClient();
    qcLocal.setQueryData(["me"], meUser(true));
    const local = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: qcLocal },
        createElement(
          MemoryRouter,
          { initialEntries: ["/maps/m1"] },
          createElement(Routes, null, createElement(Route, { path: "/maps/:id", element: createElement(Editor) })),
        ),
      ),
    );
    expect(anchorHref(local, "editor-welcome-link")).toBe("/welcome");
    const qcOnline = new QueryClient();
    qcOnline.setQueryData(["me"], meUser(false));
    const online = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: qcOnline },
        createElement(
          MemoryRouter,
          { initialEntries: ["/maps/m1"] },
          createElement(Routes, null, createElement(Route, { path: "/maps/:id", element: createElement(Editor) })),
        ),
      ),
    );
    expect(online).not.toContain("editor-welcome-link");
  });
});

describe("proof-landing.html for the screenshot pipeline", () => {
  it("writes the visitor-view landing page with the built app CSS", () => {
    const cssPath = path.join(HERE, "..", "dist", "assets");
    const cssFile = existsSync(cssPath) ? readdirSync(cssPath).find((f: string) => f.endsWith(".css")) : null;
    const css = cssFile ? readFileSync(path.join(cssPath, cssFile), "utf8") : "";
    expect(css.length, "built app CSS must exist (run npm run build first)").toBeGreaterThan(10000);
    const body = renderWithMe(createElement(Landing, { preview: true }), null);
    expect(body).toContain("hero-title");
    const html = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>${css}
html,body{margin:0;padding:0;background:#f8fafc}
</style></head><body>${body}</body></html>`;
    writeFileSync(path.join(HERE, "proof-landing.html"), html);
    expect(existsSync(path.join(HERE, "proof-landing.html"))).toBe(true);
  });
});
