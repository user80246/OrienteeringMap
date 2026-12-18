# OrienteeringMap v6.57 版本说明

- **版本**：OrienteeringMap v6.57
- **日期**：2026-12-03
- **形态**：通用引擎本体 ＋ QE 地区配置（`config/qe/`）的完整发布包。
  本文件与 `RESIDUALS-v6.57.md`（已知未决）随包交付，请一并阅读。

## 本版定位

v6.56 被拒后版本冻结以来，引擎本体落地的全部定案画法与 2026-12
总批成果，合为这一版：

- 自 v6.56（结构治理轮）之后积压的定案画法逐项落进引擎本体，
  不再靠一次性试画链出图；
- 2026-12-03 总批按序跑完：判级链钉种子、S-RS-1 路面带边重定、
  S-DA-1 面界余账、S-DA-14 山顶西台地、回盖孔二期、影子门第三查、
  两条 SOP 签发，最后总图＋全量验收；113 条未定线已全部终局结账；
- **流程总纲 v1.0 已正式签发（2026-12-03）**：项目的最终成果是
  一套自家符合定向制图规范（ISSprOM/ISOM）的端到端制图流程，
  两层结构——通用流程层＋地区配置层。**QE（Queen Elizabeth Park）
  是地区配置实例 1**，其配置册随包在 `config/qe/qe-config.md`。
  > 注记（2026-12-04 补强批甲）：下版同步更正：签发主体与 GPT 复核状态口径以总纲 v1.0 文件头修订（2026-12-04 补强批甲）为准；已发布 v6.57 zip 内文本不回改。

生产代口径（final-phase4）：冻结 OSM（frozen-osm-r7）、HRDEM 钉扎
基线、种子链、等高距 2 m、阶段 H 全域，EXIT=0。回归验收口径为
**verify 33/34 项**：33 个判项＋记录项，实测 21/33 PASS＋3 记录项，
原有判项状态翻转 0（详见残差清单）。

## 内容清单（本版引擎本体）

- **判级链**：植被判级链本体落地（`grading_chain.py`），定性在先、
  定级在后；先草坪基准、再由低到高逐层加；深绿（410）只认植被
  减速证据，采样不足出待核查（浅蓝待勘），不以白（405）充缺测底色。
- **道路/路缘影子免疫**：道路类几何（路缘/路牙/路面带边/沿路平台线）
  定位不受树影影响——LAS 横断定位、影区正射亮度边不作定位源、
  设计几何续形、真盲段登记待实勘。影子门工具链见下「影子门三查」。
- **D3 台账**：路牙成图站作废后以正射/LAS 重定线位的台账与落改
  （北侧路牙设计几何：中段直线＋两端圆弧过渡；湾带阶梯折线内缘
  与直线外缘分开处理）。
- **RK-01**：回归清单常设化——已定案项进只增不减的常设回归清单，
  出图前逐项以量测证据核对，不过不交付（仪器见 `regression/`）。
- **平台边侧车**：`datasets/platform-edges/` 平台边裁决侧车全量随包，
  引擎按侧车落线。
- **台地/湾带/环岛侧车**：台地轮廓（`platform-outlines/`）、停车场
  湾带（`lot-bays/`、`lot-steps/`）、环岛等人工轮廓侧车随包；
  人工轮廓按规则几何落图（直线/直角/设计弧/规则分格），
  不沿像素描边锯齿走线。
- **AREA_CODES 映射与禁兜底**：`omap_export.py` 的 AREA_CODES 为
  kind→符号的唯一映射表；**禁止兜底**——未入表 kind 不默认映射、
  不静默导出，一律入 `.unresolved.json` 未决通道并报警。
  本版实例：`pitch_grass` 已降未决（删除其 520 映射，色板一致性
  不构成符号身份证据）；`garden_unconfirmed` 故意不入表。
- **identity-renames**：身份正名通道（`datasets/identity-renames/`，
  QE 侧车 17 条：T01 正名 1 条＋GEX 异常 16 条）——引擎在管线中段
  独立段按参照几何＋kind 匹配正名，只改 kind 不动几何，逐条具名
  日志，未命中具名报警，不静默丢弃。
- **指纹通道**：新模块 `fingerprint.py`——母面内容寻址指纹
  （canonical 环哈希＋几何哈希，`mother_id`）。面裁决 fit 落改前
  比对指纹：一致才照原守关走；无一相等则暂停该 fit 并具名登记，
  不硬落。守关数值（质心 2.0 m／tie 窗 0.25／副本阈 0.05／
  Hausdorff 2.5 m）零放宽，指纹不参与守关数值。
- **影子门三查**：`tools/shadowgate/` 侧车生产期后处理工具链
  （三查，第三查已接线、只报警），引擎渲染期不 import。
  详见 `tools/shadowgate/README.md`。
- **HRDEM 钉扎＋磁偏角补充**：HRDEM 以钉扎基线锁定重放
  （`datasets/hrdem-baseline-qe/`，基线 `qe-hrdem-baseline-v1`），
  不再逐次实时取数漂移；磁偏角钉扎值随 QE 配置登记
  （15.341405523385944°，见配置册），磁北线按规范蓝
  （#009EE0、0.12 mm、短距离间距 30 mm）绘制。
- **种子钉扎**：判级链随机种子钉死，organise 态跨代确定——
  final-phase4 实测 21 条 fit 母面指纹跨代逐字一致。
- **verify 33/34 项口径**：回归清单扩至 33 判项＋记录项
  （新增第 33 项 T01 无 520 守卫、第 34 项交付未决守卫为记录项）；
  第 32b 项拆双指标（原始判级正确率／可绘域指标分列）。
  仪器与包内运行限制见 `regression/README-v657.md`。

其余随包引擎模块（根目录 `.py` 全量）：路线/检查点描述表、.omap
导出、Web UI、正射身份层（`ortho_identity.py`）、纹理与植被经验
模块、治理模块（`governance.py`）、建筑修复库（`builtfix_lib.py`）
等，与 v6.56 同源、按当前引擎根版本原样收录。

## 两层结构说明（通用引擎＋地区配置）

- **通用层**：引擎本体（根目录 `.py`、`omap_data/`、`static/`、
  `vegetation-db/` 等）不含地区参数，适用于任何地点。
- **地区配置层**：`config/qe/` 为 QE 的地区配置实例：
  - `region.json`——地区机制登记：地区 id、图心锚点与 bbox、
    钉扎默认值（HRDEM 基线路径、OSM 冻结快照路径、阶段 H 范围）。
    **套用机制**：生成图心落入 bbox 且对应环境变量未显式设置时，
    引擎自动套用该地区的钉扎配置。
    **空字符串绕过口径**：显式将对应环境变量设为**空字符串**，
    即绕过钉扎（如改走实时 OSM／实时 HRDEM）；未设置与设空是
    两种不同语义，不得混淆。
  - `frozen-osm-r7.json`——QE 的 OSM 冻结快照 r7（生产口径输入）。
  - `qe-config.md`——QE 地区配置册（数据源/版本/坐标帧登记、
    校准值、本地先验、侧车与引擎通道、回归清单、未决指针）。

新地区按同一结构新建 `config/<region>/` 即可，引擎本体不改。

## 随包数据说明

- **裁决侧车全量**：`datasets/` 下 22 个侧车子目录（bank-rulings、
  building-verdicts、builtfix-rulings、cov-buildings-2015、
  detailaudit-holes、detailaudit-seams、face-verdicts、
  identity-renames、line-suppressions、lot-bays、lot-steps、
  osm-area-suppressions、paved-supplements、pending-open、
  plan-suppressions、platform-edges、platform-outlines、
  ruling-faces、shore-bank-candidates、stairways、
  veg-overprint-cuts、hrdem-baseline-qe）＋两份数据集登记 JSON。
- **HRDEM 基线**：`datasets/hrdem-baseline-qe/`（含 `manifest.json`、
  DSM/DTM 与已消费格），钉扎基线 `qe-hrdem-baseline-v1`。
- **LiDAR 预计算云**：`lidar_data/` 收录四份预计算点云及其边车
  JSON——QE 主云（cloud2022-qe）、QE m1（cloud2022-qe-m1）、
  QE ppen（cloud2022-qe-ppen）、KEW（cloud2022-kew）。
- **正射格缓存**：`datasets/cov-ortho-2022/` 只收 `grid-cache/`
  子目录全文＋`README.md`＋`DOWNLOAD-LOG.md`。格缓存覆盖 QE
  标准帧，正射身份层在标准帧内可直接工作。
- **公共树清单快照**：`.cov-cache/` 收录温哥华市公共树清单的
  引擎缓存两份（QE 帧半径档 3/7，2026-11 抓取，5,207＋1,655 条）。
  引擎运行时按帧心＋半径查此缓存，命中直接用；未命中时联网
  从温哥华市开放数据 API 拉取并回写缓存；无网且无缓存时日志
  明示「拉取失败」并回退 OSM 树＋冠层极大值（不静默）。随包
  快照保证 QE 标准帧离线可复现（发布验收实测：无此快照时
  在线拉取一旦失败，树门记录与生产代分叉）。
- **不随包的大数据**（有意排除，非遗漏）：
  - 原始正射瓦片约 **1.5 GB**（`geotiff/` 与瓦片 zip）不随包；
    获取路径与瓦片清单见随包的
    `datasets/cov-ortho-2022/README.md` 与 `DOWNLOAD-LOG.md`
    （City of Vancouver 开放数据 Orthophoto imagery 2022）。
  - 原始 LAS 约 **15 GB**（`lidar_data/cov2022-original/`）不随包；
    运行时只用上面的预计算云，原始 LAS 不是运行时数据。
  - `datasets/edgepilot-unink/` 实验侧车**排除**：它是 env 门控的
    试点，非生产默认路径，不随生产包分发。
- **缺数据时引擎行为**（不静默降级）：
  - **HRDEM 锁定缺失＝硬停**：钉扎基线缺失时引擎大声失败停机，
    不回退到低优先级高程源蒙混出图。
  - **正射身份层缺失＝大声跳过**：正射数据缺失时身份层跳过，
    并在日志中明示缺失与跳过，不静默以其他来源冒充正射证据。

## 与 v6.56 的差异要点

- v6.56 是结构治理轮（对象/元数据同行、工序状态可见、阶段追溯
  ＋紫床修复），画法与 v6.55 相同；**v6.57 是画法落地轮**：
  冻结期积压的定案画法全部落进引擎本体（见上「内容清单」）。
- 新增模块：`grading_chain.py`、`builtfix_lib.py`、`fingerprint.py`、
  `integration_r127.py`、`ortho_identity.py`（v6.56 包内无此五件）。
- Web UI 生成超时 900 s → **7200 s**：落地判级链后 QE 标准帧
  全量渲染实测约 55 分钟（慢机器/冷缓存更久），旧上限会在出
  图前误杀（发布验收两轮实测撞限：900 s 与 3600 s 各一次）；
  7200 s 只兜真挂死。README 端口号同步更正为 32917。
- **运行库版本下限（发布验收定案）**：`requirements.txt` 新增
  `shapely>=2.2`、`numpy>=2` 下限。实测 shapely 2.0.x
  （GEOS 3.11）在 QE 标准帧上出现平滑阈值翻转（47→50 面）、
  判级格漂移（约 700 格）、具名抑制未命中与组织阶段病理卡顿
  （>49 分钟未过）；shapely 2.2（GEOS 3.13）＋numpy 2.x 与
  生产代逐行一致。装依赖时勿降级到下限以下。
- 新增两层结构：`config/qe/` 地区配置（region.json 机制、
  frozen-osm-r7、qe-config.md）为本版新设，v6.56 无地区配置层。
- 数据面大幅扩充：v6.56 的 `datasets/` 只有两份登记 JSON；
  v6.57 随包 22 个裁决侧车子目录＋HRDEM 基线＋正射格缓存，
  LiDAR 预计算云由 2 份（qe、kew）扩至 4 份（新增 m1、ppen）。
- 新增 `tools/shadowgate/` 影子门侧车工具链（v6.56 无）。
- 回归口径扩容：verify 由旧口径扩至 33 判项＋记录项，
  32b 拆双指标；`regression/` 新增 `verify_engine.py`（实验室
  仪器）与 `README-v657.md`。
- AREA_CODES 禁兜底成文：pitch_grass 降未决、garden 确认守卫
  （garden 身份经确认才映射 520，冲突入 GEX 异常队列走未决通道）。

## 已知未决

全部未决照实列于随包 `RESIDUALS-v6.57.md`，包括交付警告
（未决区 263 面／6,825.0 m²）、回归 FAIL 集、S-DA-1 与 S-RS-1
积压、两份待判读盲读等。签发本版不构成任何未决对象销账。

## 使用方式

- Windows：双击 `start_webui.bat`；或命令行 `python web_ui.py`
  后在浏览器打开 Web UI（左侧 MapLibre 交互地图选幅、
  右侧选项与检查点描述表）。
- 依赖：`pip install -r requirements.txt`。
- **QE 标准帧**：图心落入 QE 配置 bbox 时自动套用钉扎配置——
  标准帧 **1100×860 m @ 1:4000、等高距 2 m**，HRDEM 钉扎基线、
  OSM 冻结快照 r7、阶段 H 全幅自动生效；如需绕过钉扎，
  按上文空字符串口径显式设置对应环境变量。
- 检查点为手动选择（可零点生成底图）；起点（三角）/终点
  （双圈）在手动模式下可选。
