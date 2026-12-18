# OrienteeringMap v6.63 — Release Notes

**版本**：v6.63（2026-12-10）
**基线**：v6.62（md5 `b3c14c3443a66f474f83d6297da1a68d`，r2 final）
**范围**：Lijian 2026-12-10「663要把之前遗留的问题都解决，不要留遗漏」——比较驱动的缺陷全进本版；需他裁定的另列（见 RESIDUALS-v6.63.md「待他裁定」）。

## r3 回归修正（2026-12-10，验收 r3 后 Lijian 看图指出三处回归，就地修好）

- **根因（同一根因，三处同源）**：§2 的 `_is_oob` 新增 `man_made=reservoir_covered` 把有盖水库足迹涂 520 橄榄。有盖水库是地下构筑物，地面上没有实体、也不限制地面通行；其地面是山顶停车场／Nat Bailey 运动场／喷泉广场平台／草坪，各按自身身份落图。r3 实测水库足迹 520 增量 24,580 m²——山顶场 6,530 m²（100% 落在 Little Mountain 水库足迹内）、运动场 7,494 m²（100% 落在 Kersland 水库足迹内），连同平台铺装面与山顶植被一并埋掉：停车场分隔岛被橄榄盖住（分隔岛 501 面几何本身未变）、平台铺装面被盖住致使汇入的道路读作“不融合”（501/501.19/501.1 几何与 v6.62 一字不差）、410 损失的 83% 落在新增 520 足迹内。
- **修法（通用规则，非逐图补丁）**：`_is_oob` 删去 `man_made=reservoir_covered` 分支；`classify_area` 对水库无地面类别（返回 None），不产面，地面各要素照常落图。地面若真有围栏禁入，另由 `access=no` 或围栏判据处理，不由水库身份推定。变电站（`power=substation`，地上围栏设施）分支保留。§2 的 A1 枚举同步更正（见下）。
- **验收**：见下“验收”QE 一节（重出图＋重跑 `verify_engine.py`，三类缺陷清零、29/32 处置、无新增翻转）。

## 改动一览（7 项＋论坛 #6）

### 1. 居民区 B 方案＋520 橄榄（QE/UBC/KEW）
- **解冻**：居民区方法解冻，执行 B 方案（Lijian 2026-12-10「按照街区封橄榄，还有不可进入的地区」）。3 对正式配对支持 B（Grousewoods、King Edward West、Champlain Heights），门槛已达。
- **实现**（`generalisation.py:close_residential_blocks`，sprint 图种，`infer_sprint_residential` 之后调用）：
  - 种子＝现行全部 `"residential"` 面；街区＝图框减去公共道路中心线两侧 6.0 m 缓冲；公共地（park/water/marsh/campus/paved）从街区里切除。
  - 街区判住宅：种子重叠 ≥25% 街区面积，或（建筑 ≥8 栋且足迹占比 ≥8%）。
  - 区型分支（建筑几何判定，非地点分支）：足迹面积 ≥50% 为大足迹/长条（≥350 m²，或 ≥200 m² 且长宽比 ≥3.0）→联排/公寓型，**不涂橄榄**，保持单栋楼＋开敞底色；联排街区仍进冠层掩膜与判级链让位（花园冠层不得生成通行等级面）。
  - 未被新街区覆盖的旧种子面进 `_res_ctx`；街区面 <100 m² 或街区 <500 m² 跳过。`areas` 与 `area_meta` 同步重建（G1）。失败时警告并回落 v6.33 A 方案，不中断生成。
  - 门值均为 v6.63 暂定值，待 QE/UBC/KEW 三处验收后校准（见 RESIDUALS）。
- **通用性**：一条通用规则、一个处理入口，QE/UBC/KEW 同法；UBC 学生公寓须出开放底色、KEW/Champlain 独栋街区须出橄榄整块——同一分类器、不同几何、不同结果，不按地点分叉。

### 2. 永久禁入地改 520 橄榄（QE/UBC/KEW）
- **规则**：永久禁入地一律画 520 橄榄，不画实心紫；紫色 709 交叉影线只留临时比赛禁入区（spec-digest §4 errata 7）。
- **实现**：
  - `_is_oob` 新增 `power=substation`（UBC 北校区变电站，带围栏设施）。有盖水库（`man_made=reservoir_covered`）v6.63 初版亦曾纳入，验收 r3 证实为回归（地下构筑物无地面禁入，足迹涂 520 埋掉停车场／运动场／广场平台），已于本版 r3 回归修正中删去（见上“r3 回归修正”）。
  - 渲染端 sprint/forest 同改橄榄实填 `#9BB906`＋黑边（旧 sprint 实心紫 `#A659C0` 与 forest 紫竖纹退出）；居民区 sprint 细边由紫改黑。
  - OMAP `OOB_CODES` forest 改 `["520","709"]` 与 sprint 同链。
  - 520 面内不留灰楼：完全落入禁区的建筑不画；骑跨边界的建筑从禁区面里切出（边界绕楼走，不切穿建筑）。
  - 施工地是临时状态，按底层地面落图、不画禁入符号（v6.39 口径不变）；`access=private` 是权属非禁入，照常画＋列实勘候选（v6.28 口径不变）。
- **UBC 封闭地点枚举**（帧 49.2628,-123.2507，OSM 5,057 要素）：明确改橄榄 2 处——Totem Field（way 36865815，farmland＋access=no）、北校区变电站（way 37625884，barrier=fence＋power=substation）；其余 access=no 道路/小径、停车场、施工地、私人地、公园等按各自口径处理（详见 RESIDUALS-v6.63.md UBC 清单）。
- **QE 封闭地点枚举**（验收帧）：明确改橄榄 1 处（组）——A2 帧缘住宅街区（B 方案闭合）；A1 Little Mountain 有盖水库（way 1220393090）与 Kersland 有盖水库（way 923938983）**不涂橄榄**——地下构筑物，地面分别为山顶停车场／广场与 Nat Bailey 运动场，各按地面身份落图（r3 回归修正）；保持橄榄 5 处（组，B1–B4 共 131 面/约 8,929.1 m²＋B5 对账项）；保持原样 9 处（组，含 U01 410 与停车场分隔带两条红线）；候选 12 处（组）；帧内无对象 2 项（施工地、农田/军事用地）。详见 `v663-work/qe-closed-enumeration.md`。
- **红线不动**：(1) U01 餐厅门口带仍是 410（2026-11-26 确认保持不变），不许翻橄榄；(2) 停车场内部分隔带仍是铺装平面，不填绿、不画 520。

### 3. 沼泽过大修正
- `classify_area`：`natural=wetland` 不再一律判 marsh。植被型湿地（`wetland=bog/fen/swamp/mangrove`）→`veg_slow`（406，身份优先默认，判级链有低带数据时再精化）；开敞型（`marsh/reedbed/saltmarsh/tidalflat`）与未分型→marsh（原行为保留）。
- 依据：KEW 成品图把 Camosun Bog 画成 406 绿面＋白空地，不是沼泽格网；OSM 标签本身即植被湿地证据。

### 4. 平地等高线“面条”收紧
- `generalise_contours` 新增可选参数 `built_union`（建成区并集：建筑＋铺装＋居民区面）：线段内 ≥50% 采样顶点落在建成区内时，DP 容差下限提至 `CONTOUR_BUILT_TOL_MM=1.0 mm` 纸面（约 5 m @1:5000），偏差上限随容差联动放大。只增不减（非建成区容差不动），只动建成区内线段。
- 根因：平地（等高线间距大）时 `_smult≈1`、容差 stays 0.10 mm，HRDEM 1 m 噪声的开敞波浪线全数保留；建成区内 DTM 微起伏是建筑/路冠/垫层，不是地形。
- 180 m² 小闭合圈门槛不动（已是通用地面面积规则）。

### 5. 计曲（index contour）核查——已验证，无需修
- 代码正确（`_idx = round(level/interval) % 5 == 0`，sprint 101/102 线宽 0.21/0.30）。从 v6.62 QE `.omap` 线对象实测：101（常规等高线）占等高线总长 81.4%，102（计曲线）占 18.6%，接近每 5 条加粗的理论值 20%；103 形态线亦存在。此前 JPEG 裁图“线宽似无差别”是 JPEG 压缩误读。本项无代码改动。

### 6. 黄三角 401 碎片与 KEW 马赛克绿格——终局收尾统一
- **根因（KEW 诊断钉死，同一根因）**：收尾工序排在产面工序之前，碎面生出来之后再也没有收尾工序管它们。
  - `refine_veg_finish` 是全管线唯一归簇/撤碎工序，但它跑在判级链之前；日志无“收官修饰”行，P2→P3 areas 完全相同——全程零作用。
  - 正射身份覆盖 P3→P3b 落 739 面（裁切既有面 124,089 m²），`canopy_draw` 的 veg_walk 由 179 条涨到 803 条（453 条 <40 m²）；判级链 P3b→P4 落 3230 面（forest 282、veg_slow 768、veg_walk 630、veg_fight 1183 条，条目数＝部件数，MultiPolygon 整包假说已证伪），其中 954 条 <40 m²。P4→P5 基本不动，碎面原样进绘图。
  - 可见的 408 绿主要来自 `canopy_draw`（P5 时 804,141 m²，areas 的 veg_walk 仅 29,750 m²），而 refine 只接 areas、不接 canopy_draw；终局自然化 r114-B 也在判级链之前，只动 11 面。
  - 黄三角：organise 的 OSM open 四边形（全是矩形，如 landuse=grass 181×14 m）被正射身份覆盖差分切割后的残片（实测 142.5/76.2/51.5 m²，角锐边直）；判级链不产 401（台账 lawn401 0），backfill 与身份层草坪碎片两假说已排除。
- **修法**（`generalisation.py:final_finish`，`orienteering_map.py` 在 draw_map 之前调用）：
  - 收尾统一成一道终局工序，放在绘图之前、全部产面步骤之后（判级链、backfill、clip 救援、campus 过滤之后），一次过处理 areas 与 canopy_draw 两张表：① refine 归簇/撤碎（同门值），② 边界平滑（smooth_raster_veg_faces），③ 黄三角残片吸收（贴边残片归入邻植被，孤立小残片按 401 最小面积撤除，401 最小面积由比例尺换算，0.5 mm² 纸面 × scale²，1:5000 约 12.5 m²）。
  - 同一套门值（归簇 150 m²/6 m、撤碎按符号分层 410→5、408→8、406→16），不按地点分叉；黄三角不单列“三角”规则。任一子步失败只跳过该子步、不中断生成。
  - 第一遍收官（19993 行）保留，判级链输入面的基线口径不动。
  - 诚实边界：诊断跑里判级链的正射身份初始化失败（CoV 瓦片 403、链内 Esri 不可用），等级构成与用户机上的跑不同（本轮 410 偏大），但管线顺序结论不受影响——修法不依赖等级构成。
- **QE 基线影响**：收官将首次处理到判级链落的面，QE 验收必须重跑实测（见下“验收”），不能凭空说不动；有意改动单列改前改后数。

### 7. 分段计时
- 引擎主流程加每阶段墙钟计时（`_mark`）：osm_fetch、organize、canopy、contours、grading_chain、draw_map、omap_export、total；写 `{base}-timing.json` 并在日志末打印一行阶段汇总。只计时，不改行为。

### 8. GRX identity-renames 同步
- 根 36 条、包 17 条。新增 19 条 GRX-001…GRX-019（`match_kind: garden` → `ruled_kind: garden_unconfirmed`），即花园复核 55 面中 19 面“冲突”（正射＋LAS 双源否定 garden 身份）的裁定。
- 自验收：`_identity_renames` 加载 36/36、skipped=0；19 条 GRX 几何有效、质心均在 QE 帧内；参照总面积 508.1 m² vs 复核冲突 511.8 m²（0.7% 差，参照几何与量测面略差，允许）。
- 同步后包内文件为 36 条。注意：v6.62 未决表已有 garden_unconfirmed 14 面/2,018.2 m²（来自 GEX 条目），与 GRX 的 19 面/511.8 m² 是不同集合；同步后未决数将增加（见 QE 验收改前改后数），属有意改动。

### 9. 论坛候选 #6——520 面要有黑边线
- **依据**：ISSprOM 2019-2 明文 520 面始终由 ≥0.1 mm 黑边线 delineate；v6.62 只读核查证实缺口真实：garden 类全无黑边，flowerbed/planting_bed/bed_lav 的黑边受 `_bed_edge` 条件抑制（<250 m² 且贴硬边时省掉）。
- **执行口径**（Lijian 2026-12-10「其他都做」，按研究组倾向）：保留 `_bed_edge` 例外不动，只给 garden 类补黑边。
- **实现**：
  - 绘制通道：garden 类（整园外轮廓）补无条件黑边 0.1 mm（zorder 1.01，压在填充之上）；`_bed_edge` 逻辑与 flowerbed/planting_bed/bed_lav 的条件黑边一字不动。
  - OMAP 通道：garden 面同步输出 520.1 边界线对象（符号集的 520.1 即该边界线，面符号 520 本身无边；四档符号集 sprint/forest × 4000/5000/10000/15000 均已验证 520.1 解析为 type 2 线符号）。
- **通用规则、统一处理，不写特例。**

## 验收（从解压后的交付 zip，待填）

- **QE 全图验收**（`verify_engine.py`，基线 `checklist-v6.62r2.json`：21/33 PASS＋3 记录，零翻转；有意改动单列改前改后数）：待填。
- **UBC 重跑**（49.2628,-123.2507）：待填（核对 Totem Field 变橄榄、变电站变橄榄、校园仍白底路网清晰、学生公寓开放底色、施工地白底、公交环路铺装）。
- **KEW 一帧**（49.2530,-123.1972）：待填（核对居民区变橄榄、bog 变 406 绿面＋白空地、马赛克减少、黄三角吸收、平地等高线收紧）。
- **像素差**：QE PNG 与 v6.62r2 phase4 的像素差实测，待填（终局收尾首次处理判级链面，必有变化；变化须有据、可解释）。

## 文件变更（vs v6.62）

- `orienteering_map.py`：B 调用、OOB 橄榄渲染、禁区/建筑关系、湿地分类、等高线建成区容差、终局收尾调用、分段计时、garden 黑边、`_is_oob` 新增 `power=substation` 一类（`man_made=reservoir_covered` 初版纳入、r3 回归修正已删去，见上）。
- `generalisation.py`：新增 `close_residential_blocks`、`absorb_tiny_open_fragments`（改写）、`final_finish`；`generalise_contours` 加 `built_union` 参数与建成区容差。
- `omap_export.py`：`OOB_CODES` forest 改 `["520","709"]`；garden 面同步输出 520.1 边界线。
- `web_ui.py`：版本标记 6 处 → v6.63，横幅更新。
- `datasets/identity-renames/queen-elizabeth-park.json`：17 条 → 36 条（GRX 同步）。
- `reference/residential-method.md`：追加「解冻与 B 落代码」节。
- `reference/spec-correspondence.md`：520 行追加 v6.63 补充裁定（永久/临时分层、居民区 B、#6 黑边、520 面内建筑）。
- 新增：`RELEASE-NOTES-v6.63.md`、`RESIDUALS-v6.63.md`。

## 根与包一致性

- 根与包保持字节一致，**唯一例外**是根 `orienteering_map.py` 里约 280 行增量带通道代码（146/004 增量带通道，v6.64 材料，实施等 v6.63 发版）——v6.63 从 v6.62 包树构建，不从根构建，该通道不随本版发货。根与包 diff 除该 8 段 band 代码外无任何差异（已验证）。
- v6.62 包树已从交付 zip 恢复为 pristine（17 条 renames），v6.63 构建源为 `OrienteeringMap-v6.63/`。

## 使用

解压后双击 `start_webui.bat`，与 v6.62 相同。scipy/laspy 依赖门禁（v6.61）不变。
