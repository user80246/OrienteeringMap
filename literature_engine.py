# -*- coding: utf-8 -*-
"""文献制图引擎 v1 —— LITERATURE-ENGINE-SPEC.md 的可运行实现。

作者分工：Finch 定规格（2026-12-19 Lijian 裁定），本模块按规格落地。
与现有引擎并行存在，不改 grading_chain / ground_identity 任何行为；
调用方显式 import 本模块才生效。

文献依据（规格原文，逐项落到代码）：
- Trier et al. 2015 NDVD：归一化植被密度指标 -> ``ndvd``。
- Campbell et al. 2024 STRIDE：坡度 + 低层（0.85-1.20 m）植被密度
  + 2 m 半径地面粗糙度 -> 连续速度比 ``speed_ratio``。系数是
  工程起点、非文献原系数，须以实地样段校准（规格验收节）。
- WildForest3D 2022 多层 occupancy：分高度层占据
  0-0.5 / 0.5-1 / 0.85-1.2 / 1.2-2 / >2 m。
- UBC Goodwin 2007：林下分辨受点密度限制 -> 遮挡风险与
  点密度进证据层，低密度不硬判。
- Petrovič 2018 / ISSprOM 2019-2：符号按速度比落档
  405 >=80%，406/407 60-80%，408/409 20-60%，410 ~0。

架构 S0->S6：
S0 原始点/格 -> S1 证据 -> S2 身份（正射/外部标签，可缺省）
-> S3 通行性（连续速度比 + 类别概率）-> S4 符号
-> S5 绘图 z-order registry -> S6 导出对账（面积账本）。

三层输出（规格）：verified 高置信 >=0.90 且与次高差 >=0.20
进正式符号；candidate 0.70-0.90 只进推断审校层，不冒充实测；
unknown <0.70 或高遮挡 -> 浅蓝待勘 + TopK 实勘点
U = 熵 * 代价 * 赛道邻近。

未决四分：U1 真证据不足 / U2 遮挡 / U3 算法丢失 / U4 管线丢失。
只修 U3/U4 降未决；U1/U2 靠概率校准 + 实勘，不硬涂。

账本：每阶段面积守恒，green 消失必须带 green_loss_reason，
无原因消失 -> INCOMPLETE；真绿 = TG ∩ E ∩ F（交集口径，
修正 fix4 前分子未求交的问题）；几何 VALID/EMPTY/ERROR，
ERROR 不转 0、不转 EMPTY。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

import numpy as np

# ---------------------------------------------------------------- 常量
HEIGHT_BANDS = ((0.0, 0.5), (0.5, 1.0), (0.85, 1.2), (1.2, 2.0),
                (2.0, math.inf))
BAND_NAMES = ("occ_0_05", "occ_05_10", "occ_085_120", "occ_12_20",
              "occ_gt2")
# ISSprOM 2019-2 速度比档（规格）：(下界, 符号)
SPEED_BINS = ((0.80, "405"), (0.60, "406"), (0.20, "408"),
              (0.0, "410"))
GREEN_SYMBOLS = ("406", "408", "410")
VERIFIED_P, VERIFIED_MARGIN, CANDIDATE_P = 0.90, 0.20, 0.70
OCCLUSION_UNKNOWN = 0.75          # 遮挡风险 >= 此值强制 unknown
GROUND_GATE = 0.15                # 地面点密度门 pts/m2（沿引擎口径）

# S5 z-order registry：统计与渲染共用同一顺序（GPT fix4 审查意见）。
# 数值越大越靠上；绿在黄白之上，硬面（建筑/铺装/水）在绿之上，
# 禁止“非绿即黄白”兜底覆盖绿（Gemini 讨论结论）。
Z_ORDER = {"401": 10, "402": 11, "405": 12, "406": 20, "408": 21,
           "410": 22, "520": 30, "501": 40, "building": 50,
           "water": 51, "pending": 60, "candidate": 61}


class Layer(str, Enum):
    VERIFIED = "verified"
    CANDIDATE = "candidate"
    UNKNOWN = "unknown"


class UnknownCause(str, Enum):
    U1_NO_EVIDENCE = "U1"     # 真证据不足
    U2_OCCLUSION = "U2"       # 冠层遮挡/采样不足
    U3_ALGORITHM = "U3"       # 算法丢失（可修）
    U4_PIPELINE = "U4"        # 管线/绘图/导出丢失（可修）


class GeometryStatus(str, Enum):
    VALID = "VALID"
    EMPTY = "EMPTY"
    ERROR = "ERROR"           # 不得转 0 / EMPTY


@dataclass
class StrideParams:
    """STRIDE 式速度比系数（工程起点，待 40-60 实地样段校准）。

    speed_ratio = exp(-(k_veg*veg + k_slope*slope + k_rough*rough))
    veg = 0.85-1.2 m 层占据率（无此层时以 0.3-2 m 低带份额代行，
    须在报告中声明）；slope = tan(坡度)；rough = 2 m 半径 DTM
    残差标准差（m）。"""
    k_veg: float = 6.0
    k_slope: float = 1.2
    k_rough: float = 1.5
    # 概率温度：速度比离档界越远越自信；证据弱时放大不确定性
    temperature: float = 0.08


@dataclass
class Evidence:
    """S1 证据层（栅格，1 格 = cell_m 米）。所有数组同形。"""
    cell_m: float
    occupancy: dict          # band_name -> 占据率 0..1
    ndvd: np.ndarray         # -1..1
    point_density: np.ndarray    # pts/m2
    ground_density: np.ndarray   # pts/m2
    occlusion_risk: np.ndarray   # 0..1
    slope: np.ndarray            # tan(坡度)
    roughness: np.ndarray        # m
    identity: np.ndarray = None  # S2 正射身份标签（str 数组，可 None）
    veg_proxy: np.ndarray = None  # STRIDE veg 输入（缺 0.85-1.2 层时）
    source_note: str = ""

    @property
    def shape(self):
        return self.ndvd.shape

    @property
    def cell_area(self):
        return float(self.cell_m) ** 2


@dataclass
class Ledger:
    """S6 面积账本：逐阶段面积 + green 损失原因。"""
    stages: dict = field(default_factory=dict)      # stage -> {symbol: m2}
    green_loss: dict = field(default_factory=dict)  # reason -> m2
    geometry_errors: int = 0

    def record(self, stage, symbol_areas):
        self.stages[stage] = {k: float(v) for k, v in
                              symbol_areas.items()}

    def lose_green(self, reason, area_m2):
        if not reason:
            raise ValueError("green_loss_reason 必填（规格账本节）")
        self.green_loss[reason] = (self.green_loss.get(reason, 0.0)
                                   + float(area_m2))

    def check(self, tol_m2=1.0):
        """守恒检查：相邻阶段总面积差须能被 green_loss 等原因解释，
        否则 INCOMPLETE。返回 (status, detail)。"""
        names = list(self.stages)
        unexplained = {}
        for a, b in zip(names, names[1:]):
            ta = sum(self.stages[a].values())
            tb = sum(self.stages[b].values())
            if abs(ta - tb) > tol_m2:
                unexplained[f"{a}->{b}"] = ta - tb
        green_in = None
        for s in names:
            g = sum(v for k, v in self.stages[s].items()
                    if k in GREEN_SYMBOLS)
            if green_in is None:
                green_in = g
            elif g < green_in - tol_m2:
                lost = green_in - g
                explained = sum(self.green_loss.values())
                if lost - explained > tol_m2:
                    unexplained[f"green@{s}"] = lost - explained
                green_in = g
        if self.geometry_errors:
            return "INCOMPLETE", {"geometry_errors":
                                  self.geometry_errors,
                                  "unexplained": unexplained}
        if unexplained:
            return "INCOMPLETE", {"unexplained": unexplained}
        return "OK", {}


# ---------------------------------------------------------------- S1 证据
def _box_mean(a, r):
    """(2r+1)x(2r+1) 盒式均值（积分图），边缘按实际窗口归一。"""
    a = np.asarray(a, float)
    p = np.zeros((a.shape[0] + 1, a.shape[1] + 1))
    p[1:, 1:] = np.cumsum(np.cumsum(a, 0), 1)
    R, C = a.shape
    r0 = np.clip(np.arange(R) - r, 0, R)
    r1 = np.clip(np.arange(R) + r + 1, 0, R)
    c0 = np.clip(np.arange(C) - r, 0, C)
    c1 = np.clip(np.arange(C) + r + 1, 0, C)
    s = (p[np.ix_(r1, c1)] - p[np.ix_(r0, c1)]
         - p[np.ix_(r1, c0)] + p[np.ix_(r0, c0)])
    n = (r1 - r0)[:, None] * (c1 - c0)[None, :]
    return s / np.maximum(n, 1)


def evidence_from_points(x, y, h, ground_mask, shape, cell_m=1.0,
                         dtm=None, identity=None):
    """S0 点云 -> S1 证据。h = 归一化高度（离地 m）；
    ground_mask 标记地面点。坐标为格网索引系（x=列 m, y=行 m）。"""
    x = np.asarray(x, float); y = np.asarray(y, float)
    h = np.asarray(h, float); ground_mask = np.asarray(ground_mask, bool)
    col = np.clip((x / cell_m).astype(int), 0, shape[1] - 1)
    row = np.clip((y / cell_m).astype(int), 0, shape[0] - 1)
    flat = row * shape[1] + col
    ncell = shape[0] * shape[1]
    tot = np.bincount(flat, minlength=ncell).reshape(shape).astype(float)
    gnd = np.bincount(flat[ground_mask], minlength=ncell
                      ).reshape(shape).astype(float)
    occ = {}
    for (lo, hi), name in zip(HEIGHT_BANDS, BAND_NAMES):
        m = (h >= lo) & (h < hi) & ~ground_mask
        cnt = np.bincount(flat[m], minlength=ncell).reshape(shape)
        # 占据率：该层有点格的邻域份额（3x3），近似 WildForest3D
        # occupancy 栅格；单点噪声不直接定级。
        occ[name] = _box_mean((cnt > 0).astype(float), 1)
    veg = tot - gnd
    ndvd = np.where(tot > 0, (veg - gnd) / np.maximum(tot, 1), 0.0)
    area = cell_m ** 2
    pdens = _box_mean(tot, 1) / area
    gdens = _box_mean(gnd, 1) / area
    canopy = occ["occ_gt2"]
    occlusion = np.clip(canopy * (1.0 - np.clip(
        gdens / max(GROUND_GATE, 1e-9), 0, 1)), 0, 1)
    slope, rough = _slope_roughness(dtm, cell_m, shape)
    return Evidence(cell_m, occ, ndvd, pdens, gdens, occlusion,
                    slope, rough, identity=identity,
                    source_note="points")


def evidence_from_precomputed(band, tot, gnd, mid=None, maxh3=None,
                              dtm3=None, cell_m=1.0, identity=None):
    """适配现有预计算格（cloud2022-*.npz 口径）：band=0.3-2 m 低带
    计数、tot=全部、gnd=地面、mid=中带计数、maxh3/dtm3 为 3 m 格。
    无 0.85-1.2 m 子层 -> veg_proxy 用低带份额代行并声明；
    分层 occupancy 只能给低带/中带/冠层三档近似，不伪造子层。"""
    band = np.asarray(band, float); tot = np.asarray(tot, float)
    gnd = np.asarray(gnd, float)
    shape = band.shape
    low_share = np.where(tot > 0, band / np.maximum(tot, 1), 0.0)
    mid_share = (np.where(tot > 0, np.asarray(mid, float)
                          / np.maximum(tot, 1), 0.0)
                 if mid is not None else np.zeros(shape))
    canopy = np.zeros(shape)
    if maxh3 is not None:
        canopy = _upsample(np.asarray(maxh3, float) >= 6.0, shape)
    occ = {"occ_0_05": low_share, "occ_05_10": low_share,
           "occ_085_120": low_share, "occ_12_20": mid_share,
           "occ_gt2": canopy}
    veg = np.maximum(tot - gnd, 0)
    ndvd = np.where(tot > 0, (veg - gnd) / np.maximum(tot, 1), 0.0)
    pdens = _box_mean(tot, 2) / cell_m ** 2
    gdens = _box_mean(gnd, 2) / cell_m ** 2
    occlusion = np.clip(canopy * (1.0 - np.clip(
        gdens / max(GROUND_GATE, 1e-9), 0, 1)), 0, 1)
    dtm = _upsample(np.asarray(dtm3, float), shape) \
        if dtm3 is not None else None
    slope, rough = _slope_roughness(dtm, cell_m, shape)
    return Evidence(cell_m, occ, ndvd, pdens, gdens, occlusion,
                    slope, rough, identity=identity,
                    veg_proxy=low_share,
                    source_note="precomputed: veg=0.3-2m low-band "
                                "share proxy (no 0.85-1.2 sub-band)")


def _upsample(a, shape):
    """最近邻上采样到 shape（3 m 格 -> 1 m 格）。"""
    a = np.asarray(a)
    ri = np.clip((np.arange(shape[0]) * a.shape[0] / shape[0]
                  ).astype(int), 0, a.shape[0] - 1)
    ci = np.clip((np.arange(shape[1]) * a.shape[1] / shape[1]
                  ).astype(int), 0, a.shape[1] - 1)
    return a[np.ix_(ri, ci)].astype(float)


def _slope_roughness(dtm, cell_m, shape):
    if dtm is None:
        return np.zeros(shape), np.zeros(shape)
    dtm = np.asarray(dtm, float)
    gy, gx = np.gradient(dtm, cell_m)
    slope = np.hypot(gx, gy)
    # 粗糙度：2 m 半径内 DTM 去平面残差近似 = 局部标准差（STRIDE 口径）
    r = max(1, int(round(2.0 / cell_m)))
    mean = _box_mean(dtm, r)
    var = np.maximum(_box_mean(dtm ** 2, r) - mean ** 2, 0)
    return slope, np.sqrt(var)


# ---------------------------------------------------------------- S3 通行性
def speed_ratio(ev: Evidence, params: StrideParams = StrideParams()):
    """连续速度比 0..1（相对硬地正常跑速）。"""
    veg = ev.veg_proxy if ev.veg_proxy is not None \
        else ev.occupancy["occ_085_120"]
    imped = (params.k_veg * np.clip(veg, 0, 1)
             + params.k_slope * np.clip(ev.slope, 0, 2)
             + params.k_rough * np.clip(ev.roughness, 0, 2))
    return np.exp(-imped)


def symbol_probabilities(ev: Evidence,
                         params: StrideParams = StrideParams()):
    """每格 405/406/408/410 概率。速度比到各档中心距离的 softmax，
    证据强度（点密度/地面密度）与遮挡调制温度：证据弱 -> 分布
    摊平 -> 自然落 candidate/unknown，不硬判。"""
    sr = speed_ratio(ev, params)
    centers = np.array([0.90, 0.70, 0.40, 0.10])  # 405/406/408/410
    strength = np.clip(ev.ground_density / GROUND_GATE, 0, 1) \
        * np.clip(ev.point_density / 2.0, 0, 1)
    temp = params.temperature / np.maximum(strength, 0.05) \
        * (1.0 + 2.0 * ev.occlusion_risk)
    logits = -np.abs(sr[..., None] - centers[None, None, :]) \
        / temp[..., None]
    logits -= logits.max(axis=2, keepdims=True)
    p = np.exp(logits)
    p /= p.sum(axis=2, keepdims=True)
    return sr, p


SYMBOL_ORDER = ("405", "406", "408", "410")


def classify(ev: Evidence, params: StrideParams = StrideParams()):
    """S2+S3+S4：返回 dict(symbol, layer, prob, margin, entropy,
    speed_ratio, unknown_cause)。identity 给出开敞身份时
    （lawn/open/paved/building/water）不走植被判级。"""
    sr, p = symbol_probabilities(ev, params)
    order = np.argsort(-p, axis=2)
    top = np.take_along_axis(p, order[:, :, :1], 2)[:, :, 0]
    second = np.take_along_axis(p, order[:, :, 1:2], 2)[:, :, 0]
    margin = top - second
    symbol = np.array(SYMBOL_ORDER, dtype=object)[order[:, :, 0]]
    entropy = -np.sum(np.where(p > 0, p * np.log(p), 0), axis=2)
    layer = np.full(ev.shape, Layer.UNKNOWN.value, dtype=object)
    layer[top >= CANDIDATE_P] = Layer.CANDIDATE.value
    layer[(top >= VERIFIED_P) & (margin >= VERIFIED_MARGIN)] = \
        Layer.VERIFIED.value
    # 高遮挡强制 unknown（U2），不许概率推断冒充
    layer[ev.occlusion_risk >= OCCLUSION_UNKNOWN] = Layer.UNKNOWN.value
    # 无证据（无点）-> unknown U1
    no_ev = ev.point_density <= 0
    layer[no_ev] = Layer.UNKNOWN.value
    cause = np.full(ev.shape, "", dtype=object)
    unk = layer == Layer.UNKNOWN.value
    cause[unk & no_ev] = UnknownCause.U1_NO_EVIDENCE.value
    cause[unk & ~no_ev
          & (ev.occlusion_risk >= OCCLUSION_UNKNOWN)] = \
        UnknownCause.U2_OCCLUSION.value
    cause[unk & (cause == "")] = UnknownCause.U1_NO_EVIDENCE.value
    if ev.identity is not None:
        ident = np.asarray(ev.identity, dtype=object)
        open_map = {"lawn": "401", "open": "401", "open_trees": "402",
                    "paved": "501", "building": "building",
                    "water": "water", "olive": "520"}
        for k, sym in open_map.items():
            m = ident == k
            symbol[m] = sym
            layer[m] = Layer.VERIFIED.value
            cause[m] = ""
    return {"symbol": symbol, "layer": layer, "prob": top,
            "margin": margin, "entropy": entropy, "speed_ratio": sr,
            "probs": p, "unknown_cause": cause}


# ---------------------------------------------------------------- 账本/真绿
def true_green_ratio(symbol, evidence_mask, frame_mask, cell_area=1.0):
    """真绿 = TG ∩ E ∩ F；比值分母 = E ∩ F。分子未求交是 fix4
    前的 P0，此处口径固定。返回 dict(m2, ratio)。"""
    tg = np.isin(symbol, list(GREEN_SYMBOLS))
    inter = tg & evidence_mask & frame_mask
    denom = evidence_mask & frame_mask
    return {"true_green_m2": float(inter.sum() * cell_area),
            "evidence_m2": float(denom.sum() * cell_area),
            "ratio": (float(inter.sum() / denom.sum())
                      if denom.sum() else None)}


def geometry_status(geom):
    """shapely 几何状态；异常/无效记 ERROR，绝不转 0。"""
    if geom is None:
        return GeometryStatus.ERROR
    try:
        if geom.is_empty:
            return GeometryStatus.EMPTY
        if not geom.is_valid:
            return GeometryStatus.ERROR
        _ = geom.area
    except Exception:
        return GeometryStatus.ERROR
    return GeometryStatus.VALID


def safe_area(geom):
    """返回 (area_or_None, status)。ERROR 时面积为 None（未知≠0）。"""
    st = geometry_status(geom)
    if st is GeometryStatus.ERROR:
        return None, st
    if st is GeometryStatus.EMPTY:
        return 0.0, st
    return float(geom.area), st


def topk_survey_points(result, ev: Evidence, k=20, cost=None,
                       course_proximity=None, min_spacing_m=30.0):
    """TopK 实勘点：U = 熵 * 代价 * 赛道邻近，仅 unknown 格参选，
    贪心最小间距去重。返回 [(row, col, U, cause), ...]。"""
    unk = result["layer"] == Layer.UNKNOWN.value
    cost = np.ones(ev.shape) if cost is None else np.asarray(cost, float)
    prox = np.ones(ev.shape) if course_proximity is None \
        else np.asarray(course_proximity, float)
    u = np.where(unk, result["entropy"] * cost * prox, -1.0)
    order = np.argsort(-u, axis=None)
    picked = []
    spacing_cells = min_spacing_m / ev.cell_m
    for idx in order:
        if len(picked) >= k:
            break
        r, c = divmod(int(idx), ev.shape[1])
        if u[r, c] < 0:
            break
        if all((r - pr) ** 2 + (c - pc) ** 2 >= spacing_cells ** 2
               for pr, pc, _, _ in picked):
            picked.append((r, c, float(u[r, c]),
                           str(result["unknown_cause"][r, c])))
    return picked


# ---------------------------------------------------------------- 校准指标
def calibration_metrics(probs, labels, n_bins=10):
    """ECE + Brier。probs (...,4)，labels 同 SYMBOL_ORDER 索引。"""
    p = np.asarray(probs, float).reshape(-1, probs.shape[-1])
    y = np.asarray(labels).ravel()
    conf = p.max(axis=1)
    pred = p.argmax(axis=1)
    correct = (pred == y).astype(float)
    ece = 0.0
    edges = np.linspace(0, 1, n_bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs(correct[m].mean() - conf[m].mean())
    onehot = np.eye(p.shape[1])[y]
    brier = float(np.mean(np.sum((p - onehot) ** 2, axis=1)))
    return {"ece": float(ece), "brier": brier,
            "accuracy": float(correct.mean())}


def green_precision_recall(symbol, truth_symbol):
    pred = np.isin(symbol, list(GREEN_SYMBOLS))
    truth = np.isin(truth_symbol, list(GREEN_SYMBOLS))
    tp = int((pred & truth).sum())
    return {"precision": tp / pred.sum() if pred.sum() else None,
            "recall": tp / truth.sum() if truth.sum() else None}


# ---------------------------------------------------------------- 全管线
def run(ev: Evidence, params: StrideParams = StrideParams(),
        frame_mask=None, topk=20):
    """S1->S6 一次跑完，返回 (result, summary, ledger)。"""
    result = classify(ev, params)
    frame = np.ones(ev.shape, bool) if frame_mask is None else frame_mask
    area = ev.cell_area
    ledger = Ledger()
    # S1 证据面积 / S4 符号面积 / S6 分层面积，逐阶段守恒
    ledger.record("S1_evidence", {"frame": float(frame.sum() * area)})
    sym_areas = {}
    for s in np.unique(result["symbol"][frame]):
        sym_areas[str(s)] = float(
            ((result["symbol"] == s) & frame).sum() * area)
    ledger.record("S4_symbol", sym_areas)
    layer_areas = {}
    for lay in Layer:
        layer_areas[lay.value] = float(
            ((result["layer"] == lay.value) & frame).sum() * area)
    ledger.record("S6_layer", layer_areas)
    status, detail = ledger.check()
    evidence_mask = ev.point_density > 0
    tg = true_green_ratio(result["symbol"], evidence_mask, frame, area)
    unk = (result["layer"] == Layer.UNKNOWN.value) & frame
    causes = {}
    for c in UnknownCause:
        causes[c.value] = float(
            (unk & (result["unknown_cause"] == c.value)).sum() * area)
    summary = {
        "source_note": ev.source_note,
        "frame_m2": float(frame.sum() * area),
        "layer_m2": layer_areas,
        "symbol_m2": sym_areas,
        "unknown_share": float(unk.sum() / frame.sum())
        if frame.sum() else None,
        "unknown_causes_m2": causes,
        "true_green": tg,
        "ledger_status": status,
        "ledger_detail": detail,
        "z_order": dict(Z_ORDER),
        "topk_survey": topk_survey_points(result, ev, k=topk),
    }
    return result, summary, ledger
