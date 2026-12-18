# OrienteeringMap v6.60 版本说明

- **版本**：OrienteeringMap v6.60
- **日期**：2026-12-08
- **形态**：通用引擎本体 ＋ QE 地区配置（`config/qe/`）的完整发布包。
本文件与 `RESIDUALS-v6.60.md`（已知未决）随包交付，请一并阅读。
前版说明 `RELEASE-NOTES-v6.59.md` 亦随包保留备查。

## 本版定位

v6.60 是「崩溃修复轮」：**v6.59 ＋ 仅此一修**——修复非 HRDEM 路径
生成崩溃。用户 2026-12-08 在 v6.59 上生成 UBC 时报
`UnboundLocalError: _corr_lines` 而中断。引擎内容与画法口径与
v6.59 完全一致，本版只移动一个代码块的位置，不改任何判级、画法
与验收口径。

## 故障与根因

- **现象**：生成中途崩溃：`UnboundLocalError: cannot access local
variable '_corr_lines' where it is not associated with a value`
（v6.59 包内 `orienteering_map.py` 15376 行 `if _corr_lines:`）。
- **根因**：独立路廊保护块（`_corr_ids`、`_corr_lines = []`、try 构建、
`def _corr_match`）只读 OSM `elements`、`proj`、`LineString`，与高程
无关，却被嵌在 `if elev_source == "hrdem":` 分支内的
`if _fine2 is not None:` 里。凡走非 HRDEM 路径（加拿大境外默认
GLO-30；HRDEM 获取失败回退 SRTM），或 HRDEM 拿到但
`_sample_fine_dtm` 返回 None，赋值都被跳过，而 15376 行无条件
读取 → 崩溃。
- **触发路径三条**：①加拿大境外（GLO-30）；②HRDEM 获取失败回退；
③HRDEM 拿到但细 DTM 采样为空。用户报的 UBC 属于 ② 或 ③ 之一
（见复现一节）。

## 复现（未修复的 v6.59，2026-12-08）

- **伦敦海德公园（51.5074, −0.1657），400×400 m，1:4000，
`--interval 2`，sprint，`--no-course`**：高程来源 Copernicus DEM
GLO-30，约 55 秒后在 15376 行以同一 `UnboundLocalError` 崩溃，
EXIT=1。触发路径 ① 复现。
- **UBC（49.2606, −123.2460），同口径 400×400 m**：本机高程来源
HRDEM（加拿大 LiDAR 1 米，网格 115×115），`_fine2` 非空（日志有
「台面立项收紧 6→2」），跑过旧崩溃点、完整出图（PNG＋PDF＋OMAP），
EXIT=0，约 12 分钟。结论：**本机 HRDEM 路径健康**；用户在 UBC 的
崩溃说明他那台机器上 HRDEM 没拿到（回退，路径 ②）或 `_fine2`
为空（路径 ③）——二者中是哪一个，需以他那边的运行日志高程来源
行为准，本版不作定论。

## 本版改动（仅此一处，不含其他）

- 把独立路廊保护块（包内原 13558–13616 行）**整体前移到
`if elev_source == "hrdem":`（原 13026 行）之前**，缩进 16→4 格；
15376 行使用处不动。块内代码只读 `elements`／`proj`／`LineString`
（`proj` 10234 行定义、`elements` 10264/10268 行加载，其间无再
赋值），前移后在所有高程路径下都有值，三条触发路径同治。
- 同改根 `orienteering_map.py`（原约 13835–13893 行 → 13303 行前）。
- 引擎文件头注释 v6.35 → v6.60（附注：自 v6.35 起未随发布版递增，
本版起与发布版对齐；文中「v6.35 起」等历史表述保留）。
- `web_ui.py` 版本标记 6 处升为 v6.60（文件头、顶部徽标、版本文字、
改进横幅改写为本版修复说明、启动打印两行）。
- **未动**：`_roads_pre` 的两处 try/except 读取（只会静默跳过功能、
不致命；初始化改动有出坏图风险）；`datasets/identity-renames/`
保持包内 17 条（根的 GRX 36 条是另一批待验收工作，不同步）。

## 验证（2026-12-08，修后重跑）

- **AST 支配检查**：修复后两份文件里 `_corr_lines` 的每次读取都被
  前面的无条件赋值支配——包内赋值 13043 行（main 体直接子句），
  读取 13064／13072／13076／15379／19734 行；根赋值 13320 行，读取
  13341／13349／13353／15656／20011 行。两份文件均 DOMINANCE OK
  （行号为成品包内实测；另对包内发货文件本身重跑检查亦通过）。
- **伦敦重跑**（同一地点同一范围，修后 v6.60 源）：高程来源仍为
  GLO-30（与复现一致），跑过旧崩溃点（日志「道路双轴定级 501 铺装面
  13 段、505 未铺装步道/车道 18 段、532 台阶 1 段」），完整出图
  EXIT=0，约 11.4 分钟；PNG 1,335,446 字节（2692×3188 RGBA）、
  PDF 6,859,412 字节、OMAP 237,332 字节。
- **UBC 重跑**（同一地点同一范围，修后 v6.60 源，HRDEM 路径）：
  高程来源仍为 HRDEM（与复现一致），跑过旧崩溃点，完整出图
  EXIT=0，约 13.3 分钟；PNG 3,001,460 字节、PDF 7,134,699 字节、
  OMAP 649,814 字节。**PNG 与 OMAP 与未修复 v6.59 复现的 UBC 出图
  逐字节一致**（md5 `691c498cab3f176ed6a144085b4c316d`／
  `787791edd7cd5734fecd320d6effb67d`），是 HRDEM 路径行为不变的
  直接证据；PDF 字节不同系内嵌时间戳所致。

- **HRDEM 路径行为不变论证**：前移的代码块读的是同一份
`elements`／`proj`，输入与计算一字未改；HRDEM 路径下它原来在
`if _fine2 is not None:` 里执行、现在在 `if elev_source` 之前执行，
两处读到的 `elements`／`proj` 是同一对象，`_corr_lines` 的构建结果
完全相同；打标读取处也不动。因此 QE／HRDEM 路径下走廊
保护的结果与 v6.59 一致。UBC 重跑（HRDEM 路径）出图正常即为旁证；
未跑 43 分钟 QE 全图（范围与口径未变，全图重跑不在本修复轮内）。
- **zip 清单核对**：包内 167 文件，与 v6.59 包清单一致，仅新增
  `RELEASE-NOTES-v6.60.md` 与 `RESIDUALS-v6.60.md`；内容有变的文件仅
  `orienteering_map.py`、`web_ui.py`（＋2 个新说明文件），其余文件与
  v6.59 包逐字节一致；无 `.tile-cache`／`__pycache__`／`*.pyc`。
  成品 md5 见交付报告。

## 已知未决

见 `RESIDUALS-v6.60.md`（以 v6.59 清单为底结转，本版只修崩溃，
未决项无一关闭）。
