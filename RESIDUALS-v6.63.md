# OrienteeringMap v6.63 — Residuals / 未决清单

**版本**：v6.63（2026-12-10）
**对应**：RELEASE-NOTES-v6.63.md

## 一、QE 验收基线与有意改动（改前改后数，待验收填）

- 基线（v6.62r2，`checklist-v6.62r2.json`）：21/33 PASS＋3 记录，零翻转；520 对象 131 个；U01 守卫 291/291；未决 garden_unconfirmed 14 面/2,018.2 m²；未决总计 263 面/6,825.0 m²。
- 有意改动（验收后填实测数）：
  - GRX 同步：未决 garden_unconfirmed 增加约 19 面/约 508 m²（GRX 参照总面积 508.1 m²）；520 橄榄面积减少约同量（19 面不再画 garden/520）。
  - QE A1 有盖水库**不改橄榄**（r3 回归修正）：Little Mountain 与 Kersland 两有盖水库均为地下构筑物，地面是停车场／运动场／广场，各按地面身份落图；v6.63 初版涂 520 已撤回。
  - QE A2 帧缘住宅街区 B 闭合：520 增加（街区面积，待验收实测；现行仅 1 面 721.0 m²）。
  - 终局收尾首次处理判级链面：QE 植被面数/面积、像素差必有变化，待验收实测并解释（变化须有据）。
  - 花园 520 黑边（#6）：QE 花园面描黑边，像素差计入；OMAP 增加 520.1 线对象（数，待验收实测）。
- 红线（验收必查）：U01 仍 410（守卫 291/291 不动）；停车场内部分隔带仍铺装平面（不填绿、不画 520）；21/33 基线除有意改动外零翻转。

## 二、UBC 封闭地点枚举（帧 49.2628,-123.2507，OSM 5,057 要素）

来源：v6.62 UBC 验收跑保存的 OSM 转储 `v662-work/verify-v662r2/ubc-out/orienteering-49-2628---123-2507-s42-osm.json`（4,207 ways、831 nodes、19 relations）。 live Overpass 查询不可用（本机 IP 被 `overpass-api.de` 永久封禁，见第七节），故以该转储为准。

| # | 地点（OSM） | 标签 | 现行画法（v6.62） | v6.63 改后画法 |
|---|---|---|---|---|
| 1 | Totem Field Research Station（way 36865815） | landuse=farmland＋access=no | 实心紫 #A659C0（错） | **520 橄榄**（`_is_oob` 既有分支，渲染改橄榄） |
| 2 | UBC North Campus Substation（way 37625884） | barrier=fence＋power=substation＋operator=BC Hydro，闭合 7 节点 | 围栏线，内部无面（画成底下地面） | **520 橄榄**（新增通用规则：闭合 barrier=fence/wall＋power=substation →永久禁入面；围栏线本身被 520 边界取代，见第六节） |
| 3 | 应急/服务道路（way 58610798、619010293、724661088、911707336、952531497、1012312345 等） | highway=service＋access=no（部分 foot/bicycle=yes、motor_vehicle=designated、emergency_access） | 道路（铺装/路带） | **不变**：道路不是面，禁入针对车辆；行人可通行处照常画路 |
| 4 | UBC Exchange 公交环路（way 517643071、684296428 等多条） | highway=service＋bus=designated＋access=no | 铺装路带 | **不变**：公交环路是路，不是禁入面 |
| 5 | 步道（way 1382739258/59/60/63 等） | highway=footway/path＋access=no（其一为闭合 5 节点环） | 小径线 | **不变**：路径不是面；闭合环仍是路径 |
| 6 | 停车场（way 685528602） | amenity=parking＋parking=surface＋access=no | 铺装停车场 | **不变**：停车场禁入针对车辆，地面仍画铺装；行人可横穿停车场 |
| 7 | 施工地（way 737401699、1309458279 Saint John's College、1414170846 Sauder Power House、1414170847 Jack Bell Building Renewal、1537359319 The Edge、1395853157） | landuse=construction | 施工面（紫斜纹，按 v6.39 §五） | **不变**：施工是临时状态，按底层地面落图、不画禁入符号。**注意**：枚举时曾记为“白底＋实勘注”，与代码的紫斜纹渲染有出入，待 UBC 重跑 PNG 核实（见第六节） |
| 8 | 私人地（way 61433941 Place Vanier 等多处，含 private 停车场、私人游泳池、Bookstore Staff Meditation Garden） | access=private（＋landuse=residential/leisure 等） | 照常画（v6.28）＋列实勘候选 | **不变**：private 是权属非禁入，不画橄榄 |
| 9 | 学生公寓（Acadia Park 98825946、Place Vanier 61433941＋relation 1416615、Totem Park relation 1416616、Thunderbird 1418094、Hawthorn 1418110、Winslow 700745455、Marine Drive 724598785、Orchard 800010198、Westchester 801996365、Greenwood 988925780、Somerset 744438502、Fairview relation 19072978、Walter Gage 619029223 等） | landuse=residential（多为公寓式） | 白底＋逐栋灰楼（B 之前） | **B 方案联排/公寓分支**：保持单栋楼＋开敞底色，**不涂橄榄**（建筑几何判定，非地点特例） |
| 10 | 潮汐滩（way 1125503386/87、relation 7917229） | natural=wetland＋wetland=tidalflat | marsh | **不变**：开敞潮汐泥滩，仍是 marsh（v6.63 湿地规则：tidalflat 属开敞型） |
| 11 | 公园（Rose Garden 36810502、Totem Park 36834542、Rhododendron Wood 36865812、Jim Taylor Park 48238924 等） | leisure=park | 公园/草坪 | **不变**：公共开敞地 |
| 12 | UBC 植物园（relation 6484960） | leisure=garden＋access=customers | garden（520） | **不变**：售票花园，仍按 garden/520（身份确认的栽植面） |
| 13 | Nitobe 纪念花园（relation 1416614） | leisure=park＋access=customers＋barrier=wall | park/garden | **不变**：围墙售票花园，仍按 park/garden；赛事临时禁入才走 709，不改底图 520 |
| — | 军事用地 | — | 帧内无 | 无对象 |
| — | 高尔夫 | — | 帧内无 | 无对象（golf OOB 分支本帧未测试） |

## 三、QE 封闭地点枚举（验收帧，详见 `v663-work/qe-closed-enumeration.md`）

- **改橄榄 1 处（组）**：A2 帧缘住宅街区 B 方案闭合（现行仅 1 面 520 碎片 721.0 m²，其余画成绿＋逐栋房）。A1 Little Mountain 有盖水库（`man_made=reservoir_covered`，way 1220393090）与 Kersland 有盖水库（way 923938983）**不涂橄榄**——地下构筑物，地面分别为山顶停车场／广场与 Nat Bailey 运动场，各按地面身份落图（v6.63 初版曾涂 520，验收 r3 证实为回归，已撤回；r3 实测两水库足迹 520 增量 24,580 m²，其中山顶场 6,530 m²、运动场 7,494 m² 均为水库面本身）。
- **保持橄榄 5 处（组）**：B1–B4 共 131 面/约 8,929.1 m²＋B5 对账项（olive-205 对账，见第五节）。
- **保持原样 9 处（组，含红线 2 处）**：U01 餐厅带 410、停车场内部分隔带铺装平面，以及其余 7 处。
- **候选 11 处（组）**：Nat Bailey Stadium、Riley Park 社区花园＋东围栏、General Wolfe 小学（可能在帧外）、Pitch & Putt、草坪滚球俱乐部、三组围栏（北/中南/南缘）、东南服务路。判不定的列候选，不猜，等用户或实勘确认。Kersland 水库已定案不涂橄榄（见上，不再列候选）。
- **帧内无对象 2 项**：施工地、农田/军事用地。
- **已核**：v6.62 输出 709 对象＝0，无实心紫/紫交叉影线残留；`parking_island` 13 对象全为 501。
- **局限**：冻结 OSM 为标签摘录（2,438 ways，仅 13 条有可解析坐标），未造无几何的命名地物坐标；地图坐标以 Little Mountain 峰校准，约 10–20 m 精度。

## 四、顺延下一批 v6.64（不丢，实施等 v6.63 发版）

- S-DA-1 129 段（656 m）面界积压，按段重提（SOP）。
- 146/004 增量带通道（根 `orienteering_map.py` 已有约 280 行 band 代码，**不随 v6.63 发货**）。
- 366 重建（生产母面）。
- 建筑通道批（T02/T03/T06 屋顶 522 轮廓重定位，CoV 足迹 6626608/6626612/6599195；522 vs 521 符号问题；T02 身份拆分）。
- 花园 55 张未核身份（剩余 35 面/728.3 m²：Bloedel 13、Rose Garden 15、Quarry 7；19 面冲突已由 GRX 同步入未决，见 RELEASE-NOTES §8）。
- GEX 参照改按管线几何重建。

## 五、待他裁定（不许擅自执行，另列清单）

- 盲读：H（`pair/for-lijian/` 1–3 窗）与 edge-pilot（`pair-edge/` win1＋win2）裁决；裁决后才开封 sealed 文件。
- 裁定堆：478 格无证据 405、olive-205（B5 对账：裁定集 205 面 vs 输出 131 对象，差 74 面需引擎台账对账；M4“橄榄面／709 混用”裁定项同源，输出侧已无 709）、item-09、195 处置——按 GPT 建议执行，v6.64 材料。
- 露台内路（花园 17 条内部路在 520 面上保留通道还是留白）。
- 断崖面画法（410 vs 所属对象身份色）。
- 论坛候选 #6（已执行，见 RELEASE-NOTES §9；其余 #22–#24 与旧 #6 之外的候选仍待他选）。
- laz2omap A1–A5。
- Phase 5 选址（已定 Pacific Spirit Park 西部，待他最终确认实施）。
- 编辑器蝴蝶（v1.31 已交付，蝴蝶圈修好；Claude 审 v6.63 待他定）。
- GPT/Claude 审计后续（R-01 发布方式、workflow 修订 2、对照表 v1.1、地图质量批）。
- Claude 第二批文件补送与书面意见（Markdown＋Issue #5 草稿待他复核）。

## 六、已知未决与诚实边界

1. **B 门值暂定**：`close_residential_blocks` 的 10 个门值均为 v6.63 暂定值（见 RELEASE-NOTES §1），待 QE/UBC/KEW 三处验收后校准；若某处街区误判（独栋涂漏或联排误涂），以验收实测为准调门值，不加地点分支。
2. **变电站围栏线被 520 边界取代**：`_is_oob` 的 `power=substation` 分支在围栏线处理之前触发，围栏线本身被 520 边界取代（不再单独画围栏线）。通用规则如此（闭合围栏设施即禁入面），记录在案；若用户要求围栏线与 520 边界并存，另议。
3. **施工地渲染出入**：代码按 v6.39 §五把施工地画成紫斜纹，UBC 枚举时曾记为“白底＋实勘注”；待 UBC 重跑 PNG 核实施工地实际渲染，以 PNG 为准。
4. **GRX 0.1 m² 条目**：19 条 GRX 中最小参照面积 0.1 m²（极小面）；加载有效、质心在帧内，但匹配时需重叠 ≥0.85×min 面——QE 验收时核对实际命中数，若该条未命中，属参照过小、登记在案，不静默补画。
5. **终局收尾的 QE 基线影响**：收官首次处理判级链面，QE 像素差与植被面数/面积必有变化；验收须实测并解释，变化须有据。第一遍收官（19993 行）保留；终局收尾任一子步失败只跳过该子步、不中断生成（日志有“⚠ 终局收尾跳过”则需复查）。
6. **诊断跑的等级构成差异**：KEW 诊断跑里判级链的正射身份初始化失败（CoV 瓦片 403、链内 Esri 不可用），等级构成与用户机上的跑不同（本轮 410 偏大）；管线顺序结论不受影响，修法不依赖等级构成。验收时等级构成以各机实测为准，不与诊断跑的等级数直接比对。
7. **等高线建成区容差**：`CONTOUR_BUILT_TOL_MM=1.0 mm` 为 v6.63 暂定值；QE 为公园、建成区小，QE 验收等高线项应不翻转（若翻转，说明容差误伤非建成区，需复查 `built_union` 的构成）。
8. **OMAP 520.1 边界线**：garden 面同步输出 520.1 线对象；OMAP 验收时核对 520.1 对象数与 garden 面数一致。住宅/禁区（oob）的 520.1 暂不输出（#6 口径只补 garden），属已知缺口，待后续统一。
9. **QE 候选 12 处未决**：见第三节，判不定的仍列候选，不猜。

## 七、Overpass 封禁风险（2026-12-10 实测）

- 本机 IP 被 `overpass-api.de` 永久封禁（`{"error": "Your queries are permanently banned from overpass-api.de..."}`）；`overpass.kumi.systems` 镜像返回空/非 JSON。引擎无备用镜像。
- KEW 诊断跑曾遇 Overpass HTTP 502 后重试成功（4,604 要素），故实时抓取有时能通，但封禁是未来实时跑的真实风险。验收跑若遇 OSM 抓取失败，优先用已保存的转储（UBC：`v662-work/verify-v662r2/ubc-out/*-osm.json`；QE：冻结 `frozen-osm-r7.json`），不要悄悄换未批准的端点。

## 八、v6.63 未动项（明确不在本版）

- 马赛克/黄三角的判级链 QE 锚定（Phase 5 迁移范围）。
- 146/004 增量带通道（根代码已备，v6.64）。
- 盲读、裁定堆、露台内路、断崖面画法、论坛 #22–#24、laz2omap、Phase 5、编辑器蝴蝶、GPT/Claude 审计后续（见第五节）。
