import type { Control, Feature, Pt, SheetData } from "@/lib/types";

// Mirror of the backend sample map — used for the landing-page preview only.
// Single source of truth is the backend: geometry in backend/lib/sample_map.py,
// name/scale/paper/contour interval as seeded by backend/routers/maps.py
// create_sample_map() (scale 5000, A4 portrait, contour_interval 5).
// Keep every value below in sync with the backend copies.
let n = 0;
const f = (symbol: string, points: Pt[], text: string | null = null): Feature => ({
  id: `s${n++}`,
  symbol,
  points,
  text,
});
const ctl = (kind: Control["kind"], x: number, y: number, code: number | null = null, d = "", g = "", f = ""): Control => ({
  id: `c${n++}`,
  kind,
  x,
  y,
  code,
  c: "",
  d,
  e: "",
  f,
  g,
  h: "",
});

export const SAMPLE_MAP: SheetData = {
  name: "示例 · 镜湖公园短距离",
  scale: 5000,
  width: 1050,
  height: 1485,
  contour_interval: 5,
  features: [
    f("open_land", [[90, 230], [420, 170], [540, 360], [330, 540], [110, 470]]),
    f("rough_open", [[560, 1080], [760, 1040], [820, 1180], [620, 1220]]),
    f("forest_slow", [[600, 640], [960, 600], [990, 980], [720, 1060], [560, 880]]),
    f("forest_difficult", [[700, 720], [880, 700], [900, 880], [760, 920]]),
    f("vegetation_impassable", [[760, 260], [920, 240], [940, 420], [790, 450]]),
    f("lake", [[190, 900], [370, 850], [440, 970], [310, 1060], [170, 1010]]),
    f("marsh", [[430, 1110], [580, 1140], [560, 1240], [400, 1220]]),
    f("paved_area", [[820, 1260], [980, 1250], [990, 1340], [830, 1350]]),
    f("building", [[860, 1150], [930, 1150], [930, 1210], [860, 1210]]),
    f("contour", [[60, 640], [220, 590], [400, 615], [560, 550], [720, 575], [1000, 500]]),
    f("index_contour", [[60, 720], [240, 670], [420, 700], [590, 630], [760, 660], [1000, 590]]),
    f("contour", [[60, 800], [180, 760], [300, 790], [470, 760], [620, 720], [780, 760], [1000, 690]]),
    f("form_line", [[520, 300], [600, 250], [700, 290], [680, 380], [580, 400], [520, 300]]),
    f("contour", [[140, 140], [300, 110], [480, 120], [640, 90], [820, 120], [1000, 80]]),
    f("stream", [[440, 970], [500, 1040], [560, 1100], [620, 1180]]),
    f("road", [[0, 1380], [300, 1320], [700, 1340], [1050, 1270]]),
    f("track", [[300, 1320], [330, 1150], [470, 880], [600, 640]]),
    f("footpath", [[600, 640], [650, 470], [700, 300], [720, 120]]),
    f("fence", [[820, 1260], [820, 1100], [1000, 1080]]),
    f("cliff", [[250, 330], [300, 360], [350, 350]]),
    f("knoll", [[260, 470]]),
    f("knoll", [[640, 330]]),
    f("boulder", [[880, 880]]),
    f("boulder", [[470, 1000]]),
    f("depression", [[150, 590]]),
    f("water_hole", [[510, 1150]]),
    f("label", [[230, 960]], "镜湖"),
    f("label", [[110, 300]], "西草坪"),
  ],
  controls: [
    ctl("start", 520, 1300),
    ctl("control", 260, 470, 31, "土丘", "北侧"),
    ctl("control", 640, 330, 32, "土丘", "顶部"),
    ctl("control", 880, 880, 33, "巨石", "东侧", "1.5m"),
    ctl("control", 470, 1000, 34, "巨石", "西侧"),
    ctl("control", 510, 1150, 35, "水坑"),
    ctl("finish", 700, 1300),
  ],
};
