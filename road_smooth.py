"""v6.69 道路线符号平滑（接 _r22_smooth_polyline，节点钉住 + 漂移封顶）。

背景：v6.68 线符号只走 _chaikin_capped（对 2–3 m 波长栅格锯齿无力），
_r22_smooth_polyline 写好却无调用点，图面道路「生硬」（PATCH12）。

规则（全部是项目判断，不是条文——ISSprOM 对道路平滑后的位置容差沉默）：
  * 端点恒不动；
  * 路口节点（同一顶点出现在 ≥2 条路段中，坐标 1 cm 量化）钉住，
    折线在钉住点处切开，各子链端点钉住后分别平滑；
  * 每个平滑点到**原折线**的距离 ≤ cap_m（默认 0.5 m，与 v6.39
    _chaikin_capped 同口径），超限点沿「点→原线最近点」方向拉回至上限；
  * 任何失败回退原线（不平滑也不失真）。
纯函数、仅依赖 math；平滑器由调用方传入（生产为 _r22_smooth_polyline）。
"""
import math


def _q(p):
    return (round(p[0], 2), round(p[1], 2))


def pinned_nodes(polylines):
    """同一顶点出现在 ≥2 条不同折线中者（路口节点）。"""
    seen, out = {}, set()
    for i, pl in enumerate(polylines):
        for p in {_q(p) for p in pl}:
            if p in seen and seen[p] != i:
                out.add(p)
            seen.setdefault(p, i)
    return out


def _nearest_many(orig, pts):
    """向量化：每个点到 orig 折线的 (最近距离, 最近点)。"""
    import numpy as np
    A = np.asarray(orig[:-1], float)
    B = np.asarray(orig[1:], float)
    keep = np.any(A != B, axis=1)
    A, B = A[keep], B[keep]
    P = np.asarray(pts, float)
    if len(A) == 0 or len(P) == 0:
        return None, None
    V = B - A
    L2 = np.einsum("ij,ij->i", V, V)
    out_d = np.empty(len(P))
    out_q = np.empty((len(P), 2))
    step = max(1, 2_000_000 // max(len(A), 1))
    for s0 in range(0, len(P), step):
        Q = P[s0:s0 + step]
        W = Q[:, None, :] - A[None, :, :]
        t = np.clip(np.einsum("nmj,mj->nm", W, V) / L2[None, :], 0.0, 1.0)
        C = A[None, :, :] + t[:, :, None] * V[None, :, :]
        D = np.hypot(*(Q[:, None, :] - C).transpose(2, 0, 1))
        k = D.argmin(axis=1)
        idx = np.arange(len(Q))
        out_d[s0:s0 + step] = D[idx, k]
        out_q[s0:s0 + step] = C[idx, k]
    return out_d, out_q


def cap_drift(orig, smoothed, cap_m):
    """把 smoothed 各点拉回到距 orig ≤ cap_m；首末点原样。"""
    d, q = _nearest_many(orig, smoothed)
    if d is None:
        return list(orig)
    out = []
    n = len(smoothed)
    for i, (px, py) in enumerate(smoothed):
        if i == 0 or i == n - 1 or d[i] <= cap_m:
            out.append((px, py))
        else:
            r = cap_m / d[i]
            out.append((q[i][0] + (px - q[i][0]) * r,
                        q[i][1] + (py - q[i][1]) * r))
    return out


def max_drift(orig, smoothed):
    """smoothed 各点到 orig 折线的最大距离（测试/量测用）。"""
    d, _ = _nearest_many(orig, smoothed)
    return 0.0 if d is None else float(d.max())


def smooth_piece(pc, smoother, pinned=None, cap_m=0.5):
    """平滑一条路段折线。返回新折线（失败返回原线）。"""
    orig = [(float(p[0]), float(p[1])) for p in pc]
    if len(orig) < 3:
        return orig
    try:
        pinned = pinned or set()
        cuts = [0] + [i for i in range(1, len(orig) - 1)
                      if _q(orig[i]) in pinned] + [len(orig) - 1]
        out = []
        for a, b in zip(cuts, cuts[1:]):
            sub = orig[a:b + 1]
            if len(sub) < 3:
                piece = sub
            else:
                piece = [(float(x), float(y))
                         for x, y in smoother(sub, closed=False)]
                piece[0], piece[-1] = sub[0], sub[-1]
                piece = cap_drift(sub, piece, cap_m)
            out.extend(piece if not out else piece[1:])
        if len(out) < 2 or any(
                not (math.isfinite(x) and math.isfinite(y))
                for x, y in out):
            return orig
        return out
    except Exception:
        return orig
