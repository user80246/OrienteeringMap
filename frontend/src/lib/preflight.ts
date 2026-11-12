// Print preflight (Phase K3): a quality status shown beside the
// 打印出图 button — scale/paper set, control codes legal (same
// house rules as the course tools: codes >= 31, no duplicates),
// every control carrying a D feature, unsurveyed features counted,
// the finished-sheet event name present. Three tiers:
//   2 可正式出图 · 1 有待完善 · 0 草稿级
// The check is a HINT ONLY — it never blocks printing (Lijian's
// standing rule: printing is available from any station, ungated).

import { PAPERS } from "./symbols";
import { layoutOf } from "./types";
import type { MapDoc } from "./types";

export interface PreflightItem {
  key: string;
  /** "ok" passes, "warn" = worth fixing, "bad" = draft-level problem. */
  state: "ok" | "warn" | "bad";
  label: string;
}

export interface PreflightResult {
  level: 0 | 1 | 2;
  levelLabel: "可正式出图" | "有待完善" | "草稿级";
  items: PreflightItem[];
}

export function preflight(doc: MapDoc): PreflightResult {
  const items: PreflightItem[] = [];

  // v1.12: scale and paper are reported as separate items —
  // they are independent settings and must read that way.
  const scaleOk = doc.scale >= 500 && doc.scale <= 50000;
  items.push({
    key: "scale",
    state: scaleOk ? "ok" : "bad",
    label: scaleOk ? `比例尺 1:${doc.scale.toLocaleString()} 已设定` : "比例尺未正确设定",
  });
  const paperName =
    PAPERS.find((p) => p.width === doc.width && p.height === doc.height)?.name ??
    `自定义 ${Math.round(doc.width / 5)}×${Math.round(doc.height / 5)} mm`;
  const paperOk = doc.width > 0 && doc.height > 0;
  items.push({
    key: "paper",
    state: paperOk ? "ok" : "bad",
    label: paperOk ? `纸张 ${paperName} 已设定` : "纸张未正确设定",
  });

  const points = doc.controls.filter((c) => c.kind === "control");
  const codes = points.map((c) => c.code);
  const dup = codes.filter((c, i) => c !== null && c !== undefined && codes.indexOf(c) !== i);
  const invalid = points.filter((c) => c.code === null || c.code === undefined || c.code < 31);
  if (points.length === 0) {
    items.push({ key: "codes", state: "bad", label: "尚无检查点（先在「线路设计」放置检查点）" });
  } else if (dup.length || invalid.length) {
    const bits: string[] = [];
    if (invalid.length) bits.push(`${invalid.length} 个代码缺失或小于 31`);
    if (dup.length) bits.push(`代码重复：${[...new Set(dup)].join("、")}`);
    items.push({ key: "codes", state: "bad", label: `检查点代码问题：${bits.join("；")}` });
  } else {
    items.push({ key: "codes", state: "ok", label: `检查点 ${points.length} 个，代码均 ≥31 且无重复` });
  }

  const noD = points.filter((c) => !(c.d_sym || (c.d && c.d.trim())));
  items.push({
    key: "desc-d",
    state: points.length === 0 ? "warn" : noD.length === 0 ? "ok" : "warn",
    label:
      points.length === 0
        ? "检查点说明尚无可核对项"
        : noD.length === 0
          ? "每个检查点都已填 D 列特征"
          : `${noD.length} 个检查点未填 D 列特征（${noD.map((c) => c.code ?? "?").join("、")}）`,
  });

  const unsurveyed = doc.features.filter((f) => f.surveyed !== true).length;
  items.push({
    key: "surveyed",
    state: unsurveyed === 0 ? "ok" : "warn",
    label: unsurveyed === 0 ? `全部 ${doc.features.length} 个地物已核勘` : `未核勘地物 ${unsurveyed} 项（共 ${doc.features.length} 个地物）`,
  });

  const hasName = layoutOf(doc).event_name.trim().length > 0;
  items.push({
    key: "event-name",
    state: hasName ? "ok" : "warn",
    label: hasName ? "版面赛事名已填" : "版面赛事名未填（成品图将没有赛事标题）",
  });

  const level: 0 | 1 | 2 = items.some((i) => i.state === "bad") ? 0 : items.some((i) => i.state === "warn") ? 1 : 2;
  return { level, levelLabel: level === 2 ? "可正式出图" : level === 1 ? "有待完善" : "草稿级", items };
}
