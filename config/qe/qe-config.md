# 地区配置册 · 实例 1：Queen Elizabeth Park（QE）

> **实例编号**：1（首个地区配置实例）。
> **适用总纲**：`mapping-workflow.md` 总纲 **v1.0 正式签发（2026-12-03，phase4 批总验收后落笔）**。签发主体与 GPT 独立复核状态以总纲文件头为准（2026-12-04 v1.0 修订 1 修订）。
> **建立日期**：2026-12-03（phase4 批戊）。
> **场地**：温哥华 Queen Elizabeth Park，城市公园短距离场地，ISSprOM 1:4000。
> 本册只登记 QE 的数据源、校准值、本地先验、侧车通道与未决指针；通用方法与判据在总纲通用流程层，本册不复制。**本册完成不构成任何未决对象的销账**（§6 总则）。

---

## §1 数据源、版本与坐标帧登记

| 源 | 版本/批次 | 规格与用途 | 钉扎/备注 |
|---|---|---|---|
| HRDEM 高程骨架 | 基线 `qe-hrdem-baseline-v1`（`datasets/hrdem-baseline-qe/manifest.json`，status=locked-ready，2026-11-30 录制） | 联邦 HRDEM 镶嵌 1 m：collection `hrdem-mosaic-1m`、item `2_3-mosaic-1m`（datetime 2023-08-13，EPSG:3979），DTM/DSM 双资产（href 见 manifest；manifest SHA-256 `537a393c123558a972bd633b203119828663184f309aa337cd7eb89213ac2072`，据补充清单 binds 字段） | 补充清单 `manifest-supplement-v1.json`（2026-12-01）；锁定模式下漂移即硬停；本地消费栅格 dtm.tif/dsm.tif/consumed-grids.npz 同目录 |
| 磁偏角 | 钉扎值 **15.341405523385944°** | WMM2025（引擎 `declination.py` 离线球谐合成，12 阶），基线录制日 2026-11-30 有效值；图心 49.24211, −123.11240 | 相邻日期 WMM 值不同（补充清单实测注记），锁定回放必须用钉版值、不得按运行日期现算；冲突容差 1e-9° 为停机门（constants-scan G3） |
| CoV 正射（市政） | 2022 期 | 原生 0.075 m/px（`datasets/cov-ortho-2022/`，瓦片 G14–P18 等 12 个 zip＋geotiff/）；平面接触边与身份判读第一见证 | 生产主源之一 |
| CoV LAS 点云 | 2022 期 | ≈49 点/m²；高差签名（台阶/坎/路牙横断）主源 | 注：车辆已滤入地面类（影子门第三查已知漏检方向，总纲 QE 配置节已记） |
| CoV 建筑足迹 | **2015** 期（`datasets/cov-buildings-2015/qe-buildings-2015.geojson`，2,001 要素，2026-12-03 实查） | 建筑轮廓源几何（如台地 T03/T06 以脚印 6626612/6599195 为基） | **年代源、非现状真值**：2015 后变化须以正射/LAS/实勘复核，不得以缺失自动判消失 |
| Esri 正射 | 在役期（World Imagery） | 旁证源：跨日期色度比对（影子门第三查）、在场可证 | 只作见证，不作定位源（SOP 五条件口径） |
| OSM | 生产用冻结快照 `frozen-osm-r7.json`（LAND 目录，3,296 要素） | 矢量底料（路网、身份标签） | 引擎常态为实时拉取（治理附则 G-2 现取现用）；生产代以 env `ORIMAP_OSM_SNAPSHOT` 指向冻结快照钉扎（r7 批起实现，见 `landing-report-r7-gpt-abc.md`）；final-phase123 代引擎转储 `-osm.json` 与 frozen-osm-r7 逐一同 id 已核（phase4 批甲乙普查注记） |
| CoV 公共树清单 | 市政开放数据在役版；随包缓存快照登记见下注行（发布后补强批·丁，2026-12-04） | 单树旁证：单接口一帧 3,671 棵实测树位（2026-11-19 接入记录） | 只作旁证，不单独定身份；缓存套用须过三守卫（登记＋SHA-256＋适用范围，引擎 `cov_data.py` 读缓存前校验，登记册＝随包 `cache-manifest.json` 与本行同值），未登记/哈希不符/范围不匹配一律明示拒用、不静默套用 |
| └ 随包快照 ① | `.cov-cache/trees-49.24--123.11-7.json`（384,976 B，**5,207 条**） | SHA-256 `c744d5721bfd08b6fb22d2d6300b83f199838c28c527eb4c549de8b9c8921428`；格式＝JSON 数组 `[lat, lon, height_m, diameter_cm, common_name]`（已剔 PLANTING 空植位/无坐标） | 来源＝CoV 开放数据 Public trees（`opendata.vancouver.ca` public-trees API）；适用范围＝温哥华 QE，帧心 49.24, −123.11（0.01° 格）、半径档 7（700–800 m），记录实测框 lat 49.235307–49.248854、lon −123.122734–−123.102138；日期见下总注 |
| └ 随包快照 ② | `.cov-cache/trees-49.24--123.11-3.json`（121,450 B，**1,655 条**） | SHA-256 `4acdcee72df2322fc1d22f3e13553f9e146ea63fc4adad41bcd744d8ea4f3eee`；格式同上 | 来源同上；适用范围＝温哥华 QE，帧心 49.24, −123.11（0.01° 格）、半径档 3（300–400 m），记录实测框 lat 49.239020–49.244917、lon −123.115489–−123.106717；日期见下总注 |
| └ 快照日期总注 | 两份快照**文件内无日期字段**（每条仅五元组），登记日期＝**v6.57 打包时点 2026-12-03** | 旁证：RELEASE-NOTES-v6.57 记两份为「2026-11 抓取」；工作区根 `.cov-cache` 原件 mtime 分别为 2026-11-19 16:29 UTC（档 7）与 2026-11-28 03:58 UTC（档 3），且与随包件 SHA-256 逐一一致 | 快照更新（过期刷新）后哈希必不符，须重新登记（本行＋`cache-manifest.json` 同步）才可套用 |

**三帧纪律**（2026-11-29 定，量测落笔前必先明示帧）：

- **stage 帧**（真值帧，LAS/侧车坐标）：原点 UTM10N (491847.85, 5454331.47)。
- **proj 帧**（引擎帧）：≈ stage ＋ (29.1, −44.7)。
- **sheet 帧**（成品图/PNG 帧）：proj 绕原点旋转 **+15.35°**。

三帧同名异位；任何从成图/PNG 读出的量必须先变换回目标帧才许写入侧车或 organize 代码（r15 混帧作废 9 段/249.8 m 的教训）。

---

## §2 QE 校准值登记

全量来源：`phase4-work/constants-scan.md`（丁②全仓扫描，119 条：N14/G23/P8/L58/P-L15/N-P1）。本节正文收 **L 与 P/L 两类共 73 条**精简版（名/值/来源/范围/现存放位置）；语义、备注与 N/G/P 类条目查 constants-scan.md 全表。

### §2.1 已下沉六值（自通用层迁入，先行登记于总纲第二部分 QE 配置节）

| 值 | 出处 |
|---|---|
| 6 m 林分界（maxh ≥6.0 m 定林地外轮廓） | Lijian 2026-11-25 定；constants-scan D3 |
| 高度带划分 0.3–2 m（低带）／2–6 m（中带）／>6 m（冠层） | Lijian 2026-11-25 定案；constants-scan D4/E1 |
| 3×5 m 判读窗（东西 3×南北 5，顺等高线） | Lijian 2026-11-25 定、15:50 确认；constants-scan D8 |
| Hausdorff 守关 2.5 m（QE 常规参数，非合法性上限） | constants-scan A5；轮廓 SOP §5.6 双层守关 |
| 缝回填门槛 3 m²（分量 ≥3 m²） | constants-scan G7 |
| 回归清单 32 项＋2 记录（基线 20/32） | constants-scan K2；本册 §5（phase4 批起 33 项＋交付守卫记录项） |

### §2.2 L / P-L 类全表（精简版，73 条）

| 编号 | 常数名 | 现行值 | 来源 | 适用范围 | 现存放位置 |
|---|---|---|---|---|---|
| A1 | 面裁决质心匹配窗 | ≤2.0 m | L | 指定地区 QE | orienteering_map.py §3b 候选收集 `_d <= 2.0` |
| A2 | tie 窗 | 最佳距 +0.25 m | L | 指定地区 QE | orienteering_map.py §3b `_rivals = [... _d <= _bd + 0.25]` |
| A5 | Hausdorff 守关 | ≤2.5 m | P/L | 指定地区 QE | orienteering_map.py §3b `_haus > 2.5` 拒落 |
| B1 | 规整调用容差 tol | 0.45 m | L | 指定地区 QE | orienteering_map.py §4 调用 `regularise_polygon(_p, tol=0.45, haus_max=1.0)` |
| B2 | 规整 Hausdorff 上限 haus_max | 1.0 m | L | 指定地区 QE | 同 B1 |
| C1 | 第三查色度距离门 T_D | 3.5 | L | 指定地区 QE | sg_chk3.py `T_D = float(_cal.get("T_D") or 3.5)` |
| C2 | 第三查共同网格 | 0.15 m | L | 指定数据条件（CoV 2022＋Esri 双期正射） | sg_chk3.py `RES = 0.15` |
| C3 | 第三查邻近门 DIST_M | 1.6 m | L | 指定地区 QE | sg_chk3.py `DIST_M = 1.6` |
| C7 | CoV 独有归属门 COV_DEV_MIN | ≥4.0 | L | 指定地区 QE | sg_chk3.py `COV_DEV_MIN` |
| C8 | Esri 缺席门 ESR_DEV_MAX | ≤2.0 | L | 指定地区 QE | sg_chk3.py `ESR_DEV_MAX` |
| C9 | 影子否决·中性比上限 | 0.95 | L | 指定地区 QE | sg_chk3.py `SHADOW_RATIO_MAX` |
| C10 | 影子否决·通道展布上限 | 1.30 | L | 指定地区 QE | sg_chk3.py `SHADOW_SPREAD_MAX` |
| C11 | 铺装 ExG 门 | ≤20.0 | L | 指定地区 QE | sg_chk3.py `EXG_MAX` |
| C15 | 偏差激发门 EXC_MIN | 0.50 m | L | 指定地区 QE | sg_gate.py `EXC_MIN = 0.50` |
| C16 | 上下文拟合门 PAT_RMS | 0.35 m | L | 指定地区 QE | sg_gate.py `PAT_RMS = 0.35` |
| C17 | 激发相对门 | exc > 2.0×ctx_p85 且 > ctx_p85 + 0.35 | L | 指定地区 QE | sg_wire.py L383 |
| C18 | 光谱检验 rho 带 | [0.55, 0.95]（冻结值；代码回退 [0.45, 0.93]） | L | 指定地区 QE | sg_checks.py `spectral_test` 读 spectral_cal.json `rho_range`（回退字面 0.45/0.93） |
| C19 | 光谱检验 gcorr 门 | ≥0.30（冻结；回退 0.35） | L | 指定地区 QE | sg_checks.py `GCORR_MIN`（spectral_cal.json `gcorr_min`=0.3） |
| C20 | 光谱检验 dExG 门 | ≤10.0（冻结；回退 12.0） | L | 指定地区 QE | sg_checks.py `DEXG_MAX`（spectral_cal.json `dexg_max`=10.0） |
| C24 | 跨日期暗区不一致门 | cov_r <0.82 且 esr_r >0.90 | L | 指定地区 QE | sg_checks.py `crossdate_dark_disagree` |
| C25 | 局部影子 rho 有效带 | [0.25, 0.97] | L | 指定地区 QE | sg_checks.py `local_shadow_rho` 返回门 |
| C26 | 投影源高度帽 CAP | 12.0 m | L | 指定地区 QE | sg_casters.py `CAP = 12.0` |
| C27 | 正射原生网格/瓦片 | 0.075 m / 60.0 m | L | 指定数据条件（CoV 2022 正射） | sg_common.py `NAT_RES = 0.075`、`NAT_TILE = 60.0` |
| D1 | 判级格 | 1 m 格、1230×1230（NF=1230） | L | 指定地区 QE | grading_chain.py `NF = 1230`、模块头注 |
| D2 | stage 锚常数 | 615（半幅）；KXb=111319.9·cos(49.2417°)、KYb=111319.9 | L | 指定地区 QE | grading_chain.py 模块头注 A7、`KXB/KYB` |
| D3 | 冠层界（林分界） | maxh ≥6.0 m | P/L | 指定地区 QE | grading_chain.py `can3 = maxh >= 6.0` |
| D4 | 高度带界 | 低带 0.3–2 m、中带 2–6 m、冠层 >6 m | P/L | 指定地区 QE | grading_chain.py 头注判级顺序 |
| D6 | 冠半径夹限 | 2.5–13.0 m | L | 指定地区 QE | grading_chain.py `cr = clip(sqrt(cnt*9/π), 2.5, 13.0)` |
| D7 | 连冠链接距 | 树距 ≤ r_i + r_j + 0.5 m（候选对 r=27.0 m） | L | 指定地区 QE | grading_chain.py `tree.query_pairs(r=27.0)` 与链接判据 |
| D8 | 判读窗 | 3×5 m（南北 5 × 东西 3 格） | P/L | 指定地区 QE | grading_chain.py `pooled` 内 `_boxsum(F*m, 5, 3)` |
| D9 | 脉冲充足门 | 窗穿透脉冲 ≥100 | P/L | 指定地区 QE | grading_chain.py `suff = (PPp >= 100) & (COVf >= 0.60)` |
| D10 | 落点覆盖门 | ≥60% | P/L | 指定地区 QE | 同 D9 `COVf >= 0.60` |
| D11 | 低带份额级界 | ≤0.03 → 405；≤0.15 → 406；≤0.32 → 408；其上 410 | L | 指定地区 QE | grading_chain.py GSTRUCT/CODE1 两处同组字面 |
| D12 | 格级采样充足门（旧路） | (band+gnd) ≥4.0；tot <10 判待勘 | L | 指定地区 QE | grading_chain.py `suff1`、`c_out` |
| D13 | 闭合冠层门 | 冠层占比 ≥0.75 | P/L | 指定地区 QE | grading_chain.py `_closed = _can_frac >= 0.75` |
| D15 | 惯性同化门 | ≤9 m² | P/L | 指定地区 QE | grading_chain.py 头注判级顺序「惯性同化 ≤9 m²」 |
| D16 | 就近靠色门 | ≤25 m² | P/L | 指定地区 QE | grading_chain.py 头注「≤25 m² 就近靠色」 |
| D18 | 覆盖回收带宽 GROW | 2.6 m | L | 指定地区 QE | grading_chain.py `_COV_GROW = 2.6` |
| D19 | 格并集微外扩容差 TOL | 0.35 m | L | 指定地区 QE | grading_chain.py `_COV_TOL = 0.35` |
| D20 | 西窗账窗 WIN | rows 400–700、cols 160–510（stage 格） | L | 指定地区 QE | grading_chain.py `WIN = (slice(400,700), slice(160,510))` |
| E1 | 身体带 BAND | 0.3–2.0 m | P/L | 指定地区 QE | lidar_lowband.py `BAND_LO, BAND_HI = 0.3, 2.0` |
| E2 | 地面回波门 GND_GATE | 0.15 pts/m² | L | 指定地区 QE | lidar_lowband.py L52 |
| E3 | 林分覆盖下限 COVER_MIN | 0.80 | L | 指定地区 QE | lidar_lowband.py L53 |
| E4 | 410 候选门（c3 口径） | 0.06 / 0.10（入选/决定性） | L | 指定地区 QE | lidar_lowband.py `GATE410_C3, GATE410_C3_HI` |
| E5 | 410 候选门（高度带口径） | 0.055 / 0.113 | L | 指定地区 QE | lidar_lowband.py `GATE410_HB, GATE410_HB_HI` |
| E6 | 候选检出格 CAND_CELL | 9.0 m；最小连通 2 格（≈162 m²） | L | 指定地区 QE | lidar_lowband.py `CAND_CELL`、`CAND_MIN_CELLS` |
| E7 | 默认级阶梯 LADDER | 406 界 0.028、408 界 0.045 | L | 指定地区 QE | lidar_lowband.py `LADDER_406/408` |
| E8 | 决定性门 DECISIVE | 405 ≤0.020、408 ≥0.055 | L | 指定地区 QE | lidar_lowband.py `DECISIVE_405/408` |
| E9 | 分布定级块 BLOCK27 | 27.0 m | L | 指定地区 QE | lidar_lowband.py `BLOCK27` |
| E10 | 分布定级诸门 | 块数 ≥4 走分布定级；细分块数 ≥6；SEG_FRAC 0.30；簇 ≥2 块；绝对簇 ≥4 块；主导占比 ≥0.60 | L | 指定地区 QE | lidar_lowband.py `DIST_MIN_BLOCKS/SEG_MIN_BLOCKS/SEG_FRAC/SEG_MIN_CLUSTER/SEG_ABS_CLUSTER/PLURALITY_DECISIVE` |
| E11 | 陡岸密植门 | slope_mean ≥0.15、canopy_frac ≥0.90、面积 ≥60 m² | L | 指定地区 QE | lidar_lowband.py `BANK_SLOPE_MEAN/BANK_CANOPY_FRAC/BANK_MIN_AREA` |
| E12 | 崖芯门组 CF_CORE | 坡折芯坡度 0.30；芯连通 ≥9 格（81 m²）；芯落差 ≥5.0 m；芯均宽 ≤22.0 m；上缘坡度 ≤0.16；裙坡 ≥0.08；裙生长 ≤13 格（≈39 m） | L | 指定地区 QE | lidar_lowband.py `CF_CORE_SLOPE/CF_CORE_MIN_CELLS/CF_CORE_MIN_DROP/CF_CORE_MAX_WIDTH/CF_CORE_UPHILL_MAX/CF_APRON_SLOPE_MIN/CF_APRON_MAX_CELLS` |
| E13 | 贴路小簇组 | ROADSIDE_M 13.5 m；SMALL_GROUP_MAX_AREA 400 m²；CLUMP_MIN_AREA 120 m²；CLUMP_MIN_CELLS 2；CLUMP_MIN_STAND_CELLS 4；VERGE_M 3.0 m；VERGE_KEEP_SHARE 0.06；CANOPY_MIN_H 2.0 m | P/L | 指定地区 QE | lidar_lowband.py L1830–1837 |
| E14 | 冠层密度分斑门 | dens ≥0.75 | L | 指定地区 QE | lidar_lowband.py L2345 树群斑块分斑 |
| F5 | 岩石候选组 | 坡度 ≥45°；面积 ≥60 m²；落差 ≥4.0 m；峰值 ≥55°（或面积 ≥300 m²）；优先核实峰值 ≥60°/面积 ≥1000 m²；凸破拉普拉斯 <−0.01 | L | 指定地区 QE | `ROCK_SLOPE_MIN/ROCK_MIN_AREA/ROCK_MIN_RELIEF/ROCK_PEAK_MIN/ROCK_BIG_AREA/ROCK_PRIORITY_PEAK/ROCK_PRIORITY_AREA/ROCK_CONV_LAP` |
| F6 | 土坎候选组 | 坡度 ≥24°；面积 ≥8 m²；坎高 0.4–4.0 m；长宽比 ≥3.5；宽 ≤14.0 m | L | 指定地区 QE | `BANK_SLOPE_MIN/BANK_MIN_AREA/BANK_MIN_RELIEF/BANK_MAX_RELIEF/BANK_MIN_ASPECT/BANK_MAX_WIDTH` |
| F7 | 台地/台阶/平面检出组 | BENCH：平面坡度 ≤0.15、坎坡度 ≥0.40、贴坎 ≤12.0 m、面积 ≥60 m²；STEP：陡径坡度 ≥0.30、陡段 ≥5.0 m、贴坎 ≤4.0 m；PLANE：坡度 ≤0.12、面积 ≥800 m² | L | 指定地区 QE | `BENCH_FLAT_MAX/BENCH_BANK_MIN/BENCH_NEAR_M/BENCH_MIN_AREA`、`STEP_GRADE_MIN/STEP_RUN_MIN_M/STEP_BANK_NEAR_M`、`PLANE_FLAT_MAX/PLANE_MIN_AREA` |
| F13 | 广场检出组 PLAZA | 缓冲 2.2 m；种子段长 ≤40.0 m；面积 ≥350 m²；段数 ≥6；均段长 ≤35.0 m；DROP_FRAC 0.85；CLIP_FRAC 0.15；保留片 ≥8.0 m | L | 指定地区 QE | `PLAZA_BUFFER_M/PLAZA_SEED_MAX_LEN/PLAZA_MIN_AREA/PLAZA_MIN_SEGS/PLAZA_MAX_MEAN_LEN/PLAZA_DROP_FRAC/PLAZA_CLIP_FRAC/PLAZA_KEEP_PIECE_M` |
| F16 | 栅格植被面平滑识别门 | 直角顶点占比 ≥0.18；step_m=9.0 | P/L | 指定地区 QE | generalisation.py `smooth_raster_veg_faces(faces, step_m=9.0)`、`_right_angle_share(q) >= 0.18` |
| F17 | 410 豁免门 | 面积 ≥20,000 m² | L | 指定地区 QE | generalisation.py `RULE410_MIN_AREA = 20000.0`（L56） |
| F19 | 建成区推定组 | 统计格 100 m；格内建筑 ≥8 栋；外扩 15.0 m；保留建筑面 ≥400 m² | L | 指定地区 QE | `BUILTUP_CELL/BUILTUP_MIN_BUILDINGS/BUILTUP_BUFFER/BUILTUP_KEEP_AREA` |
| G3 | 磁偏角钉扎值 | 15.341405523385944° | L | 指定地区 QE | 总纲 QE 配置册数据源栏 |
| G4 | HRDEM 基线标识 | `qe-hrdem-baseline-v1` | L | 指定地区 QE | 总纲 QE 配置册 |
| G5 | 等高距 | CLI 默认 5 m；QE 生产代钉 2 m | P/L | 指定图型/指定地区 QE | orienteering_map.py `--interval default=5` |
| G7 | 接边缝回填门 | 分量 ≥3 m² | P/L | 指定地区 QE | orienteering_map.py L22437 段头注及实现 |
| G9 | 三帧变换常数 | proj ≈ stage＋(29.1, −44.7)；sheet ＝ proj 旋转 +15.35°；stage 原点 UTM10N (491847.85, 5454331.47) | L | 指定地区 QE | 总纲 QE 配置册坐标帧栏 |
| G10 | QE LAS 密度/正射规格 | LAS ≈49 点/m²；正射 0.075 m/px | L | 指定数据条件 | 总纲 QE 配置册数据源栏 |
| H4 | QE 帧锚点 | QE_LAT/QE_LON = 49.24211, −123.11240；PROBE_POINTS 11 点（stage 帧坐标） | L | 指定地区 QE | texture_r107.py L65–69 |
| K1 | 面界核位登记门 | 偏差 >0.5 m 逐段登记并修 | P/L | 指定地区 QE | detail-self-audit-sop.md L30 |
| K2 | 回归清单规模 | 32 项＋2 记录（基线 20/32） | L | 指定地区 QE | mapping-workflow.md QE 配置册回归案例栏 |
| K4 | 影子门验证基线数 | V1 伪拐 5 处；V3 全图 1,914 段、真边 422 段；第三查阳性 2/2、湾带 91 段 0 命中 | L | 指定地区 QE | outline-confirmation-sop.md 附则（影子门开关条） |
| C22 | LAS 断点门 | dz ≥0.04 m（断点）/ dz ≥0.06 m 且 \|t\|≤0.6 m（签名） | L | 指定数据条件（LAS 横断可读处） | sg_checks.py `las_breaks` / `las_arbitration` |
| C23 | 描边台阶自检门 | \|t\| ≤0.45 m 多数横断且阶高 ≥12 亮度单位、有效横断 ≥3 | L | 指定地区 QE | sg_checks.py `step_at_drawn` |

> 注：C22/C23 两条因原表值内含竖线致列位偏移，本表已按 constants-scan.md 原文补正录入。A3/A4 副本判定阈（0.05 m）来源为 G（方法），不在本表，查 constants-scan.md B/C 节前后（A 节）。

---

## §3 本地先验与证据强度

只登记确有出处者；证据强度四档：实勘实证／照片实证／多源互证／单源推断。

| 先验 | 内容 | 证据强度 | 出处 |
|---|---|---|---|
| 成片松林→林下稀疏 | 自然化林分成片松林林下稀疏空敞（U12/U14/U15 均为松树、松下空）；观赏单株不适用 | 实勘实证 | 2026-11-24 实勘指认＋照片实证（MEMORY「本地群落先验首行」） |
| 冠底高分界混栽/空林 | U11 混栽林冠裙垂地致不易通过 vs U13 冠底在头顶以上、林下空——分界在冠底高不在冠幅 | 实勘实证 | 2026-11-24 实勘指认（同上） |
| 闭合针叶林冠下低带不可信 | 闭合冠层（密度 ≥0.75）下激光看不见林床，低带读「空」不得据此判 405；内部通过率靠伴生推定（针叶林下黑莓/萨拉尔→406–410 区间）＋实勘落判 | 实勘实证 | Lijian 2026-11-19 红圈＋实勘定案（MEMORY「闭合冠层下低带不可信」；引擎 r47 落地） |
| 断崖面植被直判不可通过 | 等高线判出的断崖**面上**植被直接按不可通过画，不再要低带证据；仅限断崖面本身，崖下带与一般陡坡仍按「坡度只触发核查」口径 | 单源推断（HRDEM 等高线/坡度检出，检出门 constants-scan E12）＋项目裁定 | Lijian 2026-11-26 裁定、11-26 11:26 复核维持（MEMORY「断崖面绿植直判不可通过」） |
| 显性绿化带低层锁死 | 道路隔离带、草坪边缘种植带等显性绿化带（绿篱类/茂盛观赏类）在低层步按身份确认并锁死不可翻越，上层不得改写；深绿 410 仍须植被减速证据（GPT 收窄意见在案） | 多源互证（位置/形态/植物性质三证） | Lijian 2026-11-23 定案（MEMORY「显性绿化带低层锁死」） |
| 管理禁入牌实证 | 采石场花园床边「PLEASE KEEP OUT OF GARDEN BEDS」标识牌＝管理禁入证据，与无牌带分开处理 | 实勘实证 | 2026-11-23 实勘记录（MEMORY「照片判读不纠结内部」同日条） |
| 照片望穿判读 | 林分自林缘望穿、林下空敞即按空敞判，不以「未拍到冠下内部」悬置；裸裁决＋多角度照片即完整实勘记录 | 照片实证 | Lijian 2026-11-23 两次纠正（MEMORY 同上） |
| U01 带个案裁定 | 餐厅门口带（广场东缘）深绿 410 劝阻、不翻橄榄 520，植被再矮、物理上过得去也不许判可穿——绿化带按身份判（个案，不升格通则） | 实勘实证＋项目裁定 | 2026-11-26 确认（phase123 报告登记与待裁；总纲 QE 配置节） |

---

## §4 侧车与引擎通道清单

`datasets/` 下 QE 具名通道（条目数 2026-12-03 实查各 JSON）：

| 通道（目录） | 用途 | 当前条目数 | 守关/校验方式 |
|---|---|---|---|
| face-verdicts | 终局面裁决（身份差分后替换指定面几何） | fits 25 条 | 双层守关：质心 ≤2.0 m 唯一最近＋tie 窗 0.25 m（副本豁免 0.05 m）＋Hausdorff ≤2.5 m；拒落逐条具名日志（phase123 批修复后） |
| identity-renames | 身份正名（kind 误标纠正）＋garden 异常队列 | entries 17 条（T01＋GEX-001…016） | 匹配：质心被参照 covers 或重叠 ≥0.85×min(面,参照)；未命中逐条具名报警；加载跳过计数明示（phase4 批甲乙新建） |
| ruling-faces | 裁定面六集（身份差分与落图裁定源） | 6 集：olive520 205、u01_belt410 13、platform_lawn401 46、platform_olive520 46、platform_veg410 8、platform_buildings 41 面 | verify 08b 逐集落位率量测（面积加权份额 ≥0.9、≥25 m² 件无低于 0.75 者） |
| platform-outlines | 铺装源头几何（组件环） | paved_components 17 个 | 写入后全量断言环 valid（phase123 台地落改实录）；五组件（idx 10/11/12/14/15）带 `identity_ruled_out_2026-12-03` 停用标记 |
| platform-edges | 台阶/唇线（501.1 落线源） | lines 74 条（另 doubtful_registered 6） | verify 30 项：OMAP 501.1 ≥1、105.2＝0、parking_tick＝0 |
| lot-steps | 停车场台阶/岛体量测（北排锯齿、坎边） | 结构化量测集（outline_stage 93 点、step_edge_stage 44 点、teeth 9 组） | LAS 横断核查字段（las_kerb_check）随册；正射重测口径（2026-11-29 裁定） |
| lot-bays | 停车场湾位量测（北侧湾带设计几何） | bays 6 组（outline_stage 99 点） | 设计几何拟合：中段直线＋两端圆弧相切（2026-12-01 定案） |
| line-suppressions | 线对象抑制清单 | suppressions 12 条 | 逐条具名，落改走引擎抑制通道 |
| osm-area-suppressions | OSM 面抑制清单 | suppressions 2 条 | 同上 |
| plan-suppressions | 平面抑制清单 | suppressions 10 条 | 同上 |
| detailaudit-holes | 自查孔清单（回填/扣除） | entries 30 条 | verify/自查 SOP 逐孔量测（S-DA-6 常设回归：五孔 501 覆盖 1.00 口径） |
| detailaudit-seams | 自查缝清单（接边缝回填） | entries 36 条 | 缝门槛 3 m²（§2.1）；缝面积偏差 >30% 报警（constants-scan G7） |
| veg-overprint-cuts | 植被压盖裁剪 | cuts 1 条 | 具名裁剪清单 |
| bank-rulings | 土坎裁定（核验后落图） | rulings 4 条 | OSM 直标土坎默认翻转：未核验先登记不落图（2026-12-01 定案），核验通过才画 |
| hrdem-baseline-qe | 高程基线钉扎（manifest＋补充清单＋消费栅格） | manifest 1＋supplement 1 | 哈希锁定、漂移硬停（§1） |
| paved-supplements | 铺装补充面 | supplements 17 条 | 台地五条目带 phase123 裁决注记 |
| building-verdicts | 建筑裁决 | verdicts 238 条 | 建筑通道裁决源 |
| builtfix-rulings | builtfix 裁定 | rulings 4 条 | 与 builtfix_lib 规整守卫配套 |
| pending-open | 待开路口格登记 | cells_rc 9,835 格 | 路口开口则常设验收的登记源 |
| shore-bank-candidates | 岸线/土坎候选 | candidates 37 条 | 候选制：复读关后才许成立 |
| stairways | 楼梯梯段 | flights 2 组 | 梯段线为关键细节（2026-11-28 裁定） |
| edgepilot-unink | 边线试点去墨 | segments 2 段 | 试点通道 |
| cov-buildings-2015 | CoV 2015 建筑足迹（数据源非通道） | 2,001 要素 | 年代源口径见 §1 |
| cov-ortho-2022 | CoV 2022 正射瓦片（数据源非通道） | 12 个瓦片 zip＋geotiff | 下载/转码记录同目录 README/DOWNLOAD-LOG |

> 通用守关纪律（总纲第 5 步）：任何侧车写入前全量断言环有效性；加载器跳过条目必须计数明示，不许静默丢弃。

---

## §5 QE 回归清单

- 清单本体：`verify_engine.py`（LAND 目录）实现的常设回归清单＋ `checklist-<label>.json` 代际产物（如 `checklist-phase123.json`、`checklist-runall2.json`）；清单为 **QE 自有验收件**，不随总纲迁移（迁移时新地区另建清单，只继承「只增不减＋逐项实测＋两栏制」纪律，总纲治理附则 G-4）。
- 构成（phase123 代）：**32 判项＋2 记录项**（08a 历史重放、26 草坪白斑），基线 final-runall2 与 final-phase123 均为 **20/32 通过＋2 记录、状态翻转 0**，FAIL 集：06、07、08b、09、11、12、13、19、24、29、32、32b。
- phase4 批新增（自下一代起）：**33_t01_no_520**（判项，分母 32→33，只增）＋**34_delivery_unresolved_guard**（记录项，交付未决守卫，只记不判）。新代口径＝**33 判项＋3 记录项**。
- 逐项清单以 verify_engine.py 代码为准，本册不复制全文；各项规则文本与通过线在代码内逐项自带（含历轮口径修订注记 R1–R12、G1–G6）。

---

## §6 未决对象登记指针

**总则：配置册完成不构成销账。** 下列未决对象在各自登记文件/实勘包中保持原状态，本册只给指针；销账须走各自通道（证据定级、通道落改或实勘裁决），并在原登记处留痕。

| 未决类 | 量（口径） | 登记指针 |
|---|---|---|
| forest_unknown | 263 面/3,495.6 m²（管线口径，phase123 普查）；OMAP 出口侧车口径 248 面/3,468.6 m²（final-phase123 `.unresolved.json`） | `phase123-work/areacodes/kind-mapping.md`；各代 `<omap>.unresolved.json`；verify 34 项交付守卫逐代记录 |
| pitch_grass | 1 面/1,348.7 m²（QE 保龄球绿地，OSM way 37393597） | kind-mapping.md §二.3（phase4 批降未决改写）；待管理属性/用途/通行限制证据 |
| garden 身份未确认 | unverified 55 面/1,632.4 m²；conflict 16 面/2,027.4 m²（GEX-001…016 已入异常队列） | `phase4-work/identity/census-garden.md`＋`.json`；`datasets/identity-renames/queen-elizabeth-park.json`（GEX 条目 ruled_kind=garden_unconfirmed，走未决通道不导出） |
| S-RS-1 道路边登记 | R1 正射复核 98 段/1,263 m；R2 双源皆不能独立确定→实勘 270 段/2,679 m；R3 1 段/6 m；R4 1 段/30 m；R5 0 段（合计 370 段/3,978 m） | 实勘包 `r7-survey-pack.md` S-RS-1 条；逐段台账 `phase123-work/rs1/rs1-ledger.csv` |
| S-DA-1 面界积压 | 主体确证偏差 129 段/656 m（final-runall2 代 cat1 复跑确证）；另未定 304 段与反向筛查 440 候选点在实勘包原条 | 实勘包 `r7-survey-pack.md` S-DA-1 条；runall 总报告 §（常设检测器复跑节） |
| 146/004 母面指纹通道 | fit OMAP-501-146-BCB、OMAP-501-004-BCP 两条（6 段）未落：生产代触发「无候选」支路（母面漂移） | `phase123-work/node146/node146-finding.md`；指纹九字段规格见 GPT 审阅与轮廓 SOP §5.7；守关 2.0/2.5 m 不放宽，通道建成后重跑生产代验收 |
| 台地几何/表达遗留 | T02/T03/T06 几何待重定＋表达待建筑通道批次；T01 表达待新代验证 | 总纲「对象三层分账」节台地表；实勘包 S-DA-14 条；底稿 `phase123-work/terrace/` |
| 待勘格（判级层） | 34,106 格（final-phase123 与基线逐格同数，478 格口径在案） | 判级链产物与 verify 09/32/32b 项逐代账 |
| 478 格／橄榄 205／第 09 项三线／两份盲读 | 本批硬约束未动项（待 Lijian 眼睛/裁定） | MEMORY 与各轮报告登记；本册仅指针，不展开 |

---

*本册由 phase4 批戊建立（2026-12-03）；后续修订按总纲第 8 步方法沉淀纪律办理，数值变更须注出处与日期。*
