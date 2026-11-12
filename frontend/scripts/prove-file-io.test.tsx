// Proofs for save/open-as-file (2026-11-10): the header's 保存文件
// downloads the whole document as {name}.orimap.json; 打开文件 parses
// it back into the create/update/base-image request bodies that the
// backend models validate, and the editor lands on the same station
// after the jump (lib/stationStore).
// The backend half of the round trip is scripts/prove-file-io.py.
// Run: node_modules/.bin/vitest run --config scripts/proof.vitest.config.mts scripts/prove-file-io.test.tsx

import { describe, expect, it } from "vitest";
import { mapFileName, mapFilePayload, parseMapFile, serializeMapFile } from "../src/lib/fileIo.ts";
import { SAMPLE_MAP } from "../src/lib/sample.ts";
import { loadStation, saveStation, STATION_STORAGE_KEY } from "../src/lib/stationStore.ts";
import type { MapDoc, MapLayout } from "../src/lib/types.ts";

const LAYOUT: MapLayout = {
  event_name: "城市定向挑战赛",
  organizer: "市定向运动协会",
  show_desc: true,
  sponsors: [{ id: "sp1", name: "山地户外", logo: null, x: 0.13, y: 0.955, scale: 1.4, aspect: 2 }],
  event_info: { show: true, meeting_point: "Main Mall 南端广场", start_interval: "1 分钟", closing_time: "60 分钟", safety: "注意行人" },
  title_pos: { x: 0.42, y: 0.05 },
  desc_pos: { x: 0.78, y: 0.07 },
  org_pos: { x: 0.16, y: 0.86 },
};

function fixtureDoc(): MapDoc {
  return {
    id: "proof-io",
    name: "文件往返示例图",
    description: "备注一行",
    scale: SAMPLE_MAP.scale,
    width: SAMPLE_MAP.width,
    height: SAMPLE_MAP.height,
    contour_interval: 5,
    declination: 15.2,
    base_image: null,
    base_opacity: 0.45,
    base_visible: false,
    base_transform: { dx: 12.5, dy: -30, scale: 1.4 },
    layout: LAYOUT,
    whiteout_strokes: [
      { points: [[700, 30], [900, 44], [1012, 120]], radius: 55 },
      { points: [[26, 1452], [380, 1450]], radius: 62 },
    ],
    features: SAMPLE_MAP.features,
    controls: SAMPLE_MAP.controls.map((c) => (c.code === 33 ? { ...c, d: "壕沟", d_sym: "2.10" } : c)),
    created_at: "2026-11-10T00:00:00Z",
    updated_at: "2026-11-10T00:00:00Z",
  };
}

describe("file io — export carries the complete document", () => {
  it("payload holds every editable field, incl. symbols / whiteout / layout positions / base transform", () => {
    const doc = fixtureDoc();
    const payload = mapFilePayload(doc);
    expect(Object.keys(payload).sort()).toEqual(
      [
        "name", "description", "scale", "width", "height", "contour_interval",
        "declination",
        "base_image", "base_opacity", "base_visible", "base_transform",
        "layout", "whiteout_strokes", "features", "controls",
      ].sort(),
    );
    expect(payload.whiteout_strokes).toEqual(doc.whiteout_strokes);
    expect(payload.layout.title_pos).toEqual({ x: 0.42, y: 0.05 });
    expect(payload.layout.desc_pos).toEqual({ x: 0.78, y: 0.07 });
    expect(payload.layout.org_pos).toEqual({ x: 0.16, y: 0.86 });
    expect(payload.base_transform).toEqual({ dx: 12.5, dy: -30, scale: 1.4 });
    expect(payload.controls.find((c) => c.code === 33)?.d_sym).toBe("2.10");
    // Server-owned fields are not exported.
    const text = serializeMapFile(doc);
    expect(text).not.toContain('"created_at"');
    expect(text).not.toContain('"owner_id"');
  });

  it("serialize → parse round trip is lossless", () => {
    const doc = fixtureDoc();
    const parsed = parseMapFile(serializeMapFile(doc));
    expect(parsed.create.name).toBe(doc.name);
    expect(parsed.create.scale).toBe(doc.scale);
    expect(parsed.create.width).toBe(doc.width);
    expect(parsed.create.height).toBe(doc.height);
    expect(parsed.create.contour_interval).toBe(5);
    expect(parsed.create.base_transform).toEqual(doc.base_transform);
    expect(parsed.create.layout).toEqual(LAYOUT);
    expect(parsed.create.whiteout_strokes).toEqual(doc.whiteout_strokes);
    expect(parsed.update).toEqual({
      name: doc.name,
      description: doc.description,
      scale: doc.scale,
      // Phase K0: the update body carries the paper size too (its
      // absence is what made paper changes revert on reload).
      width: doc.width,
      height: doc.height,
      contour_interval: 5,
      declination: 15.2,
      base_opacity: 0.45,
      base_visible: false,
      base_transform: doc.base_transform,
      layout: LAYOUT,
      whiteout_strokes: doc.whiteout_strokes,
      features: doc.features,
      controls: doc.controls,
    });
    expect(parsed.baseImage).toBeNull();
  });

  it("a base image in the file is routed to the base-image step", () => {
    const doc = fixtureDoc();
    const withBase = { ...doc, base_image: "data:image/png;base64,iVBORw0KGgo=" };
    const parsed = parseMapFile(serializeMapFile(withBase));
    expect(parsed.baseImage).toBe("data:image/png;base64,iVBORw0KGgo=");
  });

  it("download filename is sanitised", () => {
    expect(mapFileName("镜湖/公园:A")).toBe("镜湖_公园_A.orimap.json");
    expect(mapFileName("")).toBe("未命名地图.orimap.json");
  });
});

describe("file io — bad files fail with a Chinese message, before any request", () => {
  it("not JSON / not an object / missing core fields / wrong types", () => {
    expect(() => parseMapFile("{oops")).toThrow("不是有效的 JSON");
    expect(() => parseMapFile("[1,2]")).toThrow("不是一张地图的数据");
    expect(() => parseMapFile('{"features":[],"controls":[]}')).toThrow("缺少地图名称");
    expect(() => parseMapFile('{"name":"x","controls":[]}')).toThrow("缺少地物数据");
    expect(() => parseMapFile('{"name":"x","features":[],"controls":{}}')).toThrow("缺少检查点数据");
    expect(() => parseMapFile('{"name":"x","features":[],"controls":[],"scale":"4000"}')).toThrow("不是数字");
    expect(() => parseMapFile('{"name":"x","features":[],"controls":[],"whiteout_strokes":7}')).toThrow("刷白笔迹");
  });
});

describe("station store — the station survives the jump to the imported map", () => {
  const fakeStorage = () => {
    const m = new Map<string, string>();
    return {
      getItem: (k: string) => m.get(k) ?? null,
      setItem: (k: string, v: string) => void m.set(k, v),
      dump: m,
    };
  };

  it("save → load round trip; junk values fall back to station 1", () => {
    const s = fakeStorage();
    expect(loadStation(s)).toBe(1);
    saveStation(3, s);
    expect(s.dump.get(STATION_STORAGE_KEY)).toBe("3");
    expect(loadStation(s)).toBe(3); // what the editor reads after navigate()
    saveStation(4, s);
    expect(loadStation(s)).toBe(4);
    s.setItem(STATION_STORAGE_KEY, "9");
    expect(loadStation(s)).toBe(1);
    s.setItem(STATION_STORAGE_KEY, "abc");
    expect(loadStation(s)).toBe(1);
    expect(loadStation(null)).toBe(1);
  });
});
