# OrienteeringMap v6.70 发布说明（2026-12-21）

## 这是什么
混合候选整理版：把 2026-12-20 合并候选（Claude v6.69 engine 底座
＋ Finch 机制）整理成完整包，并纳入 2026-12-21 两处修复
（餐厅门口植被、矿坑花园 520）与图面版本号标注。

## 作者分工
- **Claude**：v6.69 engine 底座（自 v6.53  preserved 基线演进）。
- **Finch**：机制与核验——放松判级、文献判级门（literature_gate）、
  草坪切分/平滑、判级面让草坪、green_ground 地面证据收紧、
  道路融合修复、圆滑 A 小圆角（`--veg-smooth-mode corner`，默认
  仍 guarded）、裁定侧车接回、矿坑花园 520 优先、打包与验收。
- **GPT 版未混入**本包（GPT+三项为对照支线，未合并）。

## 本版关键机制
1. **侧车完整性守卫**：`datasets/` 裁定/身份侧车目录缺失登记
   `_MISSING_SIDECAR_DIRS`，入交付门 FAIL 并具名
   （`regression/test_sidecar_completeness.py`）。病灶：支线副本
   打包剥掉整套侧车，餐厅门口 U01 410 带＋门前 520 全丢而
   交付门仍 PASS_WITH_WARNING。
2. **交付门真判定**：道路融合 TopologyException 修复，
   PASS_WITH_WARNING/FAIL 入账不静默跳过
   （`regression/test_road_fusion_residual.py`）。
3. **无覆盖互斥差分守卫**：`ground_identity.final_exclusive_partition`
   残余重叠断言（`regression/test_no_cover_guard.py`）——
   正确基底不得被覆盖。
4. **矿坑花园 520 优先**：橄榄 520 是管理/禁入身份，认领顺序
   building>water>olive520>road>vegetation，判级绿不得切碎
   禁入花园，铺装平台不得吞花园；池塘/建筑仍切出
   （`regression/test_garden_520_priority.py`）。
5. **图面版本号**（Lijian 2026-12-21「以后出图要标明版本号」）：
   PNG/PDF 页脚 `Generator v6.70.`、.omap notes、赛道 XML
   creator、网页徽章/横幅/启动打印、VERSION 文件同源
   `version.py`（`regression/test_map_version_label.py`；
   2026-12-21 下午 OSM 署名核查抓到赛道 XML 硬编码旧版
   v6.35、.omap notes 缺 OSM 署名，已修并入守卫）。
6. **OSM 署名齐全**：PNG/PDF 页脚、.omap notes、网页瓦片
   attribution、README 数据表四处均标
   © OpenStreetMap contributors（ODbL）。

## 包完整性（接回被剥资产）
候选副本除侧车外还缺 config/qe（冻结 OSM r7＋地区配置）、
datasets/hrdem-baseline-qe、lidar m1/ppen npz、cov-ortho
grid/bed-cache 与说明、regression fixture，已按 v6.66 shipped
zip 口径接回。**不随包**：CoV 2022 正射 tif 6 张
（O16–O18/P16–P18，约 677 MB）；CoV 下载 403 时把本地 tif
放到 `datasets/cov-ortho-2022/geotiff/`；无 tif 时走随包
grid-cache＋Esri 瓦片并日志公告，不静默缺失。

## 已知差距（不藏）
- 520 少认约 28k m²（对成图口径）；
- 冠下草坪未认（405/406 仍有约六成压在成图草坪上）；
- 410 少判；
- 绿过涂约 1.4×；
- QE 单站验证，迁移（UBC/KEW/他处）未验；
- 放松判级为 Lijian 授权实验口径，pale-blue/provisional405
   standing 裁定未被本版改写为长期规则；
- 圆滑 A（corner）非默认，默认 guarded，CLI 显式指定。

## 验收
见随包外验收报告（解压 shipped zip、无 ORIMAP_* 环境变量：
编译、回归、UI 启动＋MapLibre canvas 截图、QE 同参生成
49.2421,-123.1124 1:4000 seed42，目检餐厅门口植被、
矿坑花园 520、图面 v6.70 页脚）。

## 正射离线回退（2026-12-21 下午补）
- 回退链：本地 CoV tif → 随包预计算身份格（grid-cache，1 m RGB，清单 SHA 校验＋帧覆盖匹配）→ Esri z19 → CoV 下载。全链失败交付门具名 FAIL（ortho identity layer absent），覆盖 <50% FAIL、<90% 警告。
- 根因：旧缓存签名含瓦片清单，无 tif 时随包格永不命中、身份层整层跳过（处理中丢失）。
- 新区域：`python tools/ortho_grid_pack.py <lat> <lon> <half_m>` 预计算身份格入清单，之后离线可用。身份格约 6 MB/帧，替代 677 MB tif 随包；署名见 grid-cache/MANIFEST.json（Open Government Licence - City of Vancouver）。
- CoV 官方 ArcGIS REST 2022 正射瓦片接入回退链（随包格之后、Esri 之前）：tiles.arcgis.com Orthophotos_2022，LOD11-21（z21=7.46cm/px），Export Tiles Allowed，署名 City of Vancouver / OGL-Vancouver；身份层 z19 取样。QE 实测 552/552 瓦片、覆盖 100%。长期缓存/商用派生许可待 City 书面确认，瓦片缓存不随包分发。

## provisional_405 进文献门（2026-12-21 晚补，浅蓝瓶颈）
- 病灶（处理中丢失）：判级链（cloud2022-qe-m1 在场时）输出互斥
  划分，forest 面与 veg_* 面不重叠，provisional_405 的「林地
  身份过半重叠」测试对链产面结构性失败；而文献判级门只收
  forest_unknown/green_ground，kind=forest 的候选从不进门、
  直转浅蓝（QE 406 面/62,261 m²）。M1 缺席的支线旧路径
  forest_unknown 直达文献门（落级 109,600 m²、未决 1.1%），
  随包路径文献门仅落 23,239 m²、未决 14.5%——差异不在
  正射/Esri 缺席，在两道门之间的 kind 丢失。
- 修复（通用机制）：文献门前以同一候选口径
  （`ground_identity._provisional405_scan`）把 provisional
  候选改标 forest_unknown 进门判级
  （`relabel_provisional405_for_gate`，标记
  PROV405_GATE_RELABEL_V670）；门落级带速度证据，残余照旧
  NC-1 浅蓝待勘。provisional405→浅蓝裁定与放松判级/文献门
  授权实验口径均不变。回归
  `regression/test_prov405_gate_relabel.py`。
- 同版本号 v6.70 重打包（未上传、未定新版号）；旧包校验码
  831ecbc3… 作废，以本包 SHA-256 为准。

## 2026-12-21 夜 provisional405 / fail-open 修正（PR #7 未合并未放行）
- 速度推断 405 不算已确认白：单列 `forest_provisional` provisional 账，
  图面浅蓝、交付门与报告同口径，已确认 405 只认林地身份过半重叠的
  `forest`；超适用域（AOA）/reject 块退浅蓝待勘，不再按速度落级。
- fail-open 修复：终局异常合成 FAIL，绘后重判不得把 FAIL 翻回 PASS。
- 侧车空目录与缺失同等入账 FAIL 并具名；同层（同认领组）面级重叠
  切除并断言，olive 入层间重叠清单，未知 kind 入门 FAIL。
- QE 同参数重跑：未决 14.0%、无身份 3.9%、provisional405 7.8%
  （已确认 405 = 0）、五账并集 18.45%。该跑交付门 FAIL 唯一原因是
  对账复算口径未同步新 kind（pending/provisional recount），已修并
  合成回归通过；修正后未再全图重跑，不得宣称 PASS。
