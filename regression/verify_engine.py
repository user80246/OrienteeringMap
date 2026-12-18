# -*- coding: utf-8 -*-
"""引擎出图 × 29 项回归清单量测（engine-landing 轮）。
仪器：引擎全图 PNG（图体 5.9045 px/m）采样到工作链 1230² 格
（1 m，cell (r,c) 中心 stage (c-614.5, 614.5-r)），像素按色板
就近归类到链类别码；道路探针复刻 verify10._probe11 的颜色集
与阈值（±45 / 暗<95）。通过线逐项沿用清单条文；分辨率差异
只做 px/m² 归一，evidence 同记 raw 与 normalised。
用法: verify_engine.py <run_dir> <label>

仪器口径修订（第五轮，2026-11-27，均属仪器与图面实质对齐，
旧版存 verify_engine_pre_r5.py）：
R1 色板补待勘浅蓝 (207,232,247)→码 9。旧色板无此色，待勘格
   被就近归入 0（open_other），07 项把合法待勘误计为园内灰
   （r3 图旧仪器读 1,592、新仪器同图读 12,791，差额即待勘
   蓝被误分类；实测顶色 (207,232,247) 占误读格 99%）。
R2 GE 格采样改足迹众数：每格取映射中心 5×5 px（格边长
   5.9 px）逐像素归类后取众数（并列取中心像素）。旧口径单
   像素中心采样把 0.12 mm 北线墨、点符号、等高线发丝误作
   整格类别（01/06/12/13/14/15 的残余违格经逐格核查均为
   此类发丝压盖）；清单条文的实质是面填充类别，按足迹
   众数测才对题。道路探针（中心线单像素）口径不变。
R3 EXTM 改图体有效掩膜：采样点（未裁剪坐标）落在图体矩形
   外的格标无效（GE=15、EXTM=False）。旧口径把图体外停车
   场掩膜格采样到页边白纸、误读 405 判级（11 项 624 格中
   558 格为此假阳性，r2/r3 报告已定性）。
R4 09/10 项改判级格口径（恢复 round6 通过版仪器的测法）：
   待勘是判级格类，PNG 采样无法分辨其点纹蓝与纸面；改以
   运行目录 *-grading.npz 的引擎判级格 G 与链格逐格对。
   09 通过线＝引擎待勘与链待勘重合率（overlap/引擎待勘）
   ≥0.60（round6 实测 0.681 过线口径）；10 通过线＝候选格
   保持待勘份额 ≥0.50（r3 自设线沿用）。
R5 12 项豁免「功能待判·不动」带（B38/B41/B42/B43）：台账
   裁定为暂不落 520、保持不动，仪器原口径一律要求 520 与
   裁定冲突；其非 520 格按裁定豁免（r3 记 17 格）。
R6 09/10 项前提更新（第五轮任务 3 落地后）：Lijian 定案的
   伴生推定（B-11）按设计把「闭合冠层＋采样不足」的待勘格
   转为先验 406 并逐格记 PRIOR 标记——待勘的去向从此有两
   条定案通道（保持待勘／转先验级）。09 通过线改按并集：
   （引擎待勘 ∪ 先验格）对链待勘的 precision ≥0.60；10 改
   按（保持待勘 ∪ 候选内先验转化格）份额 ≥0.50。原始口径
   数值同记 evidence，不隐藏。
R7 GE 采样排除图面家具：北线蓝 (0,158,224) 此前被就近归
   入水色 3（实测格心像素 (12,160,206)/(0,158,224) 与水色
   距离最小），06/14/15 的「水色」残格全是北线压格。改：
   北线蓝归 15（非地面），且足迹投票只计地面类码（线划
   14 与其他 15 不投票）——GE 的语义是逐格地面填充类，
   线划/家具不参与；全票非地面时回退中心像素归类。
R8 29 项前提冲突排除：场内绿格中，链定案格自身即 520
   （G_final==7）的格是裁定面落位（与 fin 场面掩膜边界不
   一致属两套真值冲突，引擎从链定案）——排除并计数报告；
   其余绿格仍逐格计违。

清单口径修订（第七轮，2026-11-27；GPT 裁定、Lijian 批准
「照GPT改」，旧口径存 verify_engine_pre_r7.py）：
G1 08：钉版零线废止为通过线。拆 08a 历史重放（记录项：
   历史版本可否精确重放，只记不判）＋08b 西窗已核对象逐
   个守住（24 开口逐个等级不增、西带先验 406 对象守住、
   裁定面 sidecar 六集逐件落位率）。地点裁定以单项覆盖
   （sidecar，带 ID/日期/证据/范围）入账，与自动结果、
   实勘修订分开记账（08b 即此账）。
G2 28：旧文「平台内部步道吸收率」撤销；以逐路登记册代
   之——r6 平台路册 56 条（全为保留处置：建筑入口连接
   48＋台阶连接 8）逐条验落图覆盖，另附平台内部吸收侧
   3 条源记录的吸收率（旧口径量测保留为册之一部）。
G3 02：执行有条件认差程序（r7_item02_audit.py）：差异
   格逐段列账、逐段验四条件（连通一致／没并平行路／没
   吞床台阶屏障／通行答案一致）；全过记「路廊宽度/铺装
   面建模差」，任一不过列缺陷段逐段入册。通过线＝未分
   类格为 0（全格有定性、缺陷逐段列名）。
G4 17：改按符号来源验收——416 只查 omap 实际 416 对象
   （须为 0）；建筑按 521/522 查园内覆盖、墙按 513.1、
   篱按 516 逐源量覆盖并逐条列缺口；旧「交叉口黑墨池」
   量测降为可读性报告数（evidence 内，不作通过线）。
G5 26：结构代理试验正式否决关闭——本项转为记录项：残
   量（两草坪单元内嵌白格）逐轮量测入册，地面身份转实
   勘待核（实勘包 S-26），不再以引擎量测判通过。
G6 30（第七轮平台增量追加，GPT「正射影像绘制平台」增
   量、Lijian 2026-11-27 并入）：平台台沿线落符常设项
   ——平台区台阶缝/铺装边缘线＝ISSprOM 501.1，不得用
   105.2（r6 误用纠正）；omap 501.1 对象 ≥1 且 105.2
   对象＝0 为通过线。此后清单共 29 判项＋2 记录项。

清单口径修订（第九轮，2026-11-28；Lijian 裁定一/二）：
R9a 裁定二：11/24 改双读数——场内判级格拆「真实判级
   面/绿填格」（通过线＝0）与「417 符号墨迹格」（环符
   号墨迹，单列不计违格），旧总数同记 evidence 留档。
   归属判据见 11 项处 dual_reading（簇 ≤30 格＋2.5 m
   内有 417 中心）。
R9b 裁定一改基审计：黑线普升（2026-11-19 口径）作
   废、逐路按 ISSprOM Rev.6 定符号。逐项审计清单文
   本：无任何一项以「普升」为明文通过依据；04/18/19/
   20/21/22 为颜色探针口径（落路面率），判据不变、
   证据值随符号变化而动的部分在第九轮报告「几何证
   据值」栏单列。501.1 线宽（PNG 0.13→0.10 mm）由
   30 项的对象计数判据不变、线宽合规另在第九轮报告
   具名核验（omap 符号定义 0.10 mm 已合规）。

第十轮对账（2026-11-28，GPT 第九轮审阅第 2 项）：
R10-24：24 项双总数差 214 格闭合。旧探针全集＝
   _finlot 的 12,224 个 (E,N) 格；其 (E,N)→GE 格
   (r,c) 映射 r=round(614.5−N)、c=round(E+614.5)
   在 .5 边界上经 Python round() 银行家舍入折叠
   （如 N=−31 与 −32 同落 r=646），只映到 3,333 个
   distinct GE 格（68 行×83 列）。逐 (E,N) 迭代计
   数（旧 grade_cells_in_finlot）把同格重复命中累
   加：r9 实测 315＝101 distinct（58 真＋43 墨迹，
   与 dual_reading 掩膜计数自洽）＋214 重复计数——
   214 格逐格有账：全部为映射折叠的重复计数，无一
   为真实判级格。本轮起 headline 总数改 distinct
   口径，迭代原数留档（grade_cells_iterative_raw
   ＋mapping_fold_duplicates 两字段）。
   仪器缺陷另记（本轮不改采样口径、保序列可比）：
   整数 (E,N) 探针点落在 GE 格角上，掩膜只覆盖场
   窗 27%（3,333/12,224 格），未采样行列的判级格
   对本探针不可见。第十轮探针复核（r10_item24_
   probe2，final-r9 输出）：修正映射（round-half-
   up）全覆盖口径下 PNG 判级格 327＝墨迹 184＋真
   格 143；omap 判级面矢量真值（格心落面内）＝73
   格。三口径下真格均 ≠0，24 项维持 FAIL，判据不
   放宽。11 项用同一 dual_reading 且其迭代计数与掩
   膜计数同源（443＝83＋360 自洽），不受折叠影响。

第十二轮固化（2026-11-28，GPT 第十一轮审阅②③）：
R12-24：24 项增设双域账——冻结 fin 场界 F（本项旧口径，
   通过线与 FAIL 不变、旧读数两列续记）之外，另以独立
   正射证据掩膜 A（asphalt_domain_qe.json：CoV 2022 正
   射分类提取侧车冻结件，经同口径重算栅格逐格审核一致
   率 99.0%；严禁用生产终渲铺装面充当 A）枚举 F∩A／
   F∖A／A∖F 三块分别记账，A∖F 矢量误入补核后报全域
   口径；纸面账单列（沥青内纸面非墨迹读数按白色路带读
   与岛树冠层溢读分列，V∧¬P 另记），不改通过线。
R12-31：新增 31 项岛体对象守恒（常设，只增不减）——
   以引擎守恒账本（*-island-ledger.json）的 14 个源岛
   ID 为起点逐个交代终端去向：独立导出（omap 对象以
   质心 ≤2 m＋面积双核匹配，同面积岛不许只比面积）／
   并入对象（被其他面对象 ≥95% 覆盖、具名）／裁出图
   框／裁定省略（收集常设判据具名）；无去向或收集重
   叠门无具名理由丢弃 → FAIL。第十一轮首版 14→9 中间
   产物为回归反例（诊断开关 ORIMAP_R12_ISLAND_SRC=
   asphalt 复现，本项必须报警）。清单自本轮起 30 判项
   ＋2 记录项；与旧轮对比时另报旧 29 项口径。

第十九轮新增（2026-11-29，Lijian 根治令；GPT 审阅
不在本项口径内）：R19-32：新增 32 项「面格覆盖率＋
环带泄漏」常设量——逐判级类（401/405/406/408/待勘/
410）以引擎判级格 G 为源格、GE 足迹众数读回为绘出
面读数，覆盖率＝源格读回本类色的比例；环带泄漏＝
距异类格 ≤2.5 m 的本类源格中读成异类色的格数；身
份面 green_ground 以 npz 新增 IDG 掩膜（compute 回
传的身份面源格）为源格、读 406 色为覆盖（旧产物无
IDG 时记缺失、不判负）。通过线只立在待勘：西窗
（诊断口径 rows 450:680、cols 280:480）与全幅图体
内覆盖率均 ≥0.90——其余类覆盖率与全部环带泄漏只入
evidence 常设跟踪，不设线（无裁定依据不自设线）。
清单自本轮起 31 判项＋2 记录项；与旧轮对比时另报
旧 30 项口径。

第十九轮补强（2026-11-29，GPT 第十八轮审阅加严）：
32 项 evidence 增「待勘整片零可见」统计——待勘分量
逐片读蓝，整片读不到蓝者按 PROV 来源×面积档汇总、
≥5 格者具名（质心 EN），西窗 ≥50 格大片逐片列读蓝
率与首要压盖色（诊断点名片按格数对位）。引擎侧同
轮加外国格守卫与反向检查（账在判级台账
coverage_fix_r19.reverse_check，不在本仪器内）。

第二十轮新增（2026-11-29，GPT 第十九轮审阅裁定）：
32b 项「待勘可绘域读蓝率」——32 原式（全分母、0.90
线）保留照报；本项分母＝登记待勘格扣除以冻结几何
（omap 501/501.19/505.2/521/522＋裁定床面侧车）按
格心足迹生成的豁免掩膜，边界争票/抗锯齿/细碎面/
读绿/未归因格全留分母，全幅与西窗均 ≥0.90 判读；
同报可绘域内整片零可见待勘片（优先标注 S-R18-4
实勘包覆盖者）。清单自本轮起 32 判项＋2 记录项。

根治批（2026-11-30，GPT 裁定、Lijian 批准）：
02 项审计取消目录名缓存，正式验收一律现算（详见
02 项处注释）：r11–r25、修复流、strip、strip2 各代
清单中的 02 项数值系借用 r11 旧审计，标注「未独立
量测」；R22「5,018→4,233」归因撤销；当前签收值以
台账补批对 final-strip2 的现算审计为准（差异
5,874 格＝建模差 4,555＋缺陷 31 段/1,319 格、未
分类 0）。审计产物自本批起写入被验运行目录
item02_audit.json 并带溯源块。

v6.64 新增（2026-12-12，GPT ledger-review (c)，Lijian
「都做」）：09(ii) 项「H 前原通道与 v11 待勘集的一致
度」≥0.60——读运行目录 *-grading.npz 的 G_preH（H 前
快照，引擎 grading_chain.compute() 回传 grid_preH 并
随 npz 落盘）；参照为冻结 reference-pending-v2.npz 内
CODE∈{1,3}（旧 v11 待勘 20,306 格），不是 PENDING_V2
全集（35,508 格）；五数＋0.60 线与分代值 R21 0.6833／
final-strip2 0.6804 见 09(ii) 项处注释；npz 无 G_preH
时本项记 FAIL（缺 H 前快照，不回退终局格）。清单自
本轮起 34 判项＋3 记录项（09(ii) 计入总数，基线同步
更新并注明，不悄悄改基线）；与旧轮对比时另报旧 33 项口径。
第 34 项（另一分队补丁草稿）不在本批改动范围内。

v6.66 新增（2026-12-15，GPT+Claude 共识、Lijian 开批）：
09 阶段对齐一致度诊断记录项 09_stage_alignment_record
——只记不判、无通过线、不入分母。运行前预声明：头条指标
仍为 09(i)，语义重述为终局一致度（引擎终局待勘对参照链
终局待勘，混合后段规则与证据一致度），0.60 门不变；
新项测引擎 H 前/终局待勘对参照链 stage-D 快照待勘
（v11 G_snap==9）的阶段对齐一致度，使 09(i) 的阶段差
成分可见。两值之差不记作性能升降，新项不得作头条。
既有项公式/门/参照/判定一概未动。清单自本轮起判项数
不变、记录项＋1。

仪器合并（v6.66 收尾，2026-12-15）：包内 regression/verify_engine.py
与本文件曾分叉——包内为 v6.58 fork（35–38 对账/床体守卫＋
item14 交付门记录 39＋item15 重档色板/501.9·501.3 足迹读法），
本文件为验收仪器（v6.64 的 09(ii)/34b/35 阶段 H 项＋item4
阶段对齐记录）。合并版以验收仪器 35 判项为分母不变，移植包内
全部量测：交付门 39、重档 PAL、两档足迹同读、35b/36/37 对账
记录（35 编号与判项 35 撞号改 35b）；38 床体守卫从未进入验收
分母，降为记录项 38_bed_guard_record（量测与 would_pass 保留，
是否入分母待裁定，见 RESIDUALS-v6.66）。既有判项公式/门/参照
一概未动。合并版两处逐字节相同（包内 regression/ 与
test-output/engine-landing-2026-11-26/）。

"""
import glob
import json
import math
import os
import re
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import measure_lib as M  # noqa: E402

CHAIN = "/home/hatch/workspace/orienteering-map/test-output/full-map-2026-11-26"
ROOT = "/home/hatch/workspace/orienteering-map"
RUN = sys.argv[1]
LABEL = sys.argv[2] if len(sys.argv) > 2 else RUN
PNG = glob.glob(os.path.join(RUN, "orienteering-*.png"))[0]
OMAP = glob.glob(os.path.join(RUN, "orienteering-*.omap"))[0]
OSM = glob.glob(os.path.join(RUN, "orienteering-*-osm.json"))[0]
img = np.asarray(Image.open(PNG).convert("RGB")).astype(int)
IH, IW = img.shape[:2]

# ---- 引擎可见类格（链类码 + 扩展 11 建筑/12 紫/13 沙/14 线/15 其他）
PAL = [
    (1, (250, 184, 52)), (5, (255, 255, 255)), (6, (205, 250, 190)),
    (8, (96, 205, 64)), (10, (18, 170, 34)), (7, (155, 185, 6)),
    (2, (233, 168, 119)), (2, (232, 167, 116)), (2, (242, 201, 170)),
    # v6.66 item15 NC-5：501 重档棕 #C98A5C 同归码 2
    # （轻/重两档同是铺装类，仪器不分档判级）。
    (2, (201, 138, 92)),
    (3, (4, 250, 252)), (11, (127, 127, 127)), (0, (238, 238, 233)),
    (12, (168, 92, 196)), (13, (234, 210, 126)), (1, (249, 239, 196)),
    (9, (207, 232, 247)),
    # R19b 仪器订正（2026-11-29）：待勘符号的点纹/边线色
    # (127,184,220)＝#7FB8DC 必须同归码 9。旧色板缺此色时，
    # 就近色距下点纹色距 406 绿 (205,250,190) 为 78、距待勘
    # 填充 (207,232,247) 为 80——点纹像素被系统性误读成 406，
    # 待勘读蓝率被仪器本身压低（绘制日志＋逐像素比对实证：
    # 待勘格心唯一上层即待勘面自身）。此为量测订正，非判据
    # 放宽：通过线（≥0.90）不变。
    (9, (127, 184, 220)),
]
NF = 1230
GE = np.full((NF, NF), 15, np.int16)
rows = np.arange(185, 1045)
cols = np.arange(65, 1165)
cc, rr = np.meshgrid(cols, rows)
Es = cc - 614.5
Ns = 614.5 - rr
_xt = (M.S_LON - M.LON0 + Es / M.S_KX) * M.KX
_yt = (M.S_LAT - M.LAT0 + Ns / M.S_KY) * M.KY
_ex = _xt * M._COS - _yt * M._SIN
_ey = _xt * M._SIN + _yt * M._COS
XU = M.BODY_X0 + (_ex + M.HALF_W) * M.PX_PER_M
YU = M.BODY_Y0 + (M.HALF_H - _ey) * M.PX_PER_M
XI = np.clip(np.round(XU).astype(int), 0, IW - 1)
YI = np.clip(np.round(YU).astype(int), 0, IH - 1)
SAMP = img[YI, XI]


def classify_px(arr):
    """像素块 → 链类别码（就近色板＋暗色/棕色线规则）。"""
    b = np.full(arr.shape[:2], 15, np.int16)
    bd = np.full(arr.shape[:2], 999, np.int32)
    for code, col in PAL:
        d = np.abs(arr - np.array(col)).max(axis=2)
        m = d < bd
        bd = np.where(m, d, bd)
        b = np.where(m, code, b)
    dk = arr.max(axis=2) < 95
    b = np.where(dk, 14, b)
    br = (np.abs(arr - np.array((172, 116, 58))).max(axis=2) <= 45)
    b = np.where(br & (b == 15), 14, b)
    # R7：磁北线蓝是图面家具、非地面类——归 15 不投票，
    # 不再被就近误读成水色。
    nb = (np.abs(arr - np.array((0, 158, 224))).max(axis=2) <= 48)
    b = np.where(nb, 15, b)
    return b


# R2＋R7：足迹众数采样（5×5 px 窗，逐像素归类取众数；
# 投票只计地面类码——线划 14/其他 15 是压盖家具，不代
# 表格地面填充类；全票非地面时回退中心像素归类）
_codes = sorted({c for c, _ in PAL})
_cidx = {c: i for i, c in enumerate(_codes)}
votes = np.zeros((SAMP.shape[0], SAMP.shape[1], len(_codes)),
                 np.uint8)
for _dy in range(-2, 3):
    for _dx in range(-2, 3):
        _xs = np.clip(XI + _dx, 0, IW - 1)
        _ys = np.clip(YI + _dy, 0, IH - 1)
        _cl = classify_px(img[_ys, _xs])
        for _ci, _cd in enumerate(_codes):
            votes[:, :, _ci] += (_cl == _cd)
best = np.array(_codes, np.int16)[np.argmax(votes, axis=2)]
_centre = classify_px(SAMP)
_cidx_arr = np.zeros(_centre.shape, np.int32)
for _cd, _ci in _cidx.items():
    _cidx_arr[_centre == _cd] = _ci
_votes_centre = np.take_along_axis(
    votes, _cidx_arr[:, :, None], axis=2)[:, :, 0]
best = np.where(votes.max(axis=2) == _votes_centre, _centre, best)
best = np.where(votes.max(axis=2) == 0, _centre, best)
GE[185:1045, 65:1165] = best
GEc = GE[185:1045, 65:1165]
# R3：图体有效掩膜（未裁剪采样点须落在图体矩形内）
_body_ok = (XU >= M.BODY_X0) & (XU < M.BODY_X0 + 2 * M.HALF_W
                                * M.PX_PER_M) \
    & (YU >= M.BODY_Y0) & (YU < M.BODY_Y0 + 2 * M.HALF_H
                           * M.PX_PER_M)
EXTM = np.zeros((NF, NF), bool)
EXTM[185:1045, 65:1165] = _body_ok
GE = np.where(EXTM, GE, 15)

Z = np.load(f"{CHAIN}/full-grades-v11.npz")
GC = Z["G_final"]
G9 = np.load(f"{CHAIN}/full-grades-v9.npz")["G_final"]
G7 = np.load(f"{CHAIN}/full-grades-v7.npz")["G_final"]
ONES = np.ones((3, 3), int)
GRADE = (5, 6, 8, 10)
RANK = {5: 0, 6: 1, 8: 2, 10: 3}


def rank_grid(G):
    r = np.full(G.shape, -1, np.int16)
    for k, v in RANK.items():
        r[G == k] = v
    return r


items = []


def add(id_, rule, evidence, ok):
    items.append({"id": id_, "rule": rule, "evidence": evidence,
                  "pass": bool(ok)})
    print(("PASS " if ok else "FAIL ") + id_,
          json.dumps(evidence, ensure_ascii=False)[:260], flush=True)


def add_record(id_, rule, evidence):
    """记录项（第七轮 G1/G5）：只记不判，pass=None，不入
    通过数分母。"""
    items.append({"id": id_, "rule": rule, "evidence": evidence,
                  "pass": None, "record_only": True})
    print("RECORD " + id_,
          json.dumps(evidence, ensure_ascii=False)[:260],
          flush=True)


# ---------- 像素探针（复刻 _probe11） ----------
def px_at(E, N):
    x, y = M.stage_to_px(E, N)
    xi = min(max(int(round(x)), 0), IW - 1)
    yi = min(max(int(round(y)), 0), IH - 1)
    return img[yi, xi]


_PROBE_COLS = [(242, 201, 170), (233, 168, 119), (0, 0, 0)]


def probe(pts_list, box=None):
    from shapely.geometry import LineString
    on = tot = 0
    for pts in pts_list:
        if len(pts) < 2:
            continue
        g = LineString(pts)
        n = max(2, int(g.length / 2))
        for t in np.linspace(0, 1, n):
            p = g.interpolate(t, normalized=True)
            E, N = p.x, p.y
            if box and not (box[0] <= E <= box[1]
                            and box[2] <= N <= box[3]):
                continue
            px = px_at(E, N)
            tot += 1
            hit = px.max() < 95
            for c0 in _PROBE_COLS:
                if np.abs(px - np.array(c0)).max() <= 45:
                    hit = True
                bl = (np.array(c0) + np.array((0, 158, 224))) // 2
                if np.abs(px - bl).max() <= 45:
                    hit = True
            if hit:
                on += 1
    return on, tot


_osm = json.load(open(OSM))
_els = _osm if isinstance(_osm, list) else _osm["elements"]
_ways = {el["id"]: el for el in _els if el.get("type") == "way"}
_nodes = {el["id"]: el for el in _els if el.get("type") == "node"}


def way_stage(wid):
    el = _ways[wid]
    if el.get("geometry"):
        return [M.latlon_to_stage(g["lat"], g["lon"])
                for g in el["geometry"]]
    pts = []
    for nid in el.get("nodes", []):
        nd = _nodes.get(nid)
        if nd:
            pts.append(M.latlon_to_stage(nd["lat"], nd["lon"]))
    return pts


# ---------- 01 U01 ----------
belt = Z["U01_BELT"]
exempt = Z["U01_EXEMPT"]
forced = belt & ~exempt
n_forced = int(forced.sum())
n410 = int((GE[forced] == 10).sum())
ex_b = int((GE[exempt] == 11).sum())
add("01_u01_belt_410",
    "U01 餐厅门口带强制格全为 410（引擎口径：强制格读 410 色、"
    "豁免格读建筑灰）",
    {"forced_cells": n_forced, "cells_410": n410,
     "exempt_cells": int(exempt.sum()), "exempt_reading_building": ex_b,
     "belt_class_dist": {str(int(k)): int(v) for k, v in
                         zip(*np.unique(GE[belt],
                                        return_counts=True))}},
    n410 == n_forced)

# ---------- 02（G3 修订：有条件认差列账） ----------
# 差异格（ENG_PAVED 上引擎读判级、扣具名例外）逐段列账、
# 逐段验四条件；审计在 r7_item02_audit.py，本项读其结果。
# 通过线＝未分类格为 0：全过段记建模差、不过段逐段列名为
# 缺陷——销账靠分类齐全，不靠清零。
# 根治批（2026-11-30，GPT 裁定）：审计一律现算。旧实现按
# 运行目录名读 HERE/r7_item02_audit_<basename>.json、文件
# 存在即不重算——各代 RUN 同名（…/render）时，r11 时代的
# 旧审计被 r12–r25、修复流、strip、strip2 借用十余代：那
# 些代次的 02 项数值均属「未独立量测」，不得再引作当轮量
# 测。r22 报告「锯齿重画使差异 5,018→4,233」的归因已撤
# 销——4,233 从未在 r22 渲染上量过。现行口径：每次验收
# 对指定 RUN 现跑审计，产物写入该运行目录 item02_audit
# .json 并带溯源块（代码版本/输入哈希/参照域/配置），目
# 录名退出一切键。当前签收值＝台账补批在 final-strip2 上
# 的现算审计：差异 5,874 格（建模差 4,555＋缺陷 31 段/
# 1,319 格、未分类 0）。
import subprocess as _sp
_audit_json = os.path.join(RUN, "item02_audit.json")
try:
    _ar = _sp.run([sys.executable,
                   os.path.join(HERE, "r7_item02_audit.py"),
                   os.path.abspath(RUN)],
                  cwd=HERE, capture_output=True, timeout=1800)
    if _ar.returncode != 0:
        print("  [02] 审计现算失败：",
              (_ar.stderr or b"").decode(
                  "utf-8", "replace")[-500:])
except Exception as _ae:
    print("  [02] 审计现算异常：", _ae)
if os.path.exists(_audit_json):
    _aj = json.load(open(_audit_json))
    _unclassified = _aj["diff_cells_total"] \
        - _aj["accounted_cells"]
    add("02_paved_faces_no_grades",
        "铺装面判级差异格有条件认差：逐段四条件（连通/平行"
        "路/吞没/通行答案）全过记建模差、不过列缺陷段；通"
        "过线＝未分类格为 0（缺陷段逐段入册、不隐藏）",
        {"diff_cells_total": _aj["diff_cells_total"],
         "accounted_cells": _aj["accounted_cells"],
         "model_diff_cells": _aj["model_diff_cells"],
         "defect_segments": len(_aj["defect_segments"]),
         "defect_cells": _aj["accounted_cells"]
         - _aj["model_diff_cells"],
         "defect_list": [
             {"cells": s["cells"], "EN": s["centroid_EN"],
              "failed": [k for k, lab in (
                  ("cond1_connectivity", "连通"),
                  ("cond2_parallel", "平行路"),
                  ("cond3_swallowed", "吞没"),
                  ("cond4_passage", "通行答案"))
                         if not s[k]]}
             for s in _aj["defect_segments"][:20]]},
        _unclassified == 0)
else:
    add("02_paved_faces_no_grades",
        "铺装面判级差异格有条件认差（审计结果缺失）",
        {"audit_json": "missing"}, False)

# ---------- 04 采石场西路 ----------
PSL = json.load(open(f"{ROOT}/test-output/west-pendsnap-2026-11-26/"
                     "west-pendsnap-ledger.json"))
QPTS = [tuple(p) for p in PSL["new_road_carried_over"]["points"]]
on, tot = probe([QPTS])
add("04_quarry_west_road",
    "采石场西路在图且两端开口：中心线抽样 ≥90% 落路面/边线像素",
    {"samples": tot, "on_road": on,
     "share": round(on / max(1, tot), 3)},
    tot > 0 and on / tot >= 0.90)

# ---------- 05 416 ----------
objs, _syms = M.load_omap(OMAP)
n416 = len(objs.get("416", []))
add("05_dots416_roadside_removed",
    "416 植被界点线全图不画：omap 416 对象数＝0",
    {"omap_416_objects": n416},
    n416 == 0)

# ---------- 06 有牌床 520 保持 ----------
v7olive = G7 == 7
n588 = int(v7olive.sum())
still = int((GE[v7olive] == 7).sum())
add("06_signed_quarry_beds_520_preserved",
    "v7 既有 520 格（含采石场有牌床）逐格保持为 520",
    {"v7_olive_cells": n588, "still_olive": still},
    still == n588)

# ---------- 07 园内灰 ----------
park = Z["PARK"] & EXTM
grey_in = int((GE[park] == 0).sum())
other_in = int((GE[park] == 15).sum())
add("07_inpark_grey_zero",
    "园内未认领开敞地默认草坪：园内灰（open_other 色）为 0",
    {"inpark_open_other_cells": grey_in,
     "inpark_unclassified_cells": other_in},
    grey_in == 0)

# ---------- 08（G1 修订：08a 记录＋08b 已核对象逐个守） ----------
_gnpz_pre = glob.glob(os.path.join(RUN, "*-grading.npz"))
GZ = np.load(_gnpz_pre[0]) if _gnpz_pre else None
gap = Z["gap24"]
inc = int(((rank_grid(GE) > rank_grid(GC)) & gap).sum())
add_record("08a_historical_replay_record",
    "历史版本精确重放（记录项，不作通过线）：钉版全图格与"
    "现行引擎逐格零差的要求已废止；历史金样保留于工作链 "
    "full-grades-v11.npz 与本清单各轮 checklist-*.json，"
    "重放差异只记不用",
    {"pinned_sample": "full-map-2026-11-26/full-grades-v11.npz",
     "gap24_increased_cells_raw": inc,
     "note": "旧 08 口径（开口内增量格总量=0 判通过）存 "
             "verify_engine_pre_r7.py"})
# 08b-1：24 开口逐个守（逐个增量为 0 才算守住）
_lab_gap, _n_gap = ndimage.label(gap, structure=ONES)
_per_open = []
for _gi in range(1, _n_gap + 1):
    _gm = (_lab_gap == _gi)
    if _gm.sum() < 10:
        continue
    _gi_inc = int(((rank_grid(GE) > rank_grid(GC)) & _gm).sum())
    _ys, _xs = np.nonzero(_gm)
    _per_open.append({
        "cells": int(_gm.sum()), "increased": _gi_inc,
        "centroid_EN": [round(float(_xs.mean() - 614.5), 1),
                        round(float(614.5 - _ys.mean()), 1)]})
_open_fail = [o for o in _per_open if o["increased"] > 0]
# 08b-2：西带先验 406 对象（本轮判级格 PRIOR 掩膜格读 406）
_prior_share = None
if GZ is not None and "PRIOR" in GZ.files:
    _pm = GZ["PRIOR"].astype(bool) & EXTM
    if _pm.sum():
        _prior_share = round(
            float((GE[_pm] == 6).sum()) / float(_pm.sum()), 3)
# 08b-3：裁定面 sidecar 六集逐件落位（GE 格份额；建筑集
# 走 omap 522/521 覆盖）
_rf = json.load(open(f"{ROOT}/datasets/ruling-faces/"
                     "queen-elizabeth-park.json"))
_rf_target = {"olive520": 7, "u01_belt410": 10,
              "platform_lawn401": 1, "platform_olive520": 7,
              "platform_veg410": 10, "platform_buildings": 11}
_rf_res = {}
from shapely.geometry import Polygon as _SPoly
from shapely.prepared import prep as _sprep
for _set_name, _set in _rf["sets"].items():
    _shares = []
    for _poly in _set["polygons"]:
        _pts = _poly.get("exterior")
        if not _pts or len(_pts) < 3:
            continue
        _pg = _SPoly(_pts)
        if _pg.is_empty or _pg.area < 1.0:
            continue
        # 建筑集与其余五集同法（GE 可见格 11＝建筑）：该集
        # 多边形源自成图描摹的建筑轮廓，与 OSM 足迹系统性
        # 错位（首轮实现以 omap 521/522 足迹相交量测、得
        # 0.166——量错对象；引擎可见格实测大件 0.78–1.0，
        # 建筑在位。足迹级保真由 17 项 OSM 口径负责。）
        _tgt = _rf_target.get(_set_name)
        if _tgt is None:
            continue
        _pp2 = _sprep(_pg)
        _minx, _miny, _maxx, _maxy = _pg.bounds
        _c0 = max(0, int(_minx + 614.5) - 1)
        _c1 = min(NF - 1, int(_maxx + 614.5) + 1)
        _r0 = max(0, int(614.5 - _maxy) - 1)
        _r1 = min(NF - 1, int(614.5 - _miny) + 1)
        _hit = _tot = 0
        for _r in range(_r0, _r1 + 1):
            for _c in range(_c0, _c1 + 1):
                from shapely.geometry import Point as _SPt
                if _pp2.contains(_SPt(_c - 614.5, 614.5 - _r)):
                    _tot += 1
                    if GE[_r, _c] == _tgt:
                        _hit += 1
        _shares.append((round(_hit / max(_tot, 1), 3),
                        float(_pg.area)))
    if _shares:
        _w_hit = sum(s * a for s, a in _shares)
        _w_tot = sum(a for s, a in _shares)
        _big = [(s, a) for s, a in _shares if a >= 25.0]
        _rf_res[_set_name] = {
            "n": len(_shares),
            "area_weighted_share": round(_w_hit / max(_w_tot, 1e-9), 3),
            "objects_ge25m2": len(_big),
            "below_0.75_ge25": [s for s, a in _big if s < 0.75]}
_rf_ok = all(v["area_weighted_share"] >= 0.9
             and not v["below_0.75_ge25"]
             for v in _rf_res.values())
add("08b_west_window_objects_held",
    "西窗已核对象逐个守住：西带先验 406 对象格读 406 份"
    "额 ≥0.75；裁定面六集逐件落位——集面积加权份额 ≥0.9"
    " 且 ≥25 m² 件无低于 0.75 者。24 开口内对链定案的等"
    "级增量只记不判（openings_with_increase 入 evidence）"
    "——GPT 对西带 406 的关闭范围仅「规则执行＋来源标"
    "记」、等级本身待验证；以链定案为零线逐开口判增量"
    "即已废止的钉版零线（08a 记录项 territory），本轮"
    "实现一度误设为通过线、已按裁定原文改正（见报告"
    " §1 注）",
    {"openings_n": len(_per_open),
     "openings_with_increase": _open_fail,
     "openings_increase_total": sum(
         o["increased"] for o in _open_fail),
     "prior406_share_read_406": _prior_share,
     "ruling_faces": _rf_res},
    (_prior_share is None or _prior_share >= 0.75)
    and _rf_ok)


# ---------- 09/10 待勘（R4 口径：判级格逐格对账） ----------
_gnpz = glob.glob(os.path.join(RUN, "*-grading.npz"))
GZ = np.load(_gnpz[0]) if _gnpz else None
GG = GZ["G"] if GZ is not None else None
PRIOR = (GZ["PRIOR"].astype(bool)
         if GZ is not None and "PRIOR" in GZ.files else None)
pend = (GC == 9) & EXTM
if GG is not None:
    epend = (GG == 9) & EXTM
    ov = int((epend & pend).sum())
    nep = int(epend.sum())
    prec = ov / max(1, nep)
    dist9 = {str(int(k)): int(v) for k, v in
             zip(*np.unique(GG[pend], return_counts=True))}
    # R6：并集口径（待勘 ∪ 先验级）——伴生推定是定案的
    # 待勘去向之一，原始口径同记。
    if PRIOR is not None:
        union = (epend | PRIOR) & EXTM
        uov = int((union & pend).sum())
        uprec = uov / max(1, int(union.sum()))
    else:
        union, uov, uprec = epend, ov, prec
    add("09_pending_delta_accounted",
        "09(i) 终局一致度（end-state consistency，头条指标）："
        "待勘机制落位：引擎终局（待勘∪先验406）与参照链终局"
        "待勘重合率≥0.60（R6 并集口径；原始待勘口径同记；"
        "混合后段规则一致度与证据一致度，阶段对齐诊断见"
        "记录项 09_stage_alignment_record）",
        {"chain_pending_cells": int(pend.sum()),
         "engine_pending_cells": nep, "overlap_cells": ov,
         "precision_raw": round(prec, 3),
         "union_cells": int(union.sum()),
         "union_overlap": uov,
         "precision": round(uprec, 3),
         "recall_union": round(uov / max(1, int(pend.sum())), 3),
         "engine_grid_dist_on_chain_pending": dist9},
        int(union.sum()) > 0 and uprec >= 0.60)
else:
    add("09_pending_delta_accounted", "判级格缺失",
        {"engine_pending_cells": 0}, False)


# ---------- 09(ii) H 前原通道与 v11 待勘集的一致度（v6.64，
# GPT ledger-review (c)；改名与新增项同批落地） ----------
# 参照＝冻结 reference-pending-v2.npz 内 CODE∈{1,3}（旧 v11
# 待勘集，图体内 20,306 格；复核：pair/A/preH.npz 五数
# 21,721／0／14,780／27,247／20,306＝0.6804 逐数一致）。
# 注意：PENDING_V2 全集（CODE∈{1,2,3}，35,508 格）含 code 2
# 的 15,202 格 H 新增合格格，不属 v11 集；全集作参照会把
# precision 算成 0.6893，错口径。本项只用 CODE∈{1,3}。
# 五数映射（落改时复核）：H前待勘数＝preH_pending_cells；
# PRIOR数＝prior_cells（图体内 EXTM 口径，与其余四数同框）；
# 重叠数＝intersection_with_v11ref；并集数＝union_with_v11ref；
# 命中v11数＝hit_v11_cells（＝重叠数，六数并列供复算）。
# 09(i)（终局原式 0.4532 FAIL）原式照报，不隐藏；两值之差
# 不记作性能升降。迁移账 29,553＋589 只作来源注记，不进公式
# （v664-work/ruling-pile/ITEM-09-MIGRATION-LEDGER.json）。
_ref09 = np.load(os.path.join(HERE, "reference-pending-v2.npz"))
_v11_09 = np.isin(_ref09["CODE"], (1, 3)) & EXTM
if GZ is not None and "G_preH" in GZ.files:
    _gph09 = GZ["G_preH"]
    _ph09 = (_gph09 == 9) & EXTM
    _nph09 = int(_ph09.sum())
    _ov09 = int((_ph09 & _v11_09).sum())
    _un09 = int((_ph09 | _v11_09).sum())
    _pr09 = _ov09 / max(1, _nph09)
    _rc09 = _ov09 / max(1, int(_v11_09.sum()))
    _prc09 = int((PRIOR & EXTM).sum()) \
        if PRIOR is not None else 0
    add("09_preH_v11_consistency",
        "H 前原通道与 v11 待勘集的一致度 ≥0.60（GPT "
        "ledger-review (c)；公式与 0.60 线不变；R21 0.6833／"
        "final-strip2 0.6804 分代记录；09(i) 原式照报 FAIL，"
        "两值之差不记作性能升降）",
        {"preH_pending_cells": _nph09,
         "prior_cells": _prc09,
         "intersection_with_v11ref": _ov09,
         "union_with_v11ref": _un09,
         "hit_v11_cells": _ov09,
         "v11_ref_cells": int(_v11_09.sum()),
         "precision": round(_pr09, 4),
         "recall": round(_rc09, 4),
         "migration_ledger": {
             "prior_cells_original": 29553,
             "reclaimed_by_fullframe_H": 589,
             "source": "v664-work/ruling-pile/"
                       "ITEM-09-MIGRATION-LEDGER.json"
                       "（只作迁移账，不进公式）"}},
        _nph09 > 0 and _pr09 >= 0.60)
elif GZ is None:
    add("09_preH_v11_consistency", "判级格缺失",
        {"preH_pending_cells": 0}, False)
else:
    add("09_preH_v11_consistency",
        "缺 H 前快照：运行目录 *-grading.npz 无 G_preH"
        "（引擎未落盘；不回退到终局格冒充 H 前格）",
        {"preH_pending_cells": 0,
         "note": "G_preH 落盘待 orienteering_map.py 写盘处"
                 "接 grading_chain.compute() 返回的 grid_preH"},
        False)

# ---------- 09 阶段对齐一致度（v6.66 诊断记录项，无通过线） ----------
# 预声明（运行前定，见 v666-work/item4-stagealign/REPORT.md §0）：
# 头条指标仍为 09(i) 终局一致度、0.60 门不变；本项只记不判。
# 定义（与 v665-work/item09/analyze_item09.py 先验量测逐格同口径）：
# 参照＝v11 G_snap==9 ∧ EXTM（参照链 stage-D 快照待勘，Z 已载入，
# 不新读文件）；引擎侧纯待勘（不并 PRIOR，与先验量测一致）——
# 终局 (G==9)∧EXTM 与 H 前 (G_preH==9)∧EXTM 各报 precision/recall。
# 语义：证据阶段对齐的一致度；与 09(i) 之差＝参照链后段同化撤销/
# 新造与引擎后段规则（白门/G 清单/H 路由）的阶段差，不记性能升降。
# 先验值（v6.64 输出）：H 前 0.8805／终局 0.8094（REPORT-C §5）。
if GG is not None and "G_snap" in Z.files:
    _snap09 = (Z["G_snap"] == 9) & EXTM
    _nsnap09 = int(_snap09.sum())
    _ep09 = (GG == 9) & EXTM
    _eov09 = int((_ep09 & _snap09).sum())
    _ev09 = {
        "semantics": "stage-aligned consistency vs reference "
                     "stage-D snapshot pending; record-only, "
                     "no pass line; headline remains 09(i) "
                     "end-state consistency (gate 0.60)",
        "ref_stageD_pending_cells": _nsnap09,
        "engine_end_pending_cells": int(_ep09.sum()),
        "engine_end_overlap_stageD": _eov09,
        "engine_end_precision_vs_stageD":
            round(_eov09 / max(1, int(_ep09.sum())), 4),
        "engine_end_recall_vs_stageD":
            round(_eov09 / max(1, _nsnap09), 4),
    }
    if "G_preH" in GZ.files:
        _pp09 = (GZ["G_preH"] == 9) & EXTM
        _pov09 = int((_pp09 & _snap09).sum())
        _ev09["engine_preH_pending_cells"] = int(_pp09.sum())
        _ev09["engine_preH_overlap_stageD"] = _pov09
        _ev09["engine_preH_precision_vs_stageD"] = \
            round(_pov09 / max(1, int(_pp09.sum())), 4)
        _ev09["engine_preH_recall_vs_stageD"] = \
            round(_pov09 / max(1, _nsnap09), 4)
    else:
        _ev09["engine_preH_precision_vs_stageD"] = None
        _ev09["preH_note"] = "运行目录 *-grading.npz 无 G_preH，" \
                             "H 前口径缺席（公告，不回退终局格）"
    # 09(i) FP 中参照链 stage-D 曾待勘、后段撤销者份额（阶段差分解）
    _fp09 = _ep09 & ~pend
    _ev09["fp_vs_final_ref_cells"] = int(_fp09.sum())
    _ev09["fp_was_stageD_pending_revoked_cells"] = \
        int((_fp09 & _snap09).sum())
    _ev09["fp_revoked_share"] = round(
        int((_fp09 & _snap09).sum()) / max(1, int(_fp09.sum())), 4)
    _ev09["prior_cells_extm_not_unioned"] = \
        int((PRIOR & EXTM).sum()) if PRIOR is not None else 0
    add_record("09_stage_alignment_record",
               "阶段对齐一致度诊断（记录项、无通过线）：引擎"
               "H 前/终局纯待勘对参照链 stage-D 快照待勘"
               "（v11 G_snap==9∧EXTM）的 precision/recall；"
               "头条仍为 09(i) 终局一致度（0.60 门不变），"
               "两值之差不记作性能升降",
               _ev09)
else:
    add_record("09_stage_alignment_record",
               "阶段对齐一致度诊断（记录项、无通过线）",
               {"semantics": "stage-aligned consistency; "
                             "record-only, no pass line",
                "note": "判级格缺失或 v11 npz 无 G_snap，"
                        "本项缺席（公告，不判负）"})
G6 = np.load(f"{CHAIN}/full-grades-v6.npz")["G_final"]
cand = pend & (G6 == 9)
lab, nlab = ndimage.label(cand, structure=ONES)
sizes = ndimage.sum(cand, lab, range(1, nlab + 1)) if nlab else []
keep = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s <= 400])
cand_cells = int((cand & keep).sum())
if GG is not None:
    _cm = cand & keep
    stay = int((GG[_cm] == 9).sum())
    # R6：候选格被伴生推定转先验 406 的，按定案去向计入
    # 「已交代」——原始保持份额同记。
    conv = int(((GG[_cm] == 6) & PRIOR[_cm]).sum()) \
        if PRIOR is not None else 0
    dist10 = {str(int(k)): int(v) for k, v in
              zip(*np.unique(GG[_cm], return_counts=True))}
    add("10_grade_candidates_stay_pending",
        "GPT 裁定判级候选（重构集）在引擎判级格上保持待勘"
        "或按定案转先验 406 的份额 ≥0.50（R6 口径）",
        {"candidate_cells_reconstructed": cand_cells,
         "stay_pending_cells": stay,
         "stay_share_raw": round(stay / max(1, cand_cells), 3),
         "prior_converted_cells": conv,
         "stay_share": round((stay + conv) / max(1, cand_cells), 3),
         "engine_grid_class_dist": dist10},
        cand_cells > 0 and (stay + conv) / cand_cells >= 0.50)
else:
    add("10_grade_candidates_stay_pending", "判级格缺失",
        {"candidate_cells_reconstructed": cand_cells}, False)

# ---------- 11 停车场判级（第九轮起双读数） ----------
# 裁定二（Lijian 2026-11-28）：11/24 并报两数——场内
# 真实判级面/绿填格与 417 符号墨迹格。第八轮实测：
# 场内判级读数 83→461 的增量全是分隔带树位 417 环符
# 号的墨迹（环线绿被足迹众数读成判级格），不是判级
# 面回潮。归属判据：判级格连通簇 ≤30 格且簇内/簇缘
# 2.5 m 内有 omap 417 对象中心者记符号墨迹；其余记
# 真实判级格。通过线只对真实判级格（须为 0），旧总
# 数同记 evidence 留档。
_P417 = []
# measure_lib.load_omap 丢弃单点对象（417 点对象无几何入
# objs）——直接解析 omap XML 取 417 符号对象的首坐标。
try:
    import xml.etree.ElementTree as _ET417
    _root417 = _ET417.parse(OMAP).getroot()
    _ns417 = "{http://openorienteering.org/apps/mapper/xml/v2}"
    _ids417 = {s.get("id") for s in _root417.iter(f"{_ns417}symbol")
               if s.get("code") == "417"}
    for _o417 in _root417.iter(f"{_ns417}object"):
        if _o417.get("symbol") not in _ids417:
            continue
        _cd417 = _o417.find(f"{_ns417}coords")
        if _cd417 is None or not _cd417.text:
            continue
        _p417 = _cd417.text.strip().split(";")[0].split()
        if len(_p417) >= 2:
            _P417.append(M.native_to_stage(int(_p417[0]),
                                           int(_p417[1])))
except Exception:
    _P417 = []


_CLUSTER_STATS = []


def dual_reading(mask):
    """mask 内判级格 → (真实判级格, 417 墨迹格, 总数)。"""
    g = np.isin(GE, GRADE) & mask
    tot = int(g.sum())
    if tot == 0 or not _P417:
        return tot, 0, tot
    lab, n = ndimage.label(g, structure=ONES)
    ink = 0
    for i in range(1, n + 1):
        cells = np.argwhere(lab == i)
        dmin = 1e9
        for r, c in cells:
            E, N = c - 614.5, 614.5 - r
            for x, y in _P417:
                d = ((x - E) ** 2 + (y - N) ** 2) ** 0.5
                if d < dmin:
                    dmin = d
        _CLUSTER_STATS.append((len(cells), round(dmin, 1)))
        if len(cells) > 30:
            continue
        if dmin <= 2.5:
            ink += len(cells)
        elif os.environ.get("ORIMAP_DEBUG_DUAL"):
            _cen = cells.mean(axis=0)
            print(f"    [dual] 真格簇 {len(cells)} 格，簇心 stage "
                  f"({_cen[1] - 614.5:.0f},{614.5 - _cen[0]:.0f})，"
                  f"距最近 417 {dmin:.0f} m，格值 "
                  f"{sorted({int(GE[r, c]) for r, c in cells})}")
    return tot - ink, ink, tot


lotm = Z["LOT_MASK"] & EXTM
grade_true11, grade_ink11, grade_in_lots = dual_reading(lotm)
add("11_parking_lots_clean",
"18 个停车场对象内真实判级面/绿填格为 0（第九轮双读数："
"417 符号墨迹格单列、不计违格；旧总数留档）",
{"lot_mask_cells": int(lotm.sum()),
"grade_cells_in_lots": grade_in_lots,
"grade_cells_true": grade_true11,
"sym417_ink_cells": grade_ink11},
grade_true11 == 0)

# ---------- 12/13/16 带体 ----------
bt = json.load(open(f"{CHAIN}/pipeline_ledger.json"))[
"fix6_belt520_ruling"]["belts_table"]
belt_id = Z["BELT_ID"]
chain_exempt = np.isin(GC, (2, 3)) | Z["BLD"] | Z["RESERVED"]


def belt_violations(ids):
    tot_v = 0
    per = {}
    for i in ids:
        m = (belt_id == i) & ~chain_exempt
        v = int((GE[m] != 7).sum())
        if v:
            per[f"B{i:02d}"] = v
        tot_v += v
    return tot_v, per

# R5：「功能待判·不动」带按台账裁定豁免（暂不落 520）
_hold_ids = [int(b["bid"][1:]) for b in bt
             if "功能待判" in b["category"]]
v12, per12 = belt_violations(
    [i for i in range(1, 44) if i not in _hold_ids])
add("12_protected_belts_intact",
"登记带体 B01–B43 逐带符合现行裁定类别（应 520 格读橄榄，违格 0；"
"「功能待判·不动」带按裁定豁免）",
{"belts_checked": 43 - len([i for i in _hold_ids if i <= 43]),
"hold_exempt_belts": _hold_ids, "violations_total": v12,
"per_belt_nonzero": per12},
v12 == 0)
iso_ids = [int(b["bid"][1:]) for b in bt
if "隔离功能带" in b["category"]]
v13, per13 = belt_violations(iso_ids)
add("13_isolation_belts_read_520",
"已确认隔离带（55 条）非豁免格全读 520（残留非橄榄格 0）",
{"isolation_belts": len(iso_ids), "violations_total": v13,
"per_belt_nonzero": per13},
v13 == 0)
v16, per16 = belt_violations(range(89, 98))
n16 = int(((belt_id >= 89) & (belt_id <= 97)).sum())
add("16_display_beds_read_520",
"玫瑰园展示床 B89–B97 全格读 520",
{"total_cells": n16, "violations_total": v16,
"per_belt_nonzero": per16},
v16 == 0)

# ---------- 14/15 笔圈带 ----------
_body14 = Z["PEN1_BODY"]
_non14 = int((GE[_body14] != 7).sum())
add("14_pen_C1_dome_arc_520", "笔圈带体格全为 520",
    {"body_cells": int(_body14.sum()), "non_520_cells": _non14},
    _non14 == 0)
# 15：建筑豁免（规则修订：2026-12-01 按 Lijian 确认加建筑豁免，
# 与第 1/12/13 项同款）——带体格中读建筑灰（类 11）且格心确在
# 已落图建筑面内者按豁免计、不算违格；豁免格逐格列出。口径
# 说明：12/13 项的豁免走链 BLD 掩膜，而该掩膜不含本处建筑（裁
# 定面 platform_buildings 集的 RF 建筑面，PEN2∩BLD＝0 格），照
# 搬掩膜本项仍 FAIL；故本项的「已落图建筑面」取本代实际落图
# 建筑面集＝omap 521/522 对象 ∪ 裁定面侧车 platform_buildings
# 多边形——同一建筑面概念、按此建筑实际所在处取面。
from shapely.geometry import Point as _SPt15
from shapely.ops import unary_union as _uu15
_body15 = Z["PEN2_BODY"]
_bld_faces15 = [g for _cd in ("521", "522")
                for g in objs.get(_cd, [])]
for _poly in _rf["sets"]["platform_buildings"]["polygons"]:
    _pts = _poly.get("exterior")
    if _pts and len(_pts) >= 3:
        _bld_faces15.append(_SPoly(_pts))
_bld_u15 = _uu15([g.buffer(0) for g in _bld_faces15]) \
    if _bld_faces15 else None
_non15_cells = np.argwhere(_body15 & (GE != 7))
_exempt15 = []
_viol15 = 0
for _r, _c in _non15_cells:
    if GE[_r, _c] == 11 and _bld_u15 is not None and \
            _bld_u15.contains(_SPt15(_c - 614.5, 614.5 - _r)):
        _exempt15.append([round(float(_c - 614.5), 1),
                          round(float(614.5 - _r), 1)])
    else:
        _viol15 += 1
add("15_pen_C2_strip_520",
    "笔圈带体格全为 520（规则修订：2026-12-01 按 Lijian 确认加"
    "建筑豁免——读建筑灰且格心在已落图建筑面内者豁免，豁免格"
    "逐格列出）",
    {"body_cells": int(_body15.sum()),
     "non_520_cells": int(len(_non15_cells)),
     "building_exempt_cells": _exempt15,
     "violations_after_exemption": _viol15},
    _viol15 == 0)

# ---------- 17 交叉口盘黑像素 ----------
from shapely.ops import unary_union as _uu
road_geoms = list(objs.get("501", []))
# item15 NC-5：501 带分重/轻档足迹线（501.19/501.9），
# 仪器读路足迹须两档同读（量测订正，门不变）。
for _cd17 in ("501.19", "501.9", "501.3"):
    for g in objs.get(_cd17, []):
        road_geoms.append(g.buffer(2.0)
                          if _cd17 != "501.3" else g)
for g in objs.get("505.2", []):
    road_geoms.append(g.buffer(1.0))
road_u = _uu([g.buffer(0) for g in road_geoms]) if road_geoms else None
nodes = json.load(open(f"{CHAIN}/junctions.json"))["nodes"]
_sm = np.load(f"{CHAIN}/road_surface.npz")["steps"]
steps_mask = np.zeros((NF, NF), bool)
steps_mask[185:1045, 65:1165] = _sm
disc = np.zeros((NF, NF), bool)
gy, gx = np.mgrid[0:NF, 0:NF]
Exx = gx - 614.5
Nyy = 614.5 - gy
for n in nodes:
    cx, cy = n["centre_EN"]
    R = max(r["w"] for r in n["roads"]) / 2.0 + 1.5
    disc |= (Exx - cx) ** 2 + (Nyy - cy) ** 2 <= R ** 2
from shapely import contains_xy as _cxy
inside = _cxy(road_u, Exx, Nyy) if road_u is not None \
else np.zeros_like(disc)
reg = ndimage.binary_erosion(inside, iterations=1)
reg &= ~ndimage.binary_dilation(steps_mask, iterations=1)
regd = reg & disc
black_full = np.zeros((NF, NF), bool)
black_full[185:1045, 65:1165] = SAMP.max(axis=2) < 90
npx = int((black_full & regd).sum())
norm = npx * (4.0 / M.PX_PER_M) ** 2
lab17, nc17 = ndimage.label(black_full & regd, structure=ONES)
clusters = []
if nc17:
    szs = ndimage.sum(black_full & regd, lab17, range(1, nc17 + 1))
    cens = ndimage.center_of_mass(black_full & regd, lab17,
                                  range(1, nc17 + 1))
    for i, s in enumerate(szs):
        if s >= 9:
            cy17, cx17 = cens[i]
            clusters.append({"cells": int(s),
                             "EN": [round(cx17 - 614.5, 1),
                                    round(614.5 - cy17, 1)]})
clusters.sort(key=lambda c: -c["cells"])
# G4 修订：按符号来源验收。416 只查实际对象；建筑/墙/篱
# 各按自身符号查（园内口径，源＝冻结 OSM）；交叉口黑墨
# 降为可读性报告数（上方 norm/clusters），不作通过线。
_osm_frozen = json.load(open(os.path.join(
    HERE, "frozen-osm-r7.json")))
_nodes_f = {e["id"]: (e["lon"], e["lat"]) for e in _osm_frozen
            if e["type"] == "node"}


def _way_pts_f(e):
    if e.get("geometry"):
        return [M.latlon_to_stage(g["lat"], g["lon"])
                for g in e["geometry"]]
    _pp = []
    for _nid in e.get("nodes", []):
        if _nid in _nodes_f:
            _lo, _la = _nodes_f[_nid]
            _pp.append(M.latlon_to_stage(_la, _lo))
    return _pp


_PARKM = Z["PARK"]


def _inpark(E, N):
    _c = int(E + 614.5)
    _r = int(614.5 - N)
    return 0 <= _r < NF and 0 <= _c < NF and bool(_PARKM[_r, _c])


from shapely.geometry import LineString as _LSf
from shapely.geometry import Polygon as _PLf


def _line_cov_f(ways, geoms, tol=2.5):
    _h = _t = 0
    _gaps = []
    for _e in ways:
        _pts = _way_pts_f(_e)
        if len(_pts) < 2:
            continue
        _ln = _LSf(_pts)
        if not _inpark(_ln.centroid.x, _ln.centroid.y):
            continue
        _L = _ln.length
        _n = max(2, int(_L / 2) + 1)
        _hh = 0
        for _i in range(_n):
            _p = _ln.interpolate(_L * _i / (_n - 1))
            _t += 1
            if geoms and min(_p.distance(_g) for _g in geoms) <= tol:
                _hh += 1
                _h += 1
        if _n and _hh / _n < 0.5:
            _gaps.append({"way": _e["id"],
                          "cov": round(_hh / _n, 2),
                          "len_m": round(_L)})
    return (_h / max(_t, 1), _gaps)


_n416 = len(objs.get("416", []))
_bld_ways = []
for _e in _osm_frozen:
    if _e["type"] == "way" and "building" in _e.get("tags", {}):
        _pts = _way_pts_f(_e)
        if len(_pts) >= 4:
            _pg = _PLf(_pts)
            if _inpark(_pg.centroid.x, _pg.centroid.y):
                _bld_ways.append(_pg)
_bld_u = _uu([g.buffer(0) for g in
              objs.get("521", []) + objs.get("522", [])]) \
    if (objs.get("521") or objs.get("522")) else None
_bld_tot = sum(g.area for g in _bld_ways)
_bld_cov = (sum(g.intersection(_bld_u).area for g in _bld_ways)
            / max(_bld_tot, 1.0)) if _bld_u is not None else 0.0
_wall_ways = [_e for _e in _osm_frozen if _e["type"] == "way"
              and _e.get("tags", {}).get("barrier")
              in ("wall", "retaining_wall")]
_fence_ways = [_e for _e in _osm_frozen if _e["type"] == "way"
               and _e.get("tags", {}).get("barrier")
               in ("fence", "guard_rail", "handrail")]
_wall_cov, _wall_gaps = _line_cov_f(
    _wall_ways, objs.get("513.1", []) + objs.get("513", []))
_fence_cov, _fence_gaps = _line_cov_f(
    _fence_ways, objs.get("516", []))
add("17_symbol_source_acceptance",
"按符号来源验收：416 实际对象为 0；园内建筑 521/522 面"
"覆盖 ≥0.90；园内墙 513.1 采样覆盖 ≥0.90；园内篱 516 "
"逐条量覆盖、缺口逐条列名入册（密度遮蔽另记可读性数）",
{"n416_objects": _n416,
 "park_buildings_n": len(_bld_ways),
 "park_buildings_cov": round(_bld_cov, 3),
 "park_wall_cov": round(_wall_cov, 3), "wall_gaps": _wall_gaps,
 "park_fence_cov": round(_fence_cov, 3),
 "fence_gaps": _fence_gaps,
 "readability_junction_black_norm": round(norm, 1),
 "readability_clusters_ge9": clusters[:10]},
_n416 == 0 and _bld_cov >= 0.90 and _wall_cov >= 0.90)


# ---------- 18/19/20/21/22/28 道路探针 ----------
_recs = json.load(open(f"{ROOT}/test-output/qe-match/r108/map/"
"debug-roads.json"))
TF = (-15.35, -29.07, 45.34)


def _st_xy(x, y):
    a = math.radians(TF[0])
    return (x * math.cos(a) - y * math.sin(a) + TF[1],
x * math.sin(a) + y * math.cos(a) + TF[2])


def rec_stage(idx):
    return [_st_xy(x, y) for x, y in _recs[idx]["coords"]]


onA = {i: probe([rec_stage(i)], box=(20, 200, 30, 115))
for i in (34, 35, 46, 559)}
shA = {k: round(v[0] / max(1, v[1]), 3) for k, v in onA.items()}
add("18_circle_A_roads_complete",
"餐厅东/东北路网 4 条源记录中心线落路面率逐条 ≥0.75、合计 ≥0.88",
{"per_record_share": shA,
"samples": {k: v[1] for k, v in onA.items()}},
all(v >= 0.75 for v in shA.values())
and sum(v[0] for v in onA.values())
/ max(1, sum(v[1] for v in onA.values())) >= 0.88)

west = [way_stage(37405587), way_stage(358977446),
way_stage(358977447)]
onW = probe(west)
add("19_west_line_drawn", "西线三条 way 中心线落路面率 ≥0.85",
{"on": onW[0], "samples": onW[1],
"share": round(onW[0] / max(1, onW[1]), 3)},
onW[1] > 0 and onW[0] / onW[1] >= 0.85)

arc = [p for p in way_stage(253934816) if p[0] >= -15 and p[1] <= -105]
onE = probe([way_stage(253934815), arc])
add("20_east_line_drawn", "东线中心线落路面率 ≥0.85",
{"on": onE[0], "samples": onE[1],
"share": round(onE[0] / max(1, onE[1]), 3)},
onE[1] > 0 and onE[0] / onE[1] >= 0.85)

_glist = []
for _wid, _el in _ways.items():
    if "highway" not in _el.get("tags", {}):
        continue
    _pts = way_stage(_wid)
    if len(_pts) < 2:
        continue
    xs = [p[0] for p in _pts]
    ys = [p[1] for p in _pts]
    if max(xs) < -330 or min(xs) > -75 or max(ys) < -25 \
            or min(ys) > 135:
        continue
    _glist.append(_pts)
onG = probe(_glist, box=(-330, -75, -25, 135))
add("21_quarry_garden_path_density",
"采石场花园窗内全部 OSM 园路/台阶中心线落路面率 ≥0.85",
{"ways": len(_glist), "on": onG[0], "samples": onG[1],
"share": round(onG[0] / max(1, onG[1]), 3)},
onG[1] > 0 and onG[0] / onG[1] >= 0.85)

onT = {i: probe([rec_stage(i)], box=(-160, 200, -125, 115))
for i in (15, 27, 46, 183)}
shT = {k: round(v[0] / max(1, v[1]), 3) for k, v in onT.items()}
add("22_platform_through_roads_read",
"圈 B/C 通路在平台段保留路读法：逐条 ≥0.70、合计 ≥0.80",
{"per_record_share": shT},
all(v >= 0.70 for v in shT.values())
and sum(v[0] for v in onT.values())
/ max(1, sum(v[1] for v in onT.values())) >= 0.80)

onP = probe([rec_stage(233), rec_stage(232), rec_stage(236)],
box=(-160, -40, -50, 115))
abs_share = 1.0 - onP[0] / max(1, onP[1])
# G2 修订：逐路登记册（r6 平台路册 56 条保留处置逐条验
# 落图覆盖）＋吸收侧 3 条源记录（上方旧口径量测保留）。
_reg = json.load(open(os.path.join(HERE,
                                   "r6_roads_register.json")))
_reg_geoms_steps = objs.get("532.7", [])
# 第十四轮第 10 项：登记册中处置已按 Lijian 2026-11-29
# 裁定改为「实测梯段线」的台阶（r14_tread 标记），其落图
# 覆盖以 501.1 平台边线（梯段线）计，与 532.7 并列。
_reg_geoms_tread = objs.get("501.1", [])
_reg_geoms_road = []
for _cd in ("501.19", "501.9", "505.2", "506", "507", "505"):
    _reg_geoms_road += objs.get(_cd, [])
for _g in objs.get("501", []):
    if _g.geom_type in ("Polygon", "MultiPolygon"):
        _reg_geoms_road.append(_g.boundary)
_reg_fail = []
_reg_min = 1.0
_reg_surface = []
_faces501 = [_g for _g in objs.get("501", [])
             if _g.geom_type in ("Polygon", "MultiPolygon")]
for _r in _reg:
    _wid = _r["id"]
    _el = None
    for _e in _osm_frozen:
        if _e["type"] == "way" and _e["id"] == _wid:
            _el = _e
            break
    if _el is None:
        _reg_fail.append({"way": _wid, "cov": None,
                          "why": "冻结 OSM 无此 way"})
        continue
    _pts = _way_pts_f(_el)
    if len(_pts) < 2:
        continue
    _ln = _LSf(_pts)
    _ge = _reg_geoms_steps if _r["hw"] == "steps" \
        else _reg_geoms_road
    if _r["hw"] == "steps" and _r.get("r14_tread"):
        _ge = _reg_geoms_steps + _reg_geoms_tread
    _L = _ln.length
    _n = max(2, int(_L / 2) + 1)
    _hh = 0
    for _i in range(_n):
        _p = _ln.interpolate(_L * _i / (_n - 1))
        if _ge and min(_p.distance(_g) for _g in _ge) <= 2.5:
            _hh += 1
    _cov = _hh / max(_n, 1)
    if _cov < 0.5 and _r["hw"] != "steps":
        # 面内读数补全（第七轮）：整段落在 501 铺装面内者，
        # 连接以平面本身表达（平面吸收则），登记册「保留」
        # 的读法含此一种。基线三条 service 路（37405587、
        # 253934816、253934817）两轮均 100% 在面内。
        _in = 0
        for _i in range(_n):
            _p = _ln.interpolate(_L * _i / (_n - 1))
            if any(_p.within(_f) or _p.distance(_f) < 0.5
                   for _f in _faces501):
                _in += 1
        _share = _in / max(_n, 1)
        if _share >= 0.5:
            _reg_surface.append({"way": _wid, "hw": _r["hw"],
                                 "face_share": round(_share, 2)})
            _cov = _share
    _reg_min = min(_reg_min, _cov)
    if _cov < 0.5:
        _reg_fail.append({"way": _wid, "hw": _r["hw"],
                          "disp": _r["disp"],
                          "cov": round(_cov, 2)})
add("28_road_register_dispositions",
"逐路登记册：56 条平台路（保留处置：建筑入口连接 48＋"
"台阶连接 8）逐条落图覆盖 ≥0.5（线覆盖或 501 面内读"
"数）。吸收侧 3 条 r108 源记录只记不判——「平台内一律"
"吸收 ≥0.60」正是裁定②撤销的旧口径，该 3 条不在登记"
"册内；本轮其落线率 1.0（导航护栏保留所致），处置须"
"逐条补入登记册另裁（见报告 §7 未决账）",
{"register_n": len(_reg), "register_min_cov": round(_reg_min, 3),
 "register_fail": _reg_fail, "surface_read_ways": _reg_surface,
 "absorb_side_on_road": onP[0], "absorb_side_samples": onP[1],
 "absorb_side_share": round(abs_share, 3)},
not _reg_fail)

# ---------- 23 分隔带回退格 ----------
box23 = np.zeros((NF, NF), bool)
box23[645:805, 485:655] = True
R1 = box23 & (G9 == 2) & (GC == 7)
left23 = int((GE[R1]!= 2).sum())
add("23_lot_divider_belts_520",
"round11 新建带格全数回退铺装（引擎口径：读铺装色）",
{"r1_cells": int(R1.sum()), "r1_still_not_paved": left23},
left23 == 0)

# ---------- 24 成图场面 ----------
_lab = np.load(f"{ROOT}/test-output/qe-match/r116/labels_v3.npy")
_A24 = math.radians(15.35)
_C24, _S24 = math.cos(_A24), math.sin(_A24)
_FL = np.zeros((160, 170), np.int32)
for _i, _N in enumerate(range(-30, -190, -1)):
    for _j, _E in enumerate(range(-130, 40)):
        _dx, _dy = _E - (-29.07), _N - 45.34
        _fx = _dx * _C24 - _dy * _S24
        _fy = _dx * _S24 + _dy * _C24
        _px = min(max(int(round((_fx + 550) / 0.5)), 0), 2199)
        _py = min(max(int(round((430 - _fy) / 0.5)), 0), 1719)
        _FL[_i, _j] = _lab[_py, _px]
_pav = np.isin(_FL, (2, 3))
_lp, _nl = ndimage.label(_pav, structure=ONES)
_seed = _lp[85, 80]
_finlot = (_lp == _seed) & (np.arange(-30, -190, -1) <= -55)[:, None]
grade_finlot = 0
finlot_cells = int(_finlot.sum())
_finlot_mask = np.zeros_like(GE, dtype=bool)
for _i, _N in enumerate(range(-30, -190, -1)):
    for _j, _E in enumerate(range(-130, 40)):
        if _finlot[_i, _j]:
            r = int(round(614.5 - _N))
            c = int(round(_E + 614.5))
            _finlot_mask[r, c] = True
            if GE[r, c] in GRADE:
                grade_finlot += 1
grade_true24, grade_ink24, _gtot24 = dual_reading(_finlot_mask)
# 第十轮对账（见文件头 R10 段）：grade_finlot 的逐
# (E,N) 迭代计数与 _finlot_mask 的 distinct 格计数不
# 一致——(E,N)→(r,c) 映射在 .5 坐标上经 Python round
# （银行家舍入）折叠，12,224 个探针点只落 3,333 个
# distinct 格，迭代计数把同格命中重复计入（r9 实测
# 315＝101 distinct＋214 重复）。headline 总数改用
# distinct 口径（与双读数同源），迭代原数以
# grade_cells_iterative_raw 留档、差额以
# mapping_fold_duplicates 具名。
# ---------- 24 双域账（第十二轮固化，R12-24） ----------
# 冻结 fin 场界 F（上文旧口径）之外另立独立沥青域 A：
# asphalt_domain_qe.json 是 CoV 2022 正射分类提取侧车
# 的冻结件（证据产物本身，经同口径重算栅格逐格审核），
# 不是生产终渲的铺装面。三块 F∩A／F∖A／A∖F 分别枚举
# 记账；V＝格心落 omap 判级面、P＝纸面直读回（全图分
# 类后足迹众数，r11 主账同口径）、墨迹按格簇规则。
# R13-24（第十三轮 0(a) 订正）：V∧¬P 须按域分列——
# r12 报告把 155 置于 F∩A 段落后，实查 155 全在 F∖A
# （F∩A 的 V=0、V∧¬P=0）；A∖F 的 V∧¬P 本轮在 A∖F
# 枚举处同口径新算。各域验 V∧¬P≤V。判据不变。
_dual24 = {}
try:
    from collections import Counter as _Ctr24
    from shapely.geometry import Point as _Pt24
    from shapely.geometry import Polygon as _Pg24
    from shapely.ops import unary_union as _uu24
    from shapely.strtree import STRtree as _ST24
    _adoc24 = json.load(open(os.path.join(
        HERE, "asphalt_domain_qe.json")))
    _apolys24 = []
    for _cd24 in _adoc24["components"]:
        _pg = _Pg24(_cd24["pts"], _cd24.get("holes") or [])
        if _pg.is_valid and not _pg.is_empty:
            _apolys24.append(_pg)
    _A24u = _uu24(_apolys24)
    _faces24 = [g for _c in ("405", "406", "407", "408",
                             "409", "410")
                for g in objs.get(_c, [])]
    _ftree24 = _ST24(_faces24)

    def _vec24(E, N):
        _p = _Pt24(E, N)
        for _ix in _ftree24.query(_p):
            if _faces24[int(_ix)].contains(_p):
                return True
        return False

    _CLS24 = np.full(img.shape[:2], 15, np.int16)
    for _r0 in range(0, img.shape[0], 512):
        _CLS24[_r0:_r0 + 512] = classify_px(
            img[_r0:_r0 + 512])

    def _rb24(E, N):
        _x, _y = M.stage_to_px(E, N)
        _xi, _yi = int(round(_x)), int(round(_y))
        _votes = {}
        _cen = None
        for _dy in range(-2, 3):
            for _dx in range(-2, 3):
                _xs = min(max(_xi + _dx, 0), img.shape[1] - 1)
                _ys = min(max(_yi + _dy, 0), img.shape[0] - 1)
                _c = int(_CLS24[_ys, _xs])
                if _dx == 0 and _dy == 0:
                    _cen = _c
                if _c not in (14, 15):
                    _votes[_c] = _votes.get(_c, 0) + 1
        if not _votes:
            return _cen
        _mx = max(_votes.values())
        if _votes.get(_cen, 0) == _mx:
            return _cen
        return max(_votes, key=lambda k: _votes[k])

    _Es24 = list(range(-130, 40))
    _Ns24 = list(range(-30, -190, -1))
    _cells24 = []
    for _i, _N in enumerate(_Ns24):
        for _j, _E in enumerate(_Es24):
            if not _finlot[_i, _j]:
                continue
            _rb = _rb24(_E, _N)
            _cells24.append({
                "E": _E, "N": _N, "i": _i, "j": _j,
                "inA": bool(_A24u.contains(_Pt24(_E, _N))),
                "vec": _vec24(_E, _N), "rb": _rb,
                "grade_rb": _rb in GRADE})
    _gm24 = np.zeros((160, 170), bool)
    for _c24 in _cells24:
        if _c24["grade_rb"]:
            _gm24[_c24["i"], _c24["j"]] = True
    _lab24, _n24 = ndimage.label(_gm24, structure=ONES)
    _ink24 = set()
    for _ci in range(1, _n24 + 1):
        _cc = np.argwhere(_lab24 == _ci)
        if len(_cc) > 30:
            continue
        _dm = 1e9
        for _ii, _jj in _cc:
            for _x, _y in _P417:
                _dm = min(_dm, math.hypot(
                    _x - _Es24[_jj], _y - _Ns24[_ii]))
        if _dm <= 2.5:
            for _ii, _jj in _cc:
                _ink24.add((_Es24[_jj], _Ns24[_ii]))
    for _c24 in _cells24:
        _c24["ink"] = (_c24["E"], _c24["N"]) in _ink24 \
            and _c24["grade_rb"]
        _c24["ptrue"] = _c24["grade_rb"] and not _c24["ink"]
    _FA = [c for c in _cells24 if c["inA"]]
    _FnA = [c for c in _cells24 if not c["inA"]]
    _paperFA = [c for c in _FA if c["ptrue"]]
    _white24 = sum(1 for c in _paperFA if c["rb"] == 5)
    _canopy24 = 0
    _other24 = 0
    for _c24 in _paperFA:
        if _c24["rb"] == 5:
            continue
        if any(math.hypot(_x - _c24["E"], _y - _c24["N"])
               <= 3.0 for _x, _y in _P417):
            _canopy24 += 1
        else:
            _other24 += 1
    _vnp24 = [c for c in _cells24
              if c["vec"] and not c["grade_rb"]]
    _Fset24 = {(c["E"], c["N"]) for c in _cells24}
    _anf24 = 0
    _anfV24 = 0
    _anfVnP24 = 0
    _E0a, _N0a, _E1a, _N1a = _adoc24["window_stage"]
    for _E in range(int(_E0a), int(_E1a)):
        for _N in range(int(_N0a), int(_N1a)):
            if (_E, _N) in _Fset24:
                continue
            if _A24u.contains(_Pt24(_E, _N)):
                _anf24 += 1
                if _vec24(_E, _N):
                    _anfV24 += 1
                    if _rb24(_E, _N) not in GRADE:
                        _anfVnP24 += 1
    _dual24 = {
        "A_area_m2": round(float(_A24u.area), 1),
        "F_cells": len(_cells24),
        "FA_cells": len(_FA), "F_notA_cells": len(_FnA),
        "A_notF_cells": _anf24,
        "V_in_FA": sum(1 for c in _FA if c["vec"]),
        "V_in_F_notA": sum(1 for c in _FnA if c["vec"]),
        "V_in_A_notF": _anfV24,
        "V_in_A_total": sum(1 for c in _FA if c["vec"])
        + _anfV24,
        "P_true_in_FA": len(_paperFA),
        "paper_split_FA": {
            "white_road_read": _white24,
            "canopy_spill_read": _canopy24,
            "other": _other24},
        "P_true_in_F_notA": sum(1 for c in _FnA
                                if c["ptrue"]),
        "V_not_P": {
            "domain": "F",
            "n": len(_vnp24),
            "by_rb": {str(k): v for k, v in _Ctr24(
                c["rb"] for c in _vnp24).items()},
            "in_FA": sum(1 for c in _vnp24 if c["inA"]),
            "in_F_notA": sum(1 for c in _vnp24
                             if not c["inA"]),
            "in_A_notF": _anfVnP24,
            "in_A_total": sum(1 for c in _vnp24 if c["inA"])
            + _anfVnP24,
            "in_union": len(_vnp24) + _anfVnP24,
            "check_le_V": {
                "F": len(_vnp24) <= sum(
                    1 for c in _cells24 if c["vec"]),
                "FA": sum(1 for c in _vnp24 if c["inA"])
                <= sum(1 for c in _FA if c["vec"]),
                "F_notA": sum(1 for c in _vnp24
                              if not c["inA"])
                <= sum(1 for c in _FnA if c["vec"]),
                "A_notF": _anfVnP24 <= _anfV24,
                "A": sum(1 for c in _vnp24 if c["inA"])
                + _anfVnP24 <= sum(
                    1 for c in _FA if c["vec"]) + _anfV24,
                "union": len(_vnp24) + _anfVnP24 <= sum(
                    1 for c in _cells24 if c["vec"])
                + _anfV24}}}
except Exception as _e24:
    _dual24 = {"error": str(_e24)}

add("24_lot_boundary_tightened",
"成图停车场分量（N≤-55）内真实判级面/绿填格清零（第九轮"
"双读数：417 符号墨迹格单列、不计违格；旧总数留档）",
{"finlot_cells": finlot_cells,
"grade_cells_in_finlot": _gtot24,
"grade_cells_iterative_raw": grade_finlot,
"mapping_fold_duplicates": grade_finlot - _gtot24,
"mask_distinct_cells": int(_finlot_mask.sum()),
"grade_cells_true": grade_true24,
"sym417_ink_cells": grade_ink24,
"dual_domain": _dual24},
grade_true24 == 0)

# ---------- 25 排线（引擎线划口径） ----------
line_cells = 0
tot_cells = 0
for _i, _N in enumerate(range(-30, -190, -1)):
    for _j, _E in enumerate(range(-130, 40)):
        if not _finlot[_i, _j]:
            continue
        tot_cells += 1
        px = px_at(_E + 0.5, _N - 0.5)
        if px.max() < 120:
            line_cells += 1
add("25_lot_bay_lines_drawn",
"停车场面内有成线暗线划：场面格暗线格数报告",
{"finlot_cells": tot_cells, "darkline_cells_on_face": line_cells},
line_cells >= 300)


# ---------- 26 草坪白斑 ----------
_wh = GEc == 5
_wl, _nw = ndimage.label(_wh, structure=ONES)
_left = 0
for _k in range(1, _nw + 1):
    _m = _wl == _k
    _sz = int(_m.sum())
    if _sz < 15:
        continue
    _dil = ndimage.binary_dilation(_m, iterations=2) & ~_m
    _nb = GEc[_dil]
    if len(_nb) == 0 or (_nb == 1).mean() < 0.55:
        continue
    _ys, _xs = np.nonzero(_m)
    _bb = (_xs.min() - 550, _xs.max() - 550, 430 - _ys.max(),
           430 - _ys.min())
    if (-140 <= _bb[0] and _bb[1] <= 0 and 300 <= _bb[2]
            and _bb[3] <= 400) or (90 <= _bb[0] and _bb[1] <= 260
                                   and -160 <= _bb[2]
                                   and _bb[3] <= 180):
        _left += _sz
add_record("26_lawn_white_patches_cleared",
"结构代理试验否决关闭（记录项）：以结构代理剔除草坪单"
"元内白斑的方案两版实测误剔真实林地 90k–130k 格、正式"
"否决；残量地面身份转实勘待核（实勘包 S-26），本项逐"
"轮量测残量入册、不判通过",
{"embedded_white_left_m2": _left, "before_m2": 1128,
 "survey_ref": "r7-survey-pack.md S-26"})

# ---------- 27 等高线可见度 ----------
x0, y1 = M.stage_to_px(-545, 168.75)
x1, y0 = M.stage_to_px(-415, 328.75)
bx = (int(min(x0, x1)), int(min(y0, y1)), int(max(x0, x1)),
int(max(y0, y1)))
win = img[bx[1]:bx[3], bx[0]:bx[2]].reshape(-1, 3)
_t27 = np.array((176, 124, 74))
c27 = int((np.abs(win - _t27).max(axis=1) <= 25).sum())
norm27 = c27 * (8.0 / M.PX_PER_M) ** 2
add("27_contour_visibility",
"西窗等高线深棕近色像素 ≥ v10 同窗 3 倍且 ≥10,000（SS8 归一口径）",
{"contour_px_engine_raw": c27,
"normalised_to_ss8": round(norm27),
"v10_same_window": 2038},
norm27 >= 10000 and norm27 >= 3 * 2038)

# ---------- 29 场内无绿填 ----------
green_lots = int((np.isin(GE, (7, 4)) & lotm).sum())
fringe = (Z["PEN2_BODY"] | (belt_id == 39)) & lotm
fr_olive = int((GE[fringe] == 7).sum())
# R8：链定案自身为 520 的格（裁定面落位）与 fin 场面掩
# 膜冲突，引擎从链——排除并计数，其余仍逐格计违。
_chain_olive = (GC == 7)
_excl29 = int((np.isin(GE, (7, 4)) & lotm & ~fringe
               & _chain_olive).sum())
green_outside = int((np.isin(GE, (7, 4)) & lotm & ~fringe
                     & ~_chain_olive).sum())
add("29_parking_lots_no_green_fill",
"18 场内部 520/床类格逐场为 0（具名例外格保持 520；"
"链定案 520 格按 R8 排除并计数）",
{"green_cells_in_lots_total": green_lots,
"outside_exception": green_outside,
"excluded_chain_ruling_cells": _excl29,
"fringe_cells": int(fringe.sum()), "fringe_still_520": fr_olive},
green_outside == 0)

# ---------- 30 平台台沿线 501.1（常设回归项） ----------
# 第七轮平台增量二登记：平台区台阶缝/铺装边缘线＝
# ISSprOM 501.1，不得用 105.2（r6 误用纠正）。口径：
# omap 中 501.1 对象 ≥1 且 105.2 对象＝0（符号 code 直查
# omap XML 的 symbol 表与 object 引用）。
import xml.etree.ElementTree as _ET30
_tr30 = _ET30.parse(OMAP)
_ns30 = "{http://openorienteering.org/apps/mapper/xml/v2}"
_id2code30 = {}
for _s in _tr30.getroot().iter(_ns30 + "symbol"):
    if _s.get("code"):
        _id2code30[_s.get("id")] = _s.get("code")
_n5011 = _n1052 = 0
_tag5011 = {}
for _o in _tr30.getroot().iter(_ns30 + "object"):
    _c = _id2code30.get(_o.get("symbol"))
    if _c == "501.1":
        _n5011 += 1
        # 第十四轮起分报：501.1 按 finch 标签拆账（平台边
        # platform_edge／排线 parking_tick／行边
        # parking_row_edge／其他），排线已按 Lijian
        # 2026-11-29 裁定全删、恒须为 0。
        _tg30 = None
        _tags30 = _o.find(_ns30 + "tags")
        if _tags30 is not None:
            for _t30 in _tags30.iter(_ns30 + "t"):
                if _t30.get("k") == "finch":
                    _tg30 = _t30.text
        _tag5011[_tg30] = _tag5011.get(_tg30, 0) + 1
    elif _c == "105.2":
        _n1052 += 1
add("30_platform_edges_5011",
"平台台沿线落符 501.1（常设项）：omap 501.1 对象 ≥1 且 "
"105.2 对象＝0；第十四轮起分报标签账且 parking_tick＝0"
"（排线全删，Lijian 2026-11-29 裁定）",
{"omap_5011_objects": _n5011, "omap_1052_objects": _n1052,
 "omap_5011_by_tag": {str(k): v for k, v in
                      sorted(_tag5011.items(),
                             key=lambda kv: str(kv[0]))},
 "parking_tick_objects": _tag5011.get("parking_tick", 0)},
_n5011 >= 1 and _n1052 == 0
and _tag5011.get("parking_tick", 0) == 0)

# ---------- 31 岛体对象守恒（第十二轮常设项） ----------
# GPT 第十一轮审阅③固化：主检查在引擎 organize 归属层
# （身份界/绘制界分开处、账本 *-island-ledger.json），
# 本项是终端复核——以账本 14 个源岛 ID 为起点逐个交代
# 去向：独立导出（omap parking_island 对象以质心 ≤2 m
# ＋面积双核匹配；三个岛同为 24.9 m²，只比面积会漏错
# 配）／并入对象（被其他面对象 ≥95% 覆盖、具名）／裁
# 出图框（引擎帧交集为空）／裁定省略（收集面积门等常
# 设判据、账本具名）。已收集却无去向、或被收集重叠门
# 无具名理由丢弃 → 报警 FAIL。第十一轮首版 14→9 中间
# 产物为回归反例：诊断渲 ORIMAP_R12_ISLAND_SRC=
# asphalt 复现其收集判据，本项必须在其产物上报警。
try:
    import glob as _g31
    import xml.etree.ElementTree as _ET31
    from shapely.geometry import Polygon as _Pg31
    from shapely.geometry import box as _box31
    _led31 = _g31.glob(os.path.join(
        RUN, "*-island-ledger.json"))
    _alarms31 = []
    _fates31 = {}
    _src31 = []
    _nexp31 = 0
    if not _led31:
        _alarms31.append("守恒账本缺失")
    else:
        _doc31 = json.load(open(_led31[0]))
        _src31 = _doc31["islands"]
        _hw31 = _doc31["frame"]["half_w"]
        _hh31 = _doc31["frame"]["half_h"]
        _root31 = _ET31.parse(OMAP).getroot()
        _ns31 = "{http://openorienteering.org/apps/mapper/xml/v2}"
        _sym31 = {s.get("id"): (s.get("code"), s.get("type"))
                  for s in _root31.iter(_ns31 + "symbol")}
        _areas31 = []
        for _o31 in _root31.iter(_ns31 + "object"):
            _sid31 = _o31.get("symbol")
            if _sid31 not in _sym31:
                continue
            _code31, _typ31 = _sym31[_sid31]
            if _typ31 not in ("4", "16"):
                continue
            _tg31 = None
            _tags31 = _o31.find(_ns31 + "tags")
            if _tags31 is not None:
                for _t31 in _tags31.iter(_ns31 + "t"):
                    if _t31.get("k") == "finch":
                        _tg31 = _t31.text
            _cd31 = _o31.find(_ns31 + "coords")
            if _cd31 is None or not _cd31.text:
                continue
            _subs31 = []
            _cur31 = []
            for _seg31 in _cd31.text.split(";"):
                _seg31 = _seg31.strip()
                if not _seg31:
                    continue
                _p31 = _seg31.split()
                if len(_p31) < 2:
                    continue
                _cur31.append(M.native_to_stage(
                    int(_p31[0]), int(_p31[1])))
                _fl31 = int(_p31[2]) if len(_p31) >= 3 else 0
                if _fl31 & 2:
                    _subs31.append(_cur31)
                    _cur31 = []
            if len(_cur31) >= 2:
                _subs31.append(_cur31)
            if not _subs31 or len(_subs31[0]) < 4:
                continue
            try:
                _gobj31 = _Pg31(
                    _subs31[0],
                    [h for h in _subs31[1:] if len(h) >= 4])
            except Exception:
                continue
            if not _gobj31.is_empty:
                _areas31.append((_code31, _tg31, _gobj31))
        _isl31 = [a for a in _areas31
                  if a[1] == "parking_island"]
        _frame31 = _box31(-_hw31, -_hh31, _hw31, _hh31)
        # 第十三轮 0(d) 补强：跨快照追踪键（源关系/成
        # 员 ID 优先、几何指纹次之、顺序号仅显示）；父
        # 场未替换而沿用旧交叠值的岛标「本轮未重测」。
        _track31 = {}
        _notremeas31 = []
        _rec_by_id31 = {r["id"]: r for r in _src31}
        for _rec31 in _src31:
            _iid0 = _rec31["id"]
            _srcv = _rec31.get("src") or {}
            if _srcv.get("relation_id") is not None:
                _track31[_iid0] = (
                    f"rel{_srcv.get('relation_id')}/"
                    f"m{_srcv.get('member_refs')}")
            elif _rec31.get("geom_fingerprint"):
                _track31[_iid0] = (
                    f"fp:{_rec31['geom_fingerprint']}")
            else:
                _track31[_iid0] = "ordinal_only"
            if "new_overlap_remeasured" in _rec31:
                _fl_nr = (not _rec31[
                    "new_overlap_remeasured"]) and \
                    _rec31.get("new_overlap") is not None
            else:
                _fl_nr = (
                    _rec31.get("parent_replaced") is False) \
                    and _rec31.get("new_overlap") is not None
            if _fl_nr:
                _notremeas31.append(_iid0)
        # 第一遍：收集去向/裁框先行裁定，余者备导出匹配
        _stage31 = {}
        _pend31 = []
        for _rec31 in _src31:
            _iid31 = _rec31["id"]
            _col31 = _rec31.get("collect") or {}
            _fate31 = _col31.get("fate")
            if _fate31 == "skipped_area_gate":
                _fates31[_iid31] = "omitted_by_gate"
                continue
            if _fate31 != "collected":
                _alarms31.append(
                    f"{_iid31}: 收集去向={_fate31}"
                    f"（无裁定/并入记录，静默丢失）")
                _fates31[_iid31] = "UNRESOLVED"
                continue
            _sg31 = _col31.get("simp_geom")
            _sp31 = None
            if _sg31 and len(_sg31) >= 4:
                try:
                    _sp31 = _Pg31(_sg31)
                except Exception:
                    _sp31 = None
            if _sp31 is not None and not _sp31.intersects(
                    _frame31):
                _fates31[_iid31] = "clipped_out_of_frame"
                continue
            _st31 = None
            if _sp31 is not None:
                _st31 = _Pg31([M.engine_to_stage(_x, _y)
                               for _x, _y in
                               _sp31.exterior.coords])
            _stage31[_iid31] = _st31
            _pend31.append(_iid31)
        # 导出匹配：一对一贪心指派（质心距升序；同一导
        # 出对象不得被两岛共认领）——第十三轮 0(d)。
        _pairs31 = []
        for _iid31 in _pend31:
            _st31 = _stage31[_iid31]
            if _st31 is None:
                continue
            for _oi31, (_c31, _t31, _g31b) in \
                    enumerate(_isl31):
                if abs(_g31b.area - _st31.area) \
                        <= max(2.0, 0.15 * _st31.area):
                    _d31 = _g31b.centroid.distance(
                        _st31.centroid)
                    if _d31 <= 2.0:
                        _pairs31.append((_d31, _iid31, _oi31))
        _pairs31.sort(key=lambda _p: (_p[0], _p[1], _p[2]))
        _assigned31 = {}
        _used_obj31 = set()
        for _d31, _iid31, _oi31 in _pairs31:
            if _iid31 in _assigned31 or _oi31 in _used_obj31:
                continue
            _assigned31[_iid31] = _oi31
            _used_obj31.add(_oi31)
        for _iid31 in _pend31:
            if _iid31 in _assigned31:
                _fates31[_iid31] = "exported_independent"
                _nexp31 += 1
                continue
            _st31 = _stage31[_iid31]
            _col31 = (_rec_by_id31[_iid31].get("collect")
                      or {})
            _cov31 = None
            if _st31 is not None:
                for _c31, _t31, _g31b in _areas31:
                    if _t31 == "parking_island":
                        continue
                    if _g31b.intersection(_st31).area \
                            >= 0.95 * _st31.area:
                        _cov31 = f"{_c31}/{_t31}"
                        break
            # 并入销账（第十三轮 0(d)）：「被覆盖 ≥95%」
            # 只算并入候选；销账须账本具名合并记录——目
            # 标与覆盖对象一致＋明确合并操作＋相容身份
            # （铺装）。无记录不得据覆盖销账。
            _mt31 = _col31.get("merge_target")
            _mo31 = _col31.get("merge_operation")
            _mi31 = _col31.get("merge_identity")
            if _cov31 and _mt31 == _cov31 and _mo31 \
                    and _mi31 == "paved":
                _fates31[_iid31] = f"merged_into:{_cov31}"
                continue
            if _cov31:
                _fates31[_iid31] = \
                    "merge_candidate_unconfirmed"
                _alarms31.append(
                    f"{_iid31}: 被 {_cov31} 覆盖 ≥95% 仅为"
                    f"并入候选，账本无具名合并记录（目标＋"
                    f"操作＋相容身份），不得销账")
                continue
            _alarms31.append(
                f"{_iid31}: 已收集但 omap 无独立对象、"
                f"无并入覆盖、无裁框记录")
            _fates31[_iid31] = "UNRESOLVED"
    add("31_island_conservation",
    "岛体对象守恒（第十二轮常设，第十三轮 0(d) 补强：终"
    "端匹配一对一、覆盖 ≥95% 只算并入候选、销账须具名"
    "合并记录）：源岛逐 ID 有终端去向（独立导出＝质心"
    "+面积双核／并入具名／裁出图框／裁定省略），无声丢"
    "失＝报警",
    {"source_islands": len(_src31),
     "exported_independent": _nexp31,
     "cross_edge_review": [
         r["id"] for r in _src31
         if r.get("cross_edge_review")],
     "fates": _fates31, "alarms": _alarms31,
     "tracking": _track31,
     "new_overlap_not_remeasured": _notremeas31},
    not _alarms31 and len(_src31) > 0)
except Exception as _e31:
    add("31_island_conservation",
        "岛体对象守恒（第十二轮常设）",
        {"error": str(_e31)}, False)

# ---------- 32 面格覆盖率＋环带泄漏（第十九轮常设） ----------
try:
    _ev32 = {}
    _CLS32 = ((1, "lawn401"), (5, "405"), (6, "406"),
              (8, "408"), (9, "pending"), (10, "410"))
    for _c32, _nm32 in _CLS32:
        _m32 = (GG == _c32) & EXTM
        _n32 = int(_m32.sum())
        _hit32 = int((_m32 & (GE == _c32)).sum())
        _dist32 = ndimage.distance_transform_edt(GG == _c32)
        _band32 = _m32 & (_dist32 <= 2.5)
        _leak32 = _band32 & (GE != _c32)
        _ev32[_nm32] = {
            "cells": _n32, "read_own": _hit32,
            "coverage": round(_hit32 / max(1, _n32), 4),
            "band_cells": int(_band32.sum()),
            "band_leak": int(_leak32.sum()),
            "leak_to_406": int((_leak32 & (GE == 6)).sum())}
    _W32 = np.zeros((NF, NF), bool)
    _W32[450:680, 280:480] = True
    _wm32 = (GG == 9) & _W32 & EXTM
    _wn32 = int(_wm32.sum())
    _whit32 = int((_wm32 & (GE == 9)).sum())
    _ev32["pending_window"] = {
        "cells": _wn32, "read_own": _whit32,
        "coverage": round(_whit32 / max(1, _wn32), 4),
        "window": "rows 450:680, cols 280:480（r18 诊断口径）"}
    if GZ is not None and "IDG" in GZ:
        _idg32 = GZ["IDG"].astype(bool) & EXTM \
            & ~np.isin(GG, (1, 5, 6, 8, 9, 10))
        _in32 = int(_idg32.sum())
        if _in32 == 0:
            _ev32["identity_green_ground"] = {
                "note": "IDG 源格总量仅 %d 格（compute 时点"
                        "身份面尚未建成——身份层在组织后段才"
                        "生成），过滤后 0 格，身份面覆盖率缺"
                        "测、不判负（第十九轮实测订正）"
                        % int(GZ["IDG"].astype(bool).sum())}
        else:
            _ihit32 = int((_idg32 & (GE == 6)).sum())
            _ev32["identity_green_ground"] = {
                "cells": _in32, "read_406": _ihit32,
                "coverage": round(_ihit32 / max(1, _in32), 4)}
    else:
        _ev32["identity_green_ground"] = {
            "note": "npz 无 IDG（第十九轮前产物），身份面"
                    "覆盖率缺测、不判负"}
    # 整片零可见统计（GPT 第十八轮审阅加严）：待勘分量
    # 逐片读蓝——整片读不到蓝的按来源（PROV）×面积档
    # 汇总，仍不可见者具名；西窗大片逐片列读数（诊断
    # 点名片按格数对位）。
    _pm32 = (GG == 9) & EXTM
    _lab32, _nb32 = ndimage.label(
        _pm32, structure=np.ones((3, 3), int))
    _sizes32 = ndimage.sum(_pm32, _lab32,
                           range(1, _nb32 + 1)) if _nb32 else []
    _blue32 = ndimage.sum(GE == 9, _lab32,
                          range(1, _nb32 + 1)) if _nb32 else []
    _prov32 = GZ["PROV"] if (GZ is not None
                             and "PROV" in GZ) else None
    _BANDS32 = ((0, 9, "<10"), (10, 49, "10-49"),
                (50, 199, "50-199"), (200, 10 ** 9, ">=200"))
    _mat32 = {}
    _named32 = []
    _winbig32 = []
    for _j32 in range(1, _nb32 + 1):
        _n32b = int(_sizes32[_j32 - 1])
        _b32 = int(_blue32[_j32 - 1])
        _cm32 = (_lab32 == _j32)
        _pv32 = -1
        if _prov32 is not None:
            _vals32, _cts32 = np.unique(
                _prov32[_cm32], return_counts=True)
            _pv32 = int(_vals32[int(np.argmax(_cts32))])
        _band32b = next(_lb for _lo, _hi, _lb in _BANDS32
                        if _lo <= _n32b <= _hi)
        _key32 = f"PROV{_pv32}/{_band32b}"
        _e32 = _mat32.setdefault(
            _key32, {"patches": 0, "invisible_patches": 0,
                     "invisible_cells": 0})
        _e32["patches"] += 1
        _ys32, _xs32 = np.where(_cm32)
        _cen32 = [round(float(_xs32.mean()) - 614.5, 1),
                  round(614.5 - float(_ys32.mean()), 1)]
        if _b32 == 0:
            _e32["invisible_patches"] += 1
            _e32["invisible_cells"] += _n32b
            if _n32b >= 5:
                _named32.append({"cells": _n32b,
                                 "prov": _pv32,
                                 "centroid_EN": _cen32})
        if 450 <= _ys32.mean() < 680 and 280 <= _xs32.mean() < 480 \
                and _n32b >= 50:
            _cov32 = {}
            for _g32, _cnt32 in zip(
                    *np.unique(GE[_cm32], return_counts=True)):
                if int(_g32) != 9:
                    _cov32[str(int(_g32))] = int(_cnt32)
            _top32 = dict(sorted(
                _cov32.items(), key=lambda kv: -kv[1])[:3])
            _winbig32.append({
                "cells": _n32b, "centroid_EN": _cen32,
                "read_blue": _b32,
                "read_blue_rate": round(_b32 / _n32b, 3),
                "top_cover_GE": _top32})
    _named32.sort(key=lambda d: -d["cells"])
    _winbig32.sort(key=lambda d: -d["cells"])
    _ev32["pending_patch_visibility"] = {
        "patches_total": int(_nb32),
        "by_prov_band": _mat32,
        "fully_invisible_named_ge5": _named32[:40],
        "window_big_patches": _winbig32,
        "note": "GE 口径（PNG 足迹众数读回）；整片零可见"
                "＝该分量无一格读回浅蓝"}
    add("32_face_cell_coverage",
        "面格覆盖率＋环带泄漏（第十九轮常设）：逐类源格"
        "读回本类色的比例＋距异类格 ≤2.5 m 的环带内读成"
        "异类色的格数＋待勘整片零可见统计（按 PROV 来源"
        "×面积档，仍不可见者具名）；通过线只立待勘——"
        "西窗与全幅覆盖率均 ≥0.90（其余类只入 evidence "
        "跟踪）",
        _ev32,
        _ev32["pending"]["coverage"] >= 0.90
        and _ev32["pending_window"]["coverage"] >= 0.90)
except Exception as _e32:
    add("32_face_cell_coverage",
        "面格覆盖率＋环带泄漏（第十九轮常设）",
        {"error": str(_e32)}, False)

# ---------- 32b 待勘可绘域读蓝率（第二十轮，GPT 第十九轮审阅裁定） ----------
# 32 原式保留（全部登记待勘格为分母、0.90 线、FAIL 照报）；
# 本项另立「可绘域」口径作绘制质量验收：豁免掩膜只用冻结几何
# 生成——omap 501 铺装面、501.19 重交通路（符号足迹 4 m→缓冲
# 2.0 m）、505.2 土路（足迹 2 m→缓冲 1.0 m）、521/522 建筑、
# 裁定床面（ruling-faces 侧车 olive520＋platform_olive520 两
# 集＋omap 520）——格心落入即豁免（与 08b 同一格足迹口径），
# 不许按 PNG 读色删分母；边界争票/抗锯齿/细碎面/读绿/未归因
# 格全留分母。通过线：全幅与西窗可绘域读蓝率均 ≥0.90。归因
# 优先级（仅记账）：建筑＞裁定床面＞铺装面＞重交通路＞土路。
try:
    from shapely.geometry import Point as _Pt32b
    from shapely.ops import unary_union as _uu32b0
    from shapely.prepared import prep as _prep32b

    def _fix32b(g):
        # OMAP/侧车偶有自交几何：并集/缓冲前先修复，避免
        # TopologyException（side location conflict）
        if g is None or g.is_empty:
            return None
        if not g.is_valid:
            g = g.buffer(0)
            if g is None or g.is_empty:
                return None
        return g

    def _uu32b(gs):
        gs = [g for g in (_fix32b(g) for g in gs) if g is not None]
        if not gs:
            return None
        u = _fix32b(_uu32b0(gs))
        return u

    _srcs32b = []
    _bld32b = [g for _cd in ("521", "522") for g in objs.get(_cd, [])]
    if _bld32b:
        _srcs32b.append(("building521_522", _uu32b(_bld32b)))
    _bed32b = list(objs.get("520", []))
    for _sn32b in ("olive520", "platform_olive520"):
        for _poly32b in _rf["sets"][_sn32b]["polygons"]:
            _pts32b = _poly32b.get("exterior")
            if _pts32b and len(_pts32b) >= 3:
                _pg32b = _SPoly(_pts32b,
                                _poly32b.get("interiors") or [])
                if not _pg32b.is_empty:
                    _bed32b.append(_pg32b)
    if _bed32b:
        _srcs32b.append(("ruling_bed520", _uu32b(_bed32b)))
    _pv32b = [g for g in objs.get("501", [])
              if g.geom_type in ("Polygon", "MultiPolygon")]
    if _pv32b:
        _srcs32b.append(("paved501", _uu32b(_pv32b)))
    _hr32b = [g.buffer(2.0)
              for _cd32 in ("501.19", "501.9")
              for g in objs.get(_cd32, [])]
    if _hr32b:
        _srcs32b.append(("road50119_buf2m", _uu32b(_hr32b)))
    _pt32b = [g.buffer(1.0) for g in objs.get("505.2", [])]
    if _pt32b:
        _srcs32b.append(("path5052_buf1m", _uu32b(_pt32b)))
    _srcs32b = [(nm, u) for nm, u in _srcs32b if u is not None]
    _prep32s = [(nm, _prep32b(u)) for nm, u in _srcs32b]
    _pm32b = (GG == 9) & EXTM
    _ex32b = np.zeros((NF, NF), bool)
    _bysrc32b = {}
    _ys32x, _xs32x = np.where(_pm32b)
    for _r32x, _c32x in zip(_ys32x, _xs32x):
        _ptx = _Pt32b(_c32x - 614.5, 614.5 - _r32x)
        for _nm32x, _pp32x in _prep32s:
            if _pp32x.contains(_ptx):
                _ex32b[_r32x, _c32x] = True
                _bysrc32b[_nm32x] = _bysrc32b.get(_nm32x, 0) + 1
                break
    _draw32b = _pm32b & ~_ex32b
    _dn32b = int(_draw32b.sum())
    _dh32b = int((_draw32b & (GE == 9)).sum())
    _W32b = np.zeros((NF, NF), bool)
    _W32b[450:680, 280:480] = True
    _dwn32b = int((_draw32b & _W32b).sum())
    _dwh32b = int((_draw32b & _W32b & (GE == 9)).sum())
    # 可绘域内整片零可见待勘片（有可绘面积、读蓝为 0）：
    # 逐片具名，优先标注已入实勘包者（西窗＝S-R18-4 覆盖范围）。
    _lab32b, _nb32b = ndimage.label(
        _draw32b, structure=np.ones((3, 3), int))
    _sz32b = ndimage.sum(_draw32b, _lab32b,
                         range(1, _nb32b + 1)) if _nb32b else []
    _bl32b = ndimage.sum(GE == 9, _lab32b,
                         range(1, _nb32b + 1)) if _nb32b else []
    _prov32b = GZ["PROV"] if (GZ is not None
                              and "PROV" in GZ) else None
    _inv32b = []
    for _j32b in range(1, _nb32b + 1):
        if int(_bl32b[_j32b - 1]) != 0:
            continue
        _cm32b = (_lab32b == _j32b)
        _yy32b, _xx32b = np.where(_cm32b)
        _cen32b = [round(float(_xx32b.mean()) - 614.5, 1),
                   round(614.5 - float(_yy32b.mean()), 1)]
        _pv32b = -1
        if _prov32b is not None:
            _v32b, _ct32b = np.unique(_prov32b[_cm32b],
                                      return_counts=True)
            _pv32b = int(_v32b[int(np.argmax(_ct32b))])
        _inv32b.append({
            "cells": int(_sz32b[_j32b - 1]), "prov": _pv32b,
            "centroid_EN": _cen32b,
            "in_survey_pack_S_R18_4_west_window": bool(
                450 <= _yy32b.mean() < 680
                and 280 <= _xx32b.mean() < 480)})
    _inv32b.sort(key=lambda d: -d["cells"])
    _ev32b = {
        "pending_cells_total": int(_pm32b.sum()),
        "exempt_cells": int(_ex32b.sum()),
        "exempt_by_source": _bysrc32b,
        "drawable_cells": _dn32b, "drawable_read_blue": _dh32b,
        "drawable_rate_full": round(_dh32b / max(1, _dn32b), 4),
        "drawable_cells_window": _dwn32b,
        "drawable_read_blue_window": _dwh32b,
        "drawable_rate_window": round(_dwh32b / max(1, _dwn32b), 4),
        "orig_formula_rate_full": _ev32["pending"]["coverage"],
        "orig_formula_rate_window":
            _ev32["pending_window"]["coverage"],
        "mask_basis": "冻结几何格心足迹：omap 501 面＋501.19 缓冲"
                      "2.0 m（足迹 4 m）＋505.2 缓冲 1.0 m（足迹 "
                      "2 m）＋521/522 建筑＋裁定床面（侧车 "
                      "olive520/platform_olive520＋omap 520）；"
                      "未按 PNG 读色删分母",
        "drawable_invisible_patches": _inv32b[:40],
        "drawable_invisible_patches_n": len(_inv32b),
        "drawable_invisible_cells": int(sum(
            d["cells"] for d in _inv32b)),
        # 丁⑥（phase4 批，2026-12-03，GPT 一至三阶段审阅
        # 「32b 拆两指标」）：两分量显式命名与口径注记——
        # 只加别名/注记键，既有键名、数值与 pass 判定零改动，
        # 历史 checklist-*.json 可比性优先。
        "indicator_names": {
            "orig_formula_rate_full/window":
                "原始判级正确率（32 原式口径：全部分母＝登记"
                "待勘格（GG==9 ∧ EXTM），读蓝格/待勘格）",
            "drawable_rate_full/window":
                "可绘域指标（32b 口径：分母＝登记待勘格扣除"
                "冻结几何豁免掩膜后的可绘域格，读蓝格/可绘"
                "域格）"},
        "indicator_history_note":
            "可绘域指标历史值：0.8740（final-runall2，"
            "checklist-runall2.json）→0.8777（final-"
            "phase123，checklist-phase123.json），为同一"
            "「可绘域指标」口径；变化来自豁免集归位（豁免"
            "格 1,220→1,562：garden 等面经 phase123 阶段"
            "二乙映射入 520 后进入裁定床面豁免集），非判"
            "级变化。原始判级正确率同期值（两代同值）："
            "full 0.8546、window 0.7746（checklist-runall2"
            ".json 与 checklist-phase123.json 的 32b "
            "evidence orig_formula_rate_full/window）。"
            "可绘域 window 值同期 0.7956→0.8026。",
    }
    add("32b_pending_drawing_domain",
        "待勘可绘域读蓝率（第二十轮新项，GPT 第十九轮审阅裁"
        "定）：豁免掩膜以冻结几何（道路/铺装/建筑/裁定床面）"
        "按格心足迹生成，边界争票等全留分母；全幅与西窗可绘"
        "域读蓝率均 ≥0.90（32 原式另行照报、FAIL 不变）",
        _ev32b,
        _ev32b["drawable_rate_full"] >= 0.90
        and _ev32b["drawable_rate_window"] >= 0.90)
except Exception as _e32b:
    add("32b_pending_drawing_domain",
        "待勘可绘域读蓝率（第二十轮新项）",
        {"error": str(_e32b)}, False)

# ---------- 33 T01 身份守卫（phase4 批丁⑦，GPT 阶段二审阅） ----------
# 台地 T01 已裁定为花园园面（台地级草坪，S-DA-14 phase123
# 批裁决），身份正名通道（identity-renames）已落；本项守
# 「T01 不得再输出 520」：几何取 platform-outlines 侧车
# paved_components 中 id == "CAT5-T01" 的分量（运行时按
# id 字段核对定位，不写死下标；2026-12-03 实查该分量为
# idx 10、面积 113.7 m²，与 phase123 台地底稿一致）。
# (a) 该代 OMAP 520 对象与 T01 交叠 ≤1.0 m²；(b) OMAP
# 401 对象对 T01 覆盖率 ≥80%。清单分母自本项起 32→33。
try:
    from shapely.geometry import Polygon as _Pg33
    _po33 = json.load(open(f"{ROOT}/datasets/platform-outlines/"
                           "queen-elizabeth-park.json"))
    _t01_33 = None
    _t01_idx33 = None
    for _i33, _c33 in enumerate(_po33["paved_components"]):
        if _c33.get("id") == "CAT5-T01":
            _t01_33 = _c33
            _t01_idx33 = _i33
            break
    if _t01_33 is None:
        raise ValueError("platform-outlines 无 CAT5-T01 分量")
    _g33 = _Pg33(_t01_33["pts"], _t01_33.get("holes") or [])
    if not _g33.is_valid:
        _g33 = _g33.buffer(0)
    _a33 = float(_g33.area)

    def _ov33(code):
        _t = 0.0
        for _g in objs.get(code, []):
            try:
                _gg = _g if _g.is_valid else _g.buffer(0)
                _t += _gg.intersection(_g33).area
            except Exception:
                continue
        return _t

    _ov520_33 = _ov33("520")
    _ov401_33 = _ov33("401")
    _cov401_33 = _ov401_33 / max(_a33, 1e-9)
    add("33_t01_no_520",
        "T01 身份守卫（phase4 批新增常设项）：台地 T01"
        "（platform-outlines 侧车 CAT5-T01 分量）不得再输"
        "出 520——OMAP 520 与 T01 交叠面积 ≤1.0 m²，且 "
        "OMAP 401 对 T01 覆盖率 ≥80%（身份正名后应读草坪）",
        {"sidecar_component_id": "CAT5-T01",
         "sidecar_component_idx": _t01_idx33,
         "t01_area_m2": round(_a33, 1),
         "omap520_overlap_m2": round(_ov520_33, 2),
         "omap401_overlap_m2": round(_ov401_33, 2),
         "omap401_coverage": round(_cov401_33, 4)},
        _ov520_33 <= 1.0 and _cov401_33 >= 0.80)
except Exception as _e33:
    add("33_t01_no_520",
        "T01 身份守卫（phase4 批新增常设项）",
        {"error": str(_e33)}, False)

# ---------- 34 交付未决守卫（记录项，phase4 批丁⑤） ----------
# GPT 阶段二审阅：forest_unknown 等未决对象进入交付图幅
# 必须触发交付警告。本项只记不判（record_only、不改任何
# 既有项 pass/fail）：读该代 OMAP 同名 .unresolved.json
# （omap_export 未决通道侧车），逐 kind 统计对象数与面积。
# 图幅口径：交付图幅＝EXTM 图体有效掩膜（图体矩形，与
# 32b full 口径同源）；侧车仅含逐 kind 面数/面积、无几
# 何，且面积为导出管线口径（图框裁剪前），故图幅内计数
# 以侧车全量计，此口径限制在 evidence 明示。
try:
    _unres34_path = OMAP + ".unresolved.json"
    if os.path.exists(_unres34_path):
        _unres34 = json.load(open(_unres34_path))
        _byk34 = {k: {"faces": v.get("faces"),
                      "area_m2": v.get("area_m2")}
                  for k, v in sorted(_unres34.items())}
        _totf34 = int(sum(v.get("faces", 0)
                          for v in _unres34.values()))
        _tota34 = round(sum(float(v.get("area_m2", 0.0))
                            for v in _unres34.values()), 1)
        add_record("34_delivery_unresolved_guard",
            "交付未决守卫（记录项，不判通过）：该代未决 "
            "kind（forest_unknown/pitch_grass/"
            "garden_unconfirmed 及其他全部未决 kind）落"
            "在交付图幅内的对象数与面积逐 kind 分账；有"
            "未决对象即 warning——未决区进入比赛/训练图"
            "范围须触发交付警告（GPT 阶段二审阅）",
            {"warning": bool(_totf34),
             "sidecar": os.path.basename(_unres34_path),
             "by_kind": _byk34,
             "total_faces": _totf34,
             "total_area_m2": _tota34,
             "frame_note": "交付图幅＝EXTM 图体有效掩膜"
             "（stage 帧图体矩形 ±550×±430 m，与 32b "
             "full 口径同源）；.unresolved.json 无几何、"
             "面数/面积为 omap_export 管线口径（图框裁剪"
             "前），图幅内计数以侧车全量计"})
    else:
        add_record("34_delivery_unresolved_guard",
            "交付未决守卫（记录项，不判通过）",
            {"warning": False,
             "sidecar": os.path.basename(_unres34_path),
             "note": "该代无 .unresolved.json 侧车（无未"
                     "决 kind 导出记录）",
             "by_kind": {}, "total_faces": 0,
             "total_area_m2": 0.0})
except Exception as _e34:
    add_record("34_delivery_unresolved_guard",
        "交付未决守卫（记录项，不判通过）",
        {"warning": True, "error": str(_e34)})

# ---------- 34b 页脚-侧车一致性（记录项，v6.64） ----------
# FOOTER-WARNING-DESIGN.md §4：用 pdftotext 读该代 PDF 页脚，
# 断言警告句的面数／面积与侧车总计完全相等；缺失或不等即
# warning。只记不判（record_only、不改任何既有项 pass/fail）。
# 页脚警告句自 v6.64 起单占一行（两行页脚）；pdftotext 输出
# 按行匹配 "Unresolved areas: N faces / A m² pending
# verification."（² 在 pdftotext 输出中可能为 U+00B2 或退
# 化为 2——正则只匹配到 "m" 为止，不依赖 ² 的形态）。
try:
    import re as _re34b
    _pdf34b = OMAP[:-len(".omap")] + ".pdf" \
        if OMAP.endswith(".omap") else OMAP + ".pdf"
    _unres34b_path = OMAP + ".unresolved.json"
    _totf34b, _tota34b = 0, 0.0
    if os.path.exists(_unres34b_path):
        _u34b = json.load(open(_unres34b_path))
        _totf34b = int(sum(v.get("faces", 0)
                           for v in _u34b.values()))
        _tota34b = round(sum(float(v.get("area_m2", 0.0))
                             for v in _u34b.values()), 1)
    _foot34b = None
    if os.path.exists(_pdf34b):
        _r34b = _sp.run(["pdftotext", _pdf34b, "-"],
                        capture_output=True, text=True, timeout=120)
        _m34b = _re34b.search(
            r"Unresolved areas:\s*(\d+)\s*faces\s*/\s*"
            r"([\d,]+\.?\d*)\s*m",
            _r34b.stdout or "")
        if _m34b:
            _foot34b = {"faces": int(_m34b.group(1)),
                        "area_m2": float(
                            _m34b.group(2).replace(",", ""))}
    if _totf34b > 0:
        _warn34b = _foot34b is None \
            or _foot34b["faces"] != _totf34b \
            or abs(_foot34b["area_m2"] - _tota34b) > 0.05
    else:
        _warn34b = _foot34b is not None
    add_record("34b_footer_unresolved_match",
        "页脚-侧车一致性（记录项，v6.64）：PDF 页脚警告句的"
        "面数／面积与该代 .unresolved.json 侧车总计完全相等；"
        "有未决而页脚缺失／不等、或无未决而页脚有警告句，"
        "即 warning",
        {"warning": bool(_warn34b),
         "pdf": os.path.basename(_pdf34b),
         "footer": _foot34b,
         "sidecar_total_faces": _totf34b,
         "sidecar_total_area_m2": _tota34b})
except Exception as _e34b:
    add_record("34b_footer_unresolved_match",
        "页脚-侧车一致性（记录项，v6.64）",
        {"warning": True, "error": str(_e34b)})

# ---------- 35 阶段 H 作用域空值输入（v6.64，F8） ----------
# Claude 补遗 F8：ORIMAP_STAGE_H_SCOPE 非法／空值曾静默关 H
# （grading_chain.py:971 只认 full／win）。引擎已在 main()
# 判级链前归一化（orienteering_map.py _normalise_stage_h_scope：
# 非法／空→窗口默认 win 并公告）。本项以子进程覆盖空值输入：
# 空字符串与非法值须归一化为 win（H 不静默关），显式 off 须
# 保持 off（合法值，不拦截）。新增 PASS/FAIL 项；计入总数时
# 基线同步更新并注明（v6.64 有意新增项，基线 33 项→34 项）。
try:
    _f8_cases = [("", "win"), ("bogus", "win"), ("off", "off"),
                 ("win", "win"), ("full", "full")]
    _f8_res = {}
    for _f8_in, _f8_exp in _f8_cases:
        _r35 = _sp.run(
            [sys.executable, "-c",
             "import os, sys; sys.path.insert(0, '" + ROOT + "'); "
             "os.environ['ORIMAP_STAGE_H_SCOPE'] = sys.argv[1]; "
             "import orienteering_map as _om; "
             "_om._normalise_stage_h_scope(); "
             "print(repr(os.environ.get('ORIMAP_STAGE_H_SCOPE')))",
             _f8_in],
            capture_output=True, text=True, timeout=300)
        _last35 = (_r35.stdout or "").strip().splitlines()
        _f8_res[_f8_in] = _last35[-1] if _last35 else ""
    _f8_ok = all(_f8_res[_i] == repr(_e)
                 for _i, _e in _f8_cases)
    add("35_stage_h_scope_empty",
        "阶段 H 作用域空值输入（v6.64 F8）：ORIMAP_STAGE_H_SCOPE"
        " 为空字符串或非法值时归一化为窗口默认 win（H 不静默"
        "关闭）；显式 off 保持 off",
        {"cases": _f8_res,
         "expected": {k: repr(v) for k, v in _f8_cases}},
        _f8_ok)
except Exception as _e35:
    add("35_stage_h_scope_empty",
        "阶段 H 作用域空值输入（v6.64 F8）",
        {"error": str(_e35)}, False)

# ---------- 35b–38 对象级代际对账（v6.58 甲3，包内 fork 移植） ----------
# 背景：v6.57 发布验收 36 项零翻转与 520 对象 −36.6% 同时成立
# ——清单口径覆盖不到对象级缺失（补强批丙六问定性）。本组四项
# 补对象级分母，基线代固定为 final-phase4（实验室生产代，
# test-output/engine-landing-2026-11-26/final-phase4/），可用
# 环境变量 ORIMAP_VERIFY_BASELINE 覆盖基线目录。
# 计数口径（四项统一写明）：
#  35/36 对象数＝直接解析 .omap XML 的 <object> 元素计数
#       （不经 measure_lib.load_omap——其丢弃单点/无坐标对象，
#       与台账对象总数口径不同）；520 单列＝symbol code=="520"
#       的 <object> 数。两代同口径。
#  37 G 格差率＝两代 *-grading.npz 的 "G" 层逐格不等数 /
#       G 总格数（形状须一致，否则记口径错误）。
#  35–37 为对账记录项（add_record，只报两代数与差，不判通过
#       ——代际差异的合法性由轮次裁定，不由仪器预设阈值）。
#  38 床体守卫为判项：床体候选数取该代 *-run.json 的
#       integration_beds.n（v6.58 起落盘口径；缺失时回退解析
#       RUN/render.log 的「栽植床候选 N 个」行，再缺记 FAIL）；
#       planting_bed 落图面数取该代 governance-trace.json 的
#       export 阶段 kinds.planting_bed.n。基线值：候选 52、
#       落图 45（final-phase4/render.log 与治理台账实测）。
_BASE38 = os.environ.get(
    "ORIMAP_VERIFY_BASELINE",
    "/home/hatch/workspace/orienteering-map/test-output/"
    "engine-landing-2026-11-26/final-phase4")


def _omap_counts35(omap_path):
    """从 .omap 文件数对象：返回 (对象总数, {code: 数})。

    口径：XML <object> 元素全数；符号码经 <symbol> id→code
    映射（与 measure_lib.load_omap 的符号解析同源，但不丢
    单点对象）。"""
    import xml.etree.ElementTree as _ET35
    _r35 = _ET35.parse(omap_path).getroot()
    _ns35 = (_r35.tag.split("}")[0] + "}") if "}" in _r35.tag else ""
    _sym35 = {}
    for _s35 in _r35.iter(f"{_ns35}symbol"):
        if _s35.get("id") is not None:
            _sym35[_s35.get("id")] = _s35.get("code")
    _tot35 = 0
    _by35 = {}
    for _o35 in _r35.iter(f"{_ns35}object"):
        _tot35 += 1
        _c35 = _sym35.get(_o35.get("symbol"))
        _by35[_c35] = _by35.get(_c35, 0) + 1
    return _tot35, _by35


try:
    _base_omap35 = glob.glob(
        os.path.join(_BASE38, "orienteering-*.omap"))[0]
    _bt35, _bb35 = _omap_counts35(_base_omap35)
    _ct35, _cb35 = _omap_counts35(OMAP)
    add_record("35b_omap_object_total_reconcile",
        "OMAP 对象总数代际对账（v6.58 甲3）：基线代 "
        "final-phase4 的 .omap 与本代 .omap 同口径（XML "
        "<object> 元素计数）对象总数与差；只报数不判通过",
        {"baseline_gen": "final-phase4",
         "baseline_omap": os.path.basename(_base_omap35),
         "baseline_objects": _bt35,
         "candidate_omap": os.path.basename(OMAP),
         "candidate_objects": _ct35,
         "diff": _ct35 - _bt35,
         "diff_pct": round((_ct35 - _bt35) / max(1, _bt35)
                           * 100, 3)})
    add_record("36_omap_520_object_reconcile",
        "520 对象数代际对账（v6.58 甲3）：同 35 口径单列 "
        "symbol code==520 的对象数与差（v6.57 缺陷中该数 "
        "131→83、−36.6%，为本项设立缘由）；只报数不判通过",
        {"baseline_gen": "final-phase4",
         "baseline_520": _bb35.get("520", 0),
         "candidate_520": _cb35.get("520", 0),
         "diff": _cb35.get("520", 0) - _bb35.get("520", 0)})
except Exception as _e35:
    add_record("35b_omap_object_total_reconcile",
        "OMAP 对象总数代际对账（v6.58 甲3）",
        {"error": str(_e35), "baseline_dir": _BASE38})
    add_record("36_omap_520_object_reconcile",
        "520 对象数代际对账（v6.58 甲3）",
        {"error": str(_e35), "baseline_dir": _BASE38})

try:
    _base_npz37 = glob.glob(
        os.path.join(_BASE38, "*-grading.npz"))[0]
    _cand_npz37 = glob.glob(
        os.path.join(RUN, "*-grading.npz"))[0]
    _gb37 = np.load(_base_npz37)["G"]
    _gc37 = np.load(_cand_npz37)["G"]
    if _gb37.shape != _gc37.shape:
        raise ValueError(
            f"G 形状不一致：基线 {_gb37.shape} vs 本代 "
            f"{_gc37.shape}（口径错误，不作差率）")
    _nd37 = int((_gb37 != _gc37).sum())
    _nt37 = int(_gb37.size)
    add_record("37_grading_G_diff_rate",
        "G 格差率代际对账（v6.58 甲3）：两代 grading npz "
        "的 G 层逐格不等数 / G 总格数（全幅口径）；只报数"
        "不判通过",
        {"baseline_gen": "final-phase4",
         "baseline_npz": os.path.basename(_base_npz37),
         "candidate_npz": os.path.basename(_cand_npz37),
         "diff_cells": _nd37, "total_cells": _nt37,
         "diff_rate": round(_nd37 / max(1, _nt37), 6),
         "diff_pct": round(_nd37 / max(1, _nt37) * 100, 4)})
except Exception as _e37:
    add_record("37_grading_G_diff_rate",
        "G 格差率代际对账（v6.58 甲3）",
        {"error": str(_e37), "baseline_dir": _BASE38})

try:
    _cand_n38 = None
    _src38 = None
    _rj38 = glob.glob(os.path.join(RUN, "*-run.json"))
    if _rj38:
        _run38 = json.load(open(_rj38[0]))
        _beds38 = _run38.get("integration_beds") or {}
        if _beds38.get("n") is not None:
            _cand_n38 = int(_beds38["n"])
            _src38 = "run.json integration_beds.n"
            _dm38 = bool(_beds38.get("data_missing"))
        else:
            _dm38 = None
    else:
        _dm38 = None
    if _cand_n38 is None:
        _log38 = os.path.join(RUN, "render.log")
        if os.path.exists(_log38):
            _m38 = re.search(r"栽植床候选 (\d+) 个",
                             open(_log38, encoding="utf-8",
                                  errors="replace").read())
            if _m38:
                _cand_n38 = int(_m38.group(1))
                _src38 = "render.log 栽植床候选行（回退口径）"
    _pb38 = None
    _gt38 = os.path.join(RUN, "governance-trace.json")
    if os.path.exists(_gt38):
        _tr38 = json.load(open(_gt38))
        for _st38 in _tr38.get("stages", []):
            if _st38.get("stage") == "export":
                _pb38 = int((_st38.get("kinds") or {})
                            .get("planting_bed", {})
                            .get("n", 0))
    add_record("38_bed_guard_record",
        "床体守卫（v6.58 甲3 包内 fork 判项，合并时降记录项："
        "从未进入验收 35 判项分母，降级保分母不变、量测保留，"
        "是否入分母待裁定）：床体候选数"
        "（基线 52，final-phase4）与 planting_bed 落图面数"
        "（基线 45，治理台账 export 阶段）须与基线一致；"
        "候选口径优先 run.json integration_beds（v6.58 起），"
        "且 data_missing 须为 False",
        {"bed_candidates": _cand_n38,
         "bed_candidates_source": _src38,
         "bed_baseline": 52,
         "planting_bed_faces": _pb38,
         "planting_bed_baseline": 45,
         "data_missing": _dm38,
         "would_pass_as_judged": bool(
             _cand_n38 == 52 and _pb38 == 45
             and _dm38 is not True)})
except Exception as _e38:
    add_record("38_bed_guard_record",
        "床体守卫（记录项，见上）",
        {"error": str(_e38), "warning": True})

# ---------- 39 交付门（记录项，v6.66 item14） ----------
# 读该代 *-run.json 的 delivery_gate（终局审计：无身份/
# 未决/植被缺席/草坪缺席/融合残留/证据处置对预声明阈
# 值）。只记不判（record_only、不改既有项分母）：fail 即
# warning，图按工作图口径、不得冒充成果交付（Lijian
# 2026-12-15 交付门定规）。run.json 无此字段（旧代）记
# warning 并明示缺失，不静默当 pass。
try:
    _rj39 = glob.glob(os.path.join(RUN, "*-run.json"))
    _gate39 = None
    if _rj39:
        _gate39 = json.load(open(_rj39[0])).get(
            "delivery_gate")
    if _gate39 is None:
        add_record("39_delivery_gate",
            "交付门（记录项，不判通过）：run.json 无 "
            "delivery_gate 字段（旧代或终局审计未跑）",
            {"warning": True, "delivery_gate": None})
    else:
        _gm39 = _gate39.get("metrics") or {}
        add_record("39_delivery_gate",
            "交付门（记录项，不判通过）：无身份地面/未决/"
            "植被缺席/草坪缺席/融合残留/证据处置对预声明"
            "阈值（ground_identity.GATE_THRESHOLDS）；"
            "fail 即 warning、工作图口径交付",
            {"warning": not _gate39.get("pass"),
             "pass": _gate39.get("pass"),
             "failures": _gate39.get("failures"),
             "unidentified_share":
                 _gm39.get("unidentified_share"),
             "unresolved_share":
                 _gm39.get("unresolved_share"),
             "veg_produced_ratio":
                 _gm39.get("veg_produced_ratio"),
             "lawn_produced_ratio":
                 _gm39.get("lawn_produced_ratio"),
             "default405_share":
                 _gm39.get("default405_share"),
             "provisional_405_share":
                 _gm39.get("provisional_405_share"),
             "provisional_405_ratio":
                 _gm39.get("provisional_405_ratio"),
             "candidate_406_faces":
                 _gm39.get("candidate_406_faces"),
             "threshold_status":
                 _gm39.get("threshold_status")})
except Exception as _e39:
    add_record("39_delivery_gate",
        "交付门（记录项，不判通过）",
        {"warning": True, "error": str(_e39)})

# ---------- 03 融合（合成判定） ----------
add("03_road_plaza_fusion",
"融合分工合成判定：17（符号来源验收）∧ 22（通路在图）"
"∧ 28（逐路登记册处置）三项同过（第七轮随 G2/G4 更新"
"依赖）",
{"depends_on": ["17", "22", "28"]},
False)
by_id = {i["id"]: i for i in items}
dep = by_id["03_road_plaza_fusion"]
dep["pass"] = bool(by_id["17_symbol_source_acceptance"]["pass"]
and by_id["22_platform_through_roads_read"]["pass"]
and by_id["28_road_register_dispositions"]
["pass"])
print("03 revised pass:", dep["pass"])

# ---------- item 9 植被判级差异账 ----------
acct = {}
for code, nm in ((1, "lawn401"), (5, "405"), (6, "406"), (8, "408"),
                 (10, "410"), (7, "olive520"), (2, "paved"),
                 (3, "water")):
    acct[nm] = {"engine_visible_m2": int((GEc == code).sum()),
                "chain_final_m2": int(
                    (GC[185:1045, 65:1165] == code).sum())}
acct["pending"] = {
"engine_visible_m2": int((GEc == 9).sum()),
"engine_grid_m2": int((GG[185:1045, 65:1165] == 9).sum())
if GG is not None else 0,
"chain_final_m2": int(
(GC[185:1045, 65:1165] == 9).sum())}
omap_veg = {}
for code in ("401", "405", "406", "407", "408", "409", "410",
             "520", "501"):
    if code in objs:
        omap_veg[code] = round(M.total_area(objs[code]))
acct["omap_face_areas"] = omap_veg

out = {"round": LABEL, "items": items, "veg_account": acct,
"verified_by": "verify_engine.py 对引擎出图 PNG+omap 实测"}
json.dump(out, open(os.path.join(HERE, f"checklist-{LABEL}.json"),
"w"), ensure_ascii=False, indent=1)
npass = sum(1 for i in items if i["pass"])
nrec = sum(1 for i in items if i.get("record_only"))
print(f"== {LABEL}: {npass}/{len(items) - nrec} pass"
      f"（另记录项 {nrec}） ==")
print(json.dumps(acct, ensure_ascii=False))
