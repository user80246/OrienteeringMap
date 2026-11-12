// Local edition v1.3 proof — "open the app, land in the editor".
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-local-direct.test.tsx
//
// Covers the three testable pieces of the direct-entry chain:
//   1. lib/directTarget.ts — pure route decision (last map wins,
//      stale record falls through, empty library -> map list).
//   2. lib/lastMapStore.ts — localStorage roundtrip + failure safety.
//   3. pages/Landing.tsx — the local branch actually redirects (no
//      landing hero is rendered) while the online branch still shows
//      the landing page unchanged. SSR assertions only: <Navigate>
//      renders nothing in static markup, so "redirect branch taken"
//      is proven by the ABSENCE of the hero + presence of the
//      loading gate when the map list has not arrived yet.
// The backend half (auto-login cookie issuance) is proven over HTTP
// by scripts/prove-local-direct.py.

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { directTargetPath, pickDirectTargetId } from "@/lib/directTarget";
import { LAST_MAP_STORAGE_KEY, loadLastMapId, saveLastMapId } from "@/lib/lastMapStore";
import Landing from "@/pages/Landing";
import type { MapSummary, User } from "@/lib/types";

const maps = (...ids: string[]) => ids.map((id) => ({ id }));

describe("directTarget: route decision", () => {
  it("recorded last map wins while it still exists", () => {
    expect(pickDirectTargetId(maps("a", "b", "c"), "c")).toBe("c");
    expect(directTargetPath(maps("a", "b", "c"), "b")).toBe("/maps/b");
  });
  it("no record -> most recently updated map (list head)", () => {
    expect(pickDirectTargetId(maps("newest", "older"), null)).toBe("newest");
  });
  it("stale record (map deleted) falls through to the list head", () => {
    expect(pickDirectTargetId(maps("newest", "older"), "gone")).toBe("newest");
  });
  it("empty library -> no target, route falls back to the map list", () => {
    expect(pickDirectTargetId([], "anything")).toBeNull();
    expect(directTargetPath([], null)).toBe("/maps");
  });
  it("first run: the seeded sample is the only map and is picked", () => {
    expect(directTargetPath(maps("sample-id"), null)).toBe("/maps/sample-id");
  });
});

describe("lastMapStore: persistence", () => {
  function fakeStorage() {
    const m = new Map<string, string>();
    return {
      getItem: (k: string) => (m.has(k) ? (m.get(k) as string) : null),
      setItem: (k: string, v: string) => void m.set(k, v),
      dump: m,
    };
  }
  it("roundtrips the opened map id under the documented key", () => {
    const s = fakeStorage();
    expect(loadLastMapId(s)).toBeNull();
    saveLastMapId("map-42", s);
    expect(s.dump.get(LAST_MAP_STORAGE_KEY)).toBe("map-42");
    expect(loadLastMapId(s)).toBe("map-42");
  });
  it("an empty id is never stored", () => {
    const s = fakeStorage();
    saveLastMapId("", s);
    expect(loadLastMapId(s)).toBeNull();
  });
  it("throwing storage degrades to null / no-op instead of crashing", () => {
    const bad = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("denied");
      },
    };
    expect(loadLastMapId(bad)).toBeNull();
    expect(() => saveLastMapId("x", bad)).not.toThrow();
  });
});

describe("Landing: local branch redirects, online branch unchanged", () => {
  const meUser = (local_mode: boolean): User => ({
    id: "u1",
    email: "demo@omap.cn",
    name: "演示用户",
    created_at: "2026-01-01T00:00:00Z",
    local_mode,
  });
  function renderLanding(me: User, mapList?: MapSummary[]) {
    const qc = new QueryClient();
    qc.setQueryData(["me"], me);
    if (mapList) qc.setQueryData(["maps"], mapList);
    return renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: qc },
        createElement(MemoryRouter, null, createElement(Landing)),
      ),
    );
  }
  const sampleList = [{ id: "sample-id" } as MapSummary];

  it("local + maps known -> redirect branch (landing hero never renders)", () => {
    const html = renderLanding(meUser(true), sampleList);
    expect(html).not.toContain("hero-title");
    expect(html).not.toContain("nav-login");
  });
  it("local + map list still loading -> neutral loading gate, not the landing page", () => {
    const html = renderLanding(meUser(true));
    expect(html).toContain("local-direct-loading");
    expect(html).not.toContain("hero-title");
  });
  it("local + empty library -> redirect branch to the map list (no hero)", () => {
    const html = renderLanding(meUser(true), []);
    expect(html).not.toContain("hero-title");
  });
  it("online (local_mode false) -> landing page renders exactly as before", () => {
    // A signed-in online user: hero + 「我的地图」 nav, as it has
    // always rendered. The local branch must not interfere.
    const html = renderLanding(meUser(false));
    expect(html).toContain("hero-title");
    expect(html).toContain("nav-my-maps");
    expect(html).not.toContain("local-direct-loading");
  });
});
