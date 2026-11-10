// Editor vocab label -> IOF pictorial symbol id, for description columns
// C-H (see iofDesc.ts for lookup/coverage helpers). Pure data, no imports,
// so tooling and test scripts can load it directly.
//
// Options with no pictorial counterpart are deliberately absent: the table
// falls back to showing their text (never a blank cell).
//
// Judgement calls worth knowing:
// - 土丘 -> 1.10 knoll (2018): the sample course's knoll features use 土丘.
//   小丘 -> 1.9 hill, the closest remaining landform symbol.
// - 石块 and 巨石 both -> 2.4 boulder; IOF has one boulder symbol, the
//   size difference belongs in column F.
// - 空地 -> 4.1 open land (4.4 clearing is the narrower "forest clearing").
// - 道路交叉 -> 10.1 crossing: in the IOF scheme crossings live in column
//   F's symbol family, but the editor keeps the option in column D; the
//   renderer only cares about the id.
// - G 内角/外角/尖端/尽头/中部: IOF position symbols for corners, tips and
//   ends always carry a direction (11.4NE, 11.6E, 11.8S...); the editor's
//   directionless generics have no pictorial counterpart -> text fallback.

export const VOCAB_IOF: Record<"c" | "d" | "e" | "g" | "h", Record<string, string>> = {
  c: {
    北: "0.1N", 东北: "0.2NE", 东: "0.1E", 东南: "0.2SE", 南: "0.1S",
    西南: "0.2SW", 西: "0.1W", 西北: "0.2NW", 上: "0.3", 中: "0.5", 下: "0.4",
  },
  d: {
    土丘: "1.10", 小丘: "1.9", 凹地: "1.12", 小凹地: "1.13", 冲沟: "1.7",
    鞍部: "1.11", 陡坎: "1.4", 陡崖: "2.1", 巨石: "2.4", 石块: "2.4",
    石群: "2.5", 洞穴: "2.3", 湖泊: "3.1", 水坑: "3.3", 小溪: "3.4",
    沼泽: "3.7", 泉: "3.10", 空地: "4.1", 植被边界: "4.7", 灌木丛: "4.5",
    独立树: "4.9", 道路交叉: "10.1", 小径: "5.2", 围栏: "5.9", 建筑物: "5.11",
    电线杆: "5.6", 桥: "5.4", 台阶: "5.24",
  },
  e: {
    浅: "8.2", 深: "8.3", 长满植被: "8.4", 开阔: "8.5",
    石质: "8.6", 沼泽: "8.7", 沙质: "8.8", 倒塌: "8.11",
  },
  g: {
    北侧: "11.1N", 东侧: "11.1E", 南侧: "11.1S", 西侧: "11.1W",
    顶部: "11.11", 脚下: "11.13", 弯处: "11.7", 之间: "11.15",
  },
  h: {
    饮水站: "12.2", 急救站: "12.1", 无线电检查点: "12.3", 人工检查站: "12.4",
  },
};
