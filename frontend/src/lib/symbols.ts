// ISOM 2017-2 symbol set (34 map symbols + text note; the last six map
// symbols — wall / tower / cairn / prominent man-made feature / spring /
// vegetation boundary — were added in Phase H after a field-survey
// coverage audit: they are the features a surveyor most often has to add
// by hand and the original 25 had no glyph for them). Sheet units:
// 5 units = 1 mm on paper; rendering geometry/line weights in
// MapSheet.tsx follow ISOM 2017-2 magnitudes.
import { getLang } from "@/lib/i18n";

export type SymbolKind = "point" | "line" | "area" | "text";
export type CategoryKey = "landform" | "rock" | "water" | "vegetation" | "manmade" | "text";

export const ISOM = {
  brown: "#C85A17",
  black: "#1A1A1A",
  blue: "#0088CE",
  yellow: "#FFC233",
  yellowLight: "#FFE6A1",
  green1: "#C5E7B0",
  green2: "#8BCB6E",
  green3: "#3DA246",
  paved: "#E8C9A0",
  course: "#D9148C",
} as const;

export interface SymbolDef {
  code: string;
  isom: string;
  name: string;
  nameEn: string;
  kind: SymbolKind;
  category: CategoryKey;
  /** draw order: lower first */
  z: number;
}

export const CATEGORIES: { key: CategoryKey; name: string; nameEn: string; color: string }[] = [
  { key: "landform", name: "地貌 · 等高线", nameEn: "Landform", color: ISOM.brown },
  { key: "rock", name: "岩石与石块", nameEn: "Rock & boulders", color: ISOM.black },
  { key: "water", name: "水系与湿地", nameEn: "Water & marsh", color: ISOM.blue },
  { key: "vegetation", name: "植被与开阔地", nameEn: "Vegetation & open land", color: ISOM.green3 },
  { key: "manmade", name: "人工地物", nameEn: "Man-made features", color: ISOM.black },
  { key: "text", name: "注记", nameEn: "Text", color: ISOM.black },
];

export const SYMBOLS: SymbolDef[] = [
  { code: "contour", isom: "101", name: "等高线", nameEn: "Contour", kind: "line", category: "landform", z: 40 },
  { code: "index_contour", isom: "102", name: "计曲线", nameEn: "Index contour", kind: "line", category: "landform", z: 40 },
  { code: "form_line", isom: "103", name: "辅助等高线", nameEn: "Form line", kind: "line", category: "landform", z: 40 },
  { code: "knoll", isom: "112", name: "小丘", nameEn: "Small knoll", kind: "point", category: "landform", z: 70 },
  { code: "depression", isom: "116", name: "小凹地", nameEn: "Small depression", kind: "point", category: "landform", z: 70 },
  { code: "cliff", isom: "201", name: "陡崖", nameEn: "Cliff", kind: "line", category: "rock", z: 50 },
  { code: "boulder", isom: "204", name: "石块", nameEn: "Boulder", kind: "point", category: "rock", z: 70 },
  { code: "boulder_field", isom: "208", name: "石块群", nameEn: "Boulder field", kind: "point", category: "rock", z: 70 },
  { code: "stony_ground", isom: "210", name: "石质地", nameEn: "Stony ground", kind: "area", category: "rock", z: 30 },
  { code: "lake", isom: "301", name: "湖泊/池塘", nameEn: "Lake", kind: "area", category: "water", z: 25 },
  { code: "water_hole", isom: "303", name: "水坑", nameEn: "Waterhole", kind: "point", category: "water", z: 70 },
  { code: "stream", isom: "305", name: "小溪", nameEn: "Stream", kind: "line", category: "water", z: 45 },
  { code: "marsh", isom: "308", name: "沼泽", nameEn: "Marsh", kind: "area", category: "water", z: 28 },
  { code: "open_land", isom: "401", name: "开阔地", nameEn: "Open land", kind: "area", category: "vegetation", z: 10 },
  { code: "rough_open", isom: "403", name: "半开阔地", nameEn: "Rough open land", kind: "area", category: "vegetation", z: 10 },
  // 405 / 407 / 409 joined in local v1.7: the field-photo verdict
  // panel grades vegetation in all six ISOM runnability grades, and
  // the survey palette needs the same three for hand-drawn survey
  // corrections. 405 renders white (runnable forest IS white on the
  // sheet); 407/409 render as green vertical-stripe screens over
  // white (MapSheet patterns ug1/ug2).
  { code: "forest_runnable", isom: "405", name: "可通行林地", nameEn: "Forest: easy running", kind: "area", category: "vegetation", z: 11 },
  { code: "forest_slow", isom: "406", name: "跑动较慢林", nameEn: "Forest: slow running", kind: "area", category: "vegetation", z: 12 },
  { code: "undergrowth_slow", isom: "407", name: "灌木慢行地", nameEn: "Undergrowth: slow running", kind: "area", category: "vegetation", z: 12 },
  { code: "forest_difficult", isom: "408", name: "难跑林", nameEn: "Forest: difficult to run", kind: "area", category: "vegetation", z: 13 },
  { code: "undergrowth_difficult", isom: "409", name: "灌木难行地", nameEn: "Undergrowth: difficult to run", kind: "area", category: "vegetation", z: 13 },
  { code: "vegetation_impassable", isom: "410", name: "不可通行植被", nameEn: "Vegetation: impassable", kind: "area", category: "vegetation", z: 14 },
  { code: "paved_area", isom: "501", name: "铺装地面", nameEn: "Paved area", kind: "area", category: "manmade", z: 20 },
  { code: "road", isom: "502", name: "公路", nameEn: "Road", kind: "line", category: "manmade", z: 55 },
  { code: "track", isom: "505", name: "车行小道", nameEn: "Vehicle track", kind: "line", category: "manmade", z: 55 },
  { code: "footpath", isom: "506", name: "小径", nameEn: "Footpath", kind: "line", category: "manmade", z: 55 },
  { code: "powerline", isom: "511", name: "电力线", nameEn: "Power line", kind: "line", category: "manmade", z: 58 },
  { code: "wall", isom: "513", name: "石墙", nameEn: "Wall", kind: "line", category: "manmade", z: 58 },
  { code: "fence", isom: "516", name: "围栏", nameEn: "Fence", kind: "line", category: "manmade", z: 58 },
  { code: "building", isom: "521", name: "建筑物", nameEn: "Building", kind: "area", category: "manmade", z: 60 },
  { code: "cairn", isom: "526", name: "石标（纪念碑）", nameEn: "Cairn", kind: "point", category: "manmade", z: 70 },
  { code: "monument", isom: "530", name: "人工标志物", nameEn: "Prominent man-made feature", kind: "point", category: "manmade", z: 70 },
  { code: "tower", isom: "535", name: "高塔", nameEn: "High tower", kind: "point", category: "manmade", z: 70 },
  { code: "spring", isom: "309", name: "泉/水井", nameEn: "Spring", kind: "point", category: "water", z: 70 },
  { code: "vegetation_boundary", isom: "416", name: "植被边界", nameEn: "Vegetation boundary", kind: "line", category: "vegetation", z: 35 },
  { code: "label", isom: "—", name: "文字注记", nameEn: "Text note", kind: "text", category: "text", z: 90 },
];

/**
 * Field-survey palette groups (Phase H, station 2 实勘修图). The surveyor
 * thinks in "what did I find out there" — paths / man-made / water /
 * terrain & vegetation / notes — not in ISOM chapter order, so the survey
 * palette groups by task. Every symbol appears in exactly one group
 * (asserted by scripts/prove-phase-h.test.tsx). The ISOM-chapter
 * CATEGORIES above stay the canonical classification (Inspector's
 * same-kind symbol switcher and z-order do not depend on grouping).
 */
export const SURVEY_GROUPS: { key: string; name: string; color: string; codes: string[] }[] = [
  { key: "paths", name: "路径类", color: ISOM.black, codes: ["road", "track", "footpath"] },
  {
    key: "manmade",
    name: "人工物类",
    color: ISOM.black,
    codes: ["building", "paved_area", "fence", "wall", "powerline", "tower", "cairn", "monument"],
  },
  { key: "water", name: "水体类", color: ISOM.blue, codes: ["lake", "stream", "water_hole", "spring", "marsh"] },
  {
    key: "terrain",
    name: "植被地貌类",
    color: ISOM.brown,
    codes: [
      "contour", "index_contour", "form_line", "knoll", "depression", "cliff", "boulder",
      "boulder_field", "stony_ground", "vegetation_boundary", "open_land", "rough_open",
      "forest_runnable", "forest_slow", "undergrowth_slow", "forest_difficult",
      "undergrowth_difficult", "vegetation_impassable",
    ],
  },
  { key: "notes", name: "注记", color: ISOM.black, codes: ["label"] },
];

export const SYMBOL_BY_CODE: Record<string, SymbolDef> = Object.fromEntries(
  SYMBOLS.map((s) => [s.code, s]),
);

/** Localised display name for a symbol code (v1.18): the ISOM
 *  English name in en mode, the Chinese name otherwise; an unknown
 *  code falls back to the code itself. */
export function symbolName(code: string | undefined): string {
  if (!code) return "";
  const def = SYMBOL_BY_CODE[code];
  if (!def) return code;
  return getLang() === "en" ? def.nameEn : def.name;
}

/** Localised display name for a symbol category key (v1.18). */
export function categoryName(key: string): string {
  const cat = CATEGORIES.find((c) => c.key === key);
  if (!cat) return key;
  return getLang() === "en" ? cat.nameEn : cat.name;
}

// IOF control description options (columns C–H), Chinese labels.
export const DESC_C = ["北", "东北", "东", "东南", "南", "西南", "西", "西北", "上", "中", "下"];
export const DESC_D = [
  "土丘", "小丘", "凹地", "小凹地", "冲沟", "鞍部", "山顶", "陡坎", "陡崖", "巨石", "石块",
  "石群", "洞穴", "湖泊", "水坑", "小溪", "沼泽", "泉", "空地", "植被边界", "灌木丛", "独立树",
  "道路交叉", "小径", "小路尽头", "围栏", "围栏转角", "建筑物", "墙角", "电线杆", "桥", "台阶",
];
export const DESC_E = ["浅", "深", "长满植被", "开阔", "石质", "沼泽", "沙质", "倒塌"];
export const DESC_G = [
  "北侧", "东侧", "南侧", "西侧", "顶部", "脚下", "内角", "外角", "尖端", "弯处", "中部", "之间", "尽头",
];
export const DESC_H = ["饮水站", "急救站", "无线电检查点", "人工检查站"];

export const SCALES = [4000, 5000, 7500, 10000, 15000];

export const PAPERS: { key: string; name: string; width: number; height: number }[] = [
  { key: "a4p", name: "A4 竖版", width: 1050, height: 1485 },
  { key: "a4l", name: "A4 横版", width: 1485, height: 1050 },
  { key: "a3p", name: "A3 竖版", width: 1485, height: 2100 },
  { key: "a3l", name: "A3 横版", width: 2100, height: 1485 },
  // North-American Letter (216 × 279 mm), added v1.12 at Lijian's
  // request: the paper set is A4 / A3 / Letter only.
  { key: "ltp", name: "Letter 竖版", width: 1080, height: 1395 },
  { key: "ltl", name: "Letter 横版", width: 1395, height: 1080 },
];
