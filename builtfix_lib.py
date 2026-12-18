# -*- coding: utf-8 -*-
"""人工轮廓规整库（builtfix 批）：规则几何拟合＋同口径心电图度量。

量测指标与 audit_built.py 逐字同口径（抖动/阶梯/往复/DP 偏离/直角度/
圆弧 RMS），保证规整前后复测可比。

拟合器原则（人工轮廓惯性则）：
- 拐点由 DP(容差) 定骨架——大幅真折点（齿/楔/台阶/街道转角，
  幅值 >> 容差）天然保留；
- 骨架段逐段判形：直线（TLS 拟合或弦线噪声门）／圆弧（Kasa）／
  保留 DP 链（自由曲线，复测如实列残留）；
- 正交模式：主导方向对吸附（建筑/平台面）；
- 守卫：面积比、Hausdorff、有效性、心电图度必须严格改善，
  任一不过 → 回退更小容差 → 再不过 → 原样保留并标记。
"""
import math
import numpy as np
from shapely.geometry import (LineString, Polygon, MultiPolygon,
                             Point, GeometryCollection)
from shapely.ops import unary_union


# ---------------- 同口径指标（源自 audit_built.py） ----------------

def _clean(pts, closed):
    P = [tuple(map(float, p)) for p in pts]
    out = []
    for p in P:
        if not out or math.hypot(p[0] - out[-1][0],
                                 p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    if closed and len(out) > 1 and math.hypot(
            out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= 1e-6:
        out.pop()
    return np.array(out, float)


def _turns(P, closed):
    n = len(P)
    idx = range(n) if closed else range(1, n - 1)
    E = []
    m = n if closed else n - 1
    for i in range(m):
        a = P[i]
        b = P[(i + 1) % n] if closed else P[i + 1]
        E.append(b - a)
    E = np.array(E)
    az = np.degrees(np.arctan2(E[:, 1], E[:, 0]))
    turns = {}
    for v in idx:
        e_in = az[(v - 1) % len(az)] if closed else az[v - 1]
        e_out = az[v % len(az)] if closed else az[v]
        t = (e_out - e_in + 180.0) % 360.0 - 180.0
        turns[v] = t
    return turns, E


def _dev_stats(orig_pts, simp_geom):
    if simp_geom is None or simp_geom.is_empty:
        return None, None
    d = np.array([Point(p).distance(simp_geom) for p in orig_pts])
    return float(np.sqrt((d ** 2).mean())), float(d.max())


def _simplify(P, closed, tol):
    try:
        if closed:
            g = Polygon(P)
            if not g.is_valid:
                g = g.buffer(0)
            s = g.simplify(tol, preserve_topology=True)
            if isinstance(s, MultiPolygon):
                s = max(s.geoms, key=lambda q: q.area)
            ring = np.array(s.exterior.coords)
            return len(ring) - 1, s.boundary
        else:
            g = LineString(P)
            s = g.simplify(tol, preserve_topology=False)
            return len(s.coords), s
    except Exception:
        return None, None


def _circle_fit(P):
    x, y = P[:, 0], P[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones(len(P))]
    b = x ** 2 + y ** 2
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except Exception:
        return None, None
    cx, cy, c = sol
    r2 = c + cx ** 2 + cy ** 2
    if r2 <= 0:
        return None, None
    r = math.sqrt(r2)
    d = np.abs(np.hypot(x - cx, y - cy) - r)
    return float(np.sqrt((d ** 2).mean())), r


def metrics(pts, closed):
    P = _clean(pts, closed)
    m = {'n_pts': int(len(P))}
    if len(P) < (3 if closed else 2):
        m.update(perim=0.0, verdict='存疑', plan='', note='点数不足')
        return m, P
    turns, E = _turns(P, closed)
    elen = np.hypot(E[:, 0], E[:, 1])
    perim = float(elen.sum())
    m['perim'] = perim
    m['dens10'] = len(P) / perim * 10.0 if perim > 0 else 0.0
    # jitter vertices: small turn + short adjacent edge
    jit = 0
    for v, t in turns.items():
        if closed:
            adj = min(elen[(v-1) % len(elen)], elen[v % len(elen)])
        else:
            adj = min(elen[v-1], elen[v])
        if 3.0 <= abs(t) <= 40.0 and adj < 1.5:
            jit += 1
    m['jitter'] = jit
    # staircase steps: near-90deg turns on short edges, alternating sign
    step_signs = []
    for v, t in turns.items():
        if closed:
            adj = min(elen[(v-1) % len(elen)], elen[v % len(elen)])
        else:
            adj = min(elen[v-1], elen[v])
        if 55.0 <= abs(t) <= 125.0 and adj < 1.6:
            step_signs.append(1 if t > 0 else -1)
    steps = sum(1 for a, b in zip(step_signs, step_signs[1:]) if a * b < 0)
    m['steps'] = steps
    # reversals: sign changes among turns with |t|>=5
    seq = [turns[v] for v in sorted(turns) if abs(turns[v]) >= 5.0]
    rev = 0
    for a, b in zip(seq, seq[1:]):
        if a * b < 0:
            rev += 1
    m['reversals'] = rev
    for tol, tag in ((0.30, 'dp30'), (0.60, 'dp60')):
        n_s, sg = _simplify(P, closed, tol)
        rms, mx = _dev_stats(P, sg)
        m[tag+'_n'] = n_s
        m[tag+'_rms'] = rms
        m[tag+'_max'] = mx
        m[tag+'_keep'] = (n_s / len(P)) if n_s else None
    # ortho fraction on DP0.35 simplified ring
    m['ortho'] = None
    if closed:
        n35, _ = _simplify(P, True, 0.35)
        try:
            g = Polygon(P)
            if not g.is_valid:
                g = g.buffer(0)
            s = g.simplify(0.35, preserve_topology=True)
            if isinstance(s, MultiPolygon):
                s = max(s.geoms, key=lambda q: q.area)
            SP = _clean(np.array(s.exterior.coords), True)
            if len(SP) >= 4:
                st, _ = _turns(SP, True)
                ok = sum(1 for t in st.values() if abs(t) <= 12 or abs(abs(t)-90) <= 12)
                m['ortho'] = ok / len(st)
        except Exception:
            pass
    m['circ_rms'], m['circ_r'] = (None, None)
    if len(P) >= 8:
        m['circ_rms'], m['circ_r'] = _circle_fit(P)
    # ---- verdict (v2) ----
    dp60max = m.get('dp60_max')
    noise = jit + steps
    if perim < 5.0 and noise <= 1:
        m['verdict'] = '合格'; m['plan'] = ''; m['note'] = '微小对象（周长<5 m），符号尺度处理'
    elif dp60max is not None and dp60max <= 0.05:
        m['verdict'] = '合格'; m['plan'] = ''
        m['note'] = '顶点密但形状合规（DP0.6 偏离≤5 cm，属导出/量测密点）'
    elif closed and perim > 800.0:
        jd = jit / perim * 100.0 if perim else 0.0
        m['note'] = '大型/网络型面：DP 简化会跨越细长走廊，偏离指标不适用；按抖动密度判'
        if jd >= 2.0:
            m['verdict'] = '需规整'; m['plan'] = '分段处理（真实转角保留＋接触段重描）'
        else:
            m['verdict'] = '合格'
    elif jit == 0 and steps == 0 and not closed:
        m['verdict'] = '合格'; m['plan'] = ''
        m['note'] = '平滑线形，无抖动/阶梯顶点（曲率本身不算心电图）'
    elif jit == 0 and steps == 0 and closed and m['ortho'] is not None and m['ortho'] >= 0.85:
        m['verdict'] = '合格'; m['plan'] = ''
        m['note'] = '正交轮廓，凹凸为真实分格'
    elif jit == 0 and steps == 0 and closed and m['circ_rms'] is not None and m['circ_rms'] <= 0.15:
        m['verdict'] = '合格'; m['plan'] = ''; m['note'] = '圆弧轮廓拟合良好'
    elif jit == 0 and steps == 0 and closed:
        m['verdict'] = '存疑'; m['plan'] = ''
        m['note'] = '光滑自由曲线、无抖动：是否设计曲线需正射核对后定（不许默认抹平）'
    elif jit <= 2 and steps <= 1 and dp60max is not None and dp60max <= 0.45:
        m['verdict'] = '合格'; m['plan'] = ''; m['note'] = ''
    elif dp60max is not None and dp60max <= 0.90:
        m['verdict'] = '需规整'
        if closed and m['ortho'] is not None and m['ortho'] >= 0.65:
            m['plan'] = '直角化'
        elif m['circ_rms'] is not None and m['circ_rms'] <= 0.20:
            m['plan'] = '弧拟合'
        elif closed:
            m['plan'] = '直线化（分段）'
        else:
            m['plan'] = '直线化'
        m['note'] = ''
    else:
        m['verdict'] = '存疑'; m['plan'] = ''
        m['note'] = '抖动存在但 0.9 m 内无规则拟合：需正射干净段读形/LAS 剖面/实勘定形'
    return m, P


def verdict_of(pts, closed):
    m, P = metrics(pts, closed)
    return m


def noise(pts, closed):
    m, _P = metrics(pts, closed)
    return (m.get('jitter') or 0) + (m.get('steps') or 0), m


# ---------------- 拟合器 ----------------

def _tls_line(P):
    """总最小二乘直线：返回 (质心, 单位方向, rms, maxdev)。"""
    c = P.mean(axis=0)
    Q = P - c
    try:
        _, _, vt = np.linalg.svd(Q, full_matrices=False)
    except Exception:
        return c, np.array([1.0, 0.0]), 1e9, 1e9
    d = vt[0]
    n = np.array([-d[1], d[0]])
    dev = Q @ n
    return c, d, float(np.sqrt((dev ** 2).mean())), \
        float(np.abs(dev).max())


def _seg_classify(P, closed_seg=False):
    """一段原始点链（两端为角点）判形：
    ('line', (c, d)) / ('arc', (cx, cy, r)) / ('chain', None)。
    直线两道门：TLS 拟合优（rms≤0.18, max≤0.45），或弦线噪声门
    （栅格阶梯绕直边：对弦线 rms≤0.40、max≤0.95、TLS 向与弦向
    差 ≤10°）→ 取 TLS 线（角点在重建时以相邻线交点定）。"""
    if len(P) <= 2:
        return 'line', None
    c, d, rms, mx = _tls_line(P)
    chord = P[-1] - P[0]
    cl = math.hypot(*chord)
    if cl < 1e-9:
        return 'chain', None
    cd = chord / cl
    # 对弦线的偏离
    n = np.array([-cd[1], cd[0]])
    dev = (P - P[0]) @ n
    crms = float(np.sqrt((dev ** 2).mean()))
    cmax = float(np.abs(dev).max())
    if rms <= 0.18 and mx <= 0.45:
        return 'line', (c, d)
    # 圆弧先于噪声门试（真弧的弦偏离是系统性的，不许被噪声门吞）
    if len(P) >= 5 and cl >= 4.0:
        res = _circle_fit_full(P)
        if res is not None:
            crms, (_cx, _cy, r) = res
            if crms <= 0.15 and 3.0 <= r <= 500.0:
                # 弧张角须够大且偏离弦线显著（区别于近直噪声）
                if cmax >= 0.35:
                    return 'arc', res
    if crms <= 0.40 and cmax <= 0.95:
        ang = math.degrees(math.acos(min(1.0, abs(float(d @ cd)))))
        if ang <= 10.0:
            return 'line', (c, d)
    return 'chain', None


def _circle_fit_full(P):
    x, y = P[:, 0], P[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones(len(P))]
    b = x ** 2 + y ** 2
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except Exception:
        return None
    cx, cy, c = sol
    r2 = c + cx ** 2 + cy ** 2
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    d = np.abs(np.hypot(x - cx, y - cy) - r)
    return (float(np.sqrt((d ** 2).mean())), (cx, cy, r))


def _arc_points(p0, p1, cen, r, sag=0.05):
    cx, cy = cen
    a0 = math.atan2(p0[1] - cy, p0[0] - cx)
    a1 = math.atan2(p1[1] - cy, p1[0] - cx)
    # 取与原链同向的扫角（调用方保证 p0→p1 沿环向）
    da = (a1 - a0) % (2 * math.pi)
    if da > math.pi:
        da -= 2 * math.pi
    if da == 0:
        return [tuple(p0), tuple(p1)]
    step = 2 * math.acos(max(-1.0, min(1.0, 1 - sag / r))) \
        if r > sag else abs(da)
    nseg = max(1, int(math.ceil(abs(da) / max(step, 1e-6))))
    pts = []
    for i in range(nseg + 1):
        a = a0 + da * i / nseg
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts[0] = tuple(p0)
    pts[-1] = tuple(p1)
    return pts


def _line_intersect(l1, l2):
    (c1, d1), (c2, d2) = l1, l2
    A = np.column_stack([d1, -d2])
    det = np.linalg.det(A)
    if abs(det) < 1e-9:
        return None
    t = np.linalg.solve(A, c2 - c1)
    return c1 + t[0] * d1


def _dp_corners(P, tol):
    """闭环 DP 骨架角点在原环中的下标（升序）。"""
    g = Polygon(P)
    if not g.is_valid:
        g = g.buffer(0)
        if isinstance(g, MultiPolygon):
            g = max(g.geoms, key=lambda q: q.area)
        P = _clean(list(g.exterior.coords), True)
    s = g.simplify(tol, preserve_topology=True)
    if isinstance(s, MultiPolygon):
        s = max(s.geoms, key=lambda q: q.area)
    skel = _clean(list(s.exterior.coords), True)
    idx = []
    used = set()
    for sp in skel:
        d = np.hypot(P[:, 0] - sp[0], P[:, 1] - sp[1])
        j = int(np.argmin(d))
        if d[j] > 1e-6 or j in used:
            # DP 点应为原顶点；容差外则就近未用点
            order = np.argsort(d)
            j = next(int(k) for k in order if int(k) not in used)
        used.add(j)
        idx.append(j)
    return sorted(idx), P


def _step_runs(P, closed):
    """审计阶梯签名游程：连续 ≥2 个阶梯顶点（转角 55–125°、
    相邻边 <1.6 m、符号交替）构成的下标区间 [i0, i1]（含两端
    非阶梯锚点）。真齿（ISL-03 齿深边 2.62 m）相邻边 ≥1.6 m
    不入签名，天然不受影响。"""
    n = len(P)
    if n < 4:
        return []
    turns, E = _turns(P, closed)
    elen = np.hypot(E[:, 0], E[:, 1])

    def _is_step(v):
        # 塌缩口径严于审计计数口径：两条邻边都短才算阶梯内点；
        # 任一邻边为长边的顶点是真角点/锚点，断游程（如矩形角
        # 点邻接锯齿边的情形）。
        if closed:
            adj = max(elen[(v - 1) % len(elen)], elen[v % len(elen)])
        else:
            adj = max(elen[v - 1], elen[v])
        t = turns.get(v, 0.0)
        return 55.0 <= abs(t) <= 125.0 and adj < 1.7, \
            (1 if t > 0 else -1)

    flags = {}
    for v in turns:
        s, sgn = _is_step(v)
        if s:
            flags[v] = sgn
    runs = []
    if closed:
        # 环形：找最长连续（下标模 n）且符号交替的阶梯顶点串
        keys = sorted(flags)
        if len(keys) >= 2 and len(keys) < n:
            # 线性化：从任一非阶梯点起展开
            start = next(i for i in range(n) if i not in flags)
            seq = [(start + k) % n for k in range(n)]
            cur = []
            for v in seq:
                if v in flags and (not cur or
                                   flags[v] == -flags[cur[-1]]):
                    cur.append(v)
                elif v in flags and cur and flags[v] != -flags[cur[-1]]:
                    if len(cur) >= 2:
                        runs.append(cur)
                    cur = [v]
                else:
                    if len(cur) >= 2:
                        runs.append(cur)
                    cur = []
            if len(cur) >= 2:
                runs.append(cur)
    else:
        cur = []
        for v in sorted(flags):
            if cur and (v != cur[-1] + 1 or flags[v] == flags[cur[-1]]):
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
            cur.append(v)
        if len(cur) >= 2:
            runs.append(cur)
    # 游程 → 锚点区间：[首阶梯点的前一点, 末阶梯点的后一点]
    out = []
    for r in runs:
        if closed:
            a = (r[0] - 1) % n
            b = (r[-1] + 1) % n
        else:
            a = r[0] - 1
            b = r[-1] + 1
            if a < 0 or b > n - 1:
                continue
        out.append((a, b))
    return out


def _collapse_step_runs(P, closed):
    """把阶梯游程替换为锚点和弦。返回 (新点阵, 塌缩游程数)。"""
    runs = _step_runs(P, closed)
    if not runs:
        return P, 0
    n = len(P)
    drop = set()
    keep_anchor = set()
    for a, b in runs:
        keep_anchor.add(a)
        keep_anchor.add(b)
        if closed:
            j = (a + 1) % n
            while j != b:
                drop.add(j)
                j = (j + 1) % n
        else:
            for j in range(a + 1, b):
                drop.add(j)
    keep = [P[i] for i in range(n)
            if i not in drop or i in keep_anchor]
    # 闭环锚点可能重复（游程相邻）——去重
    out = []
    for p in keep:
        if not out or math.hypot(p[0] - out[-1][0],
                                 p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    if closed and len(out) > 1 and math.hypot(
            out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= 1e-6:
        out.pop()
    return np.array(out, float), len(runs)


def regularise_ring(pts, mode='auto', tol=0.30, ortho_snap=False):
    """闭环规整。返回 (new_pts 或 None, 说明)。
    new_pts 为不含重复尾点的点列；None 表示守卫不过、保留原环。"""
    P = _clean(pts, True)
    if len(P) < 4:
        return None, '点数不足'
    _n0 = len(P)
    P, _nruns = _collapse_step_runs(P, True)
    if len(P) == 3:
        return [tuple(q) for q in P], 'ok-collapsed'
    if len(P) < 3:
        return None, '塌缩后点数不足'
    old_noise, _ = noise(P, True)
    if old_noise == 0:
        if len(P) != _n0:
            return [tuple(q) for q in P], 'ok-collapsed'
        return None, '已干净'
    try:
        idx, P = _dp_corners(P, tol)
    except Exception as e:
        return None, f'DP 失败 {e}'
    if len(idx) < 3:
        return None, '骨架角点不足'
    n = len(P)
    segs = []          # (kind, prim, corner_start_idx)
    for si, i0 in enumerate(idx):
        i1 = idx[(si + 1) % len(idx)]
        chain = []
        j = i0
        while True:
            chain.append(P[j])
            if j == i1:
                break
            j = (j + 1) % n
        chain = np.array(chain)
        kind, prim = _seg_classify(chain)
        segs.append([kind, prim, chain])
    # 正交吸附：直线段方向向主导轴对齐
    if ortho_snap:
        angs = []
        for kind, prim, chain in segs:
            if kind == 'line' and prim is not None:
                c, d = prim
                L = math.hypot(*(chain[-1] - chain[0]))
                angs.append((math.degrees(math.atan2(d[1], d[0])) % 90.0,
                             max(L, 1e-6)))
        if angs:
            # 长度加权圆均值（90° 周期）
            sx = sum(w * math.cos(math.radians(4 * a)) for a, w in angs)
            sy = sum(w * math.sin(math.radians(4 * a)) for a, w in angs)
            th0 = math.degrees(math.atan2(sy, sx)) / 4.0 % 90.0
            for s in segs:
                if s[0] == 'line' and s[1] is not None:
                    c, d = s[1]
                    a = math.degrees(math.atan2(d[1], d[0]))
                    for base in (th0, th0 + 90.0):
                        da = (a - base + 180.0) % 360.0 - 180.0
                        if abs(da) <= 8.0:
                            na = math.radians(base if da == da
                                              else a)
                            # 吸附到 base 的最近等价角
                            k = round((a - base) / 180.0)
                            na = math.radians(base + 180.0 * k)
                            s[1] = (c, np.array([math.cos(na),
                                                 math.sin(na)]))
                            break
    # 角点重定：相邻原始段交点（line-line 交点优先）
    corners = []
    for si in range(len(segs)):
        prev = segs[si - 1]
        cur = segs[si]
        corner_orig = cur[2][0]
        pt = None
        if prev[0] == 'line' and cur[0] == 'line' \
                and prev[1] is not None and cur[1] is not None:
            ip = _line_intersect(prev[1], cur[1])
            if ip is not None and math.hypot(
                    *(ip - corner_orig)) <= 1.2:
                pt = ip
        if pt is None:
            pt = corner_orig
        corners.append(np.array(pt, float))
    # 逐段出点
    out = []
    for si, (kind, prim, chain) in enumerate(segs):
        p0 = corners[si]
        p1 = corners[(si + 1) % len(segs)]
        if kind == 'line':
            out.append(tuple(p0))
        elif kind == 'arc':
            rms, (cx, cy, r) = prim
            # 弧须过两角点：以角点到圆心距离均值微调半径
            r2 = 0.5 * (math.hypot(*(p0 - (cx, cy))) +
                        math.hypot(*(p1 - (cx, cy))))
            ap = _arc_points(p0, p1, (cx, cy), r2)
            out.extend(ap[:-1])
        else:  # chain：DP(0.25) 细链（角点替换首尾）
            try:
                ls = LineString(chain).simplify(0.25,
                                                preserve_topology=False)
                cp = [tuple(q) for q in ls.coords]
            except Exception:
                cp = [tuple(q) for q in chain]
            cp[0] = tuple(p0)
            cp[-1] = tuple(p1)
            out.extend(cp[:-1])
    if len(out) < 3:
        return None, '出点不足'
    return out, 'ok'


def _dev_guard(old, new, cap_new, grid=False):
    """非对称偏离守卫（顶点口径）：
    - 新→旧：新几何任一顶点离旧界 ≤ cap_new（拟合不许游离
      出原界带宽，防切掉真实特征）；
    - 旧→新（strict）：绝大多数顶点 ≤0.9；超限者只许是孤立
      尖刺（原环自身的差分尖刺，邻点偏离 ≤0.65）、偏离
      ≤1.6、个数 ≤ max(3, 顶点数 0.5%)。
    - 旧→新（grid，栅格多边形化源）：阶梯角点本身即伪差，
      逐点 ≤1.5 即可，不设孤立要求；安全侧由新→旧承担。"""
    try:
        ob = old.boundary
        nb = new.boundary
        dv_new = [Point(p).distance(ob)
                  for p in _all_coords(new)]
        if dv_new and max(dv_new) > cap_new:
            return False, f'新界偏离 {max(dv_new):.2f}'
        for ring_old, ring_new in _ring_pairs(old, new):
            P = np.array(ring_old)
            if len(P) < 2:
                continue
            d = np.array([Point(p).distance(nb) for p in P])
            if grid:
                if len(d) and d.max() > 1.5:
                    return False, f'旧界偏离 {d.max():.2f}'
                continue
            over = d > 0.9
            if not over.any():
                continue
            idxs = np.where(over)[0]
            allow = max(3, int(0.005 * len(P)))
            if len(idxs) > allow:
                return False, f'旧界超限点 {len(idxs)} 个'
            m = len(P)
            for j in idxs:
                if d[j] > 1.6:
                    return False, f'旧界偏离 {d[j]:.2f}'
                nb1 = d[(j - 1) % m]
                nb2 = d[(j + 1) % m]
                if max(nb1, nb2) > 0.65:
                    return False, '旧界超限非孤立尖刺'
        return True, ''
    except Exception as e:
        return False, f'偏离守卫异常 {e}'


def _all_coords(g):
    if isinstance(g, MultiPolygon):
        out = []
        for q in g.geoms:
            out += _all_coords(q)
        return out
    pts = list(g.exterior.coords)
    for r in g.interiors:
        pts += list(r.coords)
    return pts


def _ring_pairs(old, new):
    """(旧环, 新占位) 对：偏离逐旧环算（新界用整体 boundary）。"""
    olds = []
    if isinstance(old, MultiPolygon):
        for q in old.geoms:
            olds += _ring_pairs(q, new)
        return olds
    olds.append((list(old.exterior.coords), None))
    for r in old.interiors:
        olds.append((list(r.coords), None))
    return olds


def _collapse_lite(geom):
    """保底梯队：只塌缩阶梯游程＋DP(0.25) 微简化，不做段拟合。
    复杂花园边等全拟合面积漂移过大时用；阶梯（构造伪差）
    仍被清除，边界位置基本不动。"""
    def _ring(pts, closed=True):
        P = _clean(pts, True)
        P, nr = _collapse_step_runs(P, True)
        if len(P) < 3:
            return None
        try:
            ls = Polygon(P).simplify(0.25, preserve_topology=True)
            if isinstance(ls, MultiPolygon):
                ls = max(ls.geoms, key=lambda q: q.area)
            return [tuple(q) for q in ls.exterior.coords][:-1]
        except Exception:
            return [tuple(q) for q in P]
    if isinstance(geom, MultiPolygon):
        parts = []
        for q in geom.geoms:
            nq = _collapse_lite(q)
            if nq is None:
                return None
            parts.append(nq)
        try:
            return unary_union(parts)
        except Exception:
            return None
    ext = _ring(list(geom.exterior.coords))
    if ext is None:
        return None
    holes = []
    for r in geom.interiors:
        h = _ring(list(r.coords))
        holes.append(h if h is not None else
                     [tuple(q) for q in r.coords][:-1])
    try:
        ng = Polygon(ext, holes if holes else None)
        if not ng.is_valid:
            ng = ng.buffer(0)
            if isinstance(ng, MultiPolygon):
                ng = max(ng.geoms, key=lambda q: q.area)
        if ng.is_empty or ng.geom_type != 'Polygon':
            return None
        return ng
    except Exception:
        return None


def _regularise_polygon_inner(geom, mode='auto', tol=0.30,
                              ortho_snap=False, area_tol=0.03,
                              area_abs=2.0, haus_max=1.0, grid=False):
    if geom is None or geom.is_empty:
        return geom, 'kept:空'
    if isinstance(geom, MultiPolygon):
        parts = []
        changed = False
        for q in geom.geoms:
            nq, st = _regularise_polygon_inner(
                q, mode, tol, ortho_snap, area_tol, area_abs,
                haus_max, grid)
            parts.append(nq)
            changed = changed or st == 'fitted'
        if not changed:
            return geom, 'kept:分量均未过守卫'
        try:
            u = unary_union(parts)
        except Exception:
            return geom, 'kept:并集失败'
        return u, 'fitted'
    if isinstance(geom, GeometryCollection):
        # v6.62r2：差分/并集偶得 GeometryCollection（多边形＋低维
        # 残件），无 .exterior——只取多边形分量按 MultiPolygon
        # 同法处理；无多边形分量则原样保留。UBC r2 实测触发
        # （campus 床恢复后某面差分出集合，终局规整崩溃）。
        _polys = []
        for g in geom.geoms:
            if isinstance(g, Polygon):
                _polys.append(g)
            elif isinstance(g, MultiPolygon):
                _polys.extend(list(g.geoms))
        if not _polys:
            return geom, 'kept:非多边形分量'
        return _regularise_polygon_inner(
            MultiPolygon(_polys) if len(_polys) > 1 else _polys[0],
            mode, tol, ortho_snap, area_tol, area_abs, haus_max, grid)
    old_noise = (noise(list(geom.exterior.coords), True)[0] +
                 sum(noise(list(r.coords), True)[0]
                     for r in geom.interiors))
    if old_noise == 0:
        return geom, 'kept:已干净'
    rings = []
    ext, st = regularise_ring(list(geom.exterior.coords),
                              mode, tol, ortho_snap)
    if ext is None:
        # 容差减半再试
        ext, st = regularise_ring(list(geom.exterior.coords),
                                  mode, tol * 0.55, ortho_snap)
        if ext is None:
            return geom, f'kept:外环{st}'
    rings.append(ext)
    for r in geom.interiors:
        ir, _st = regularise_ring(list(r.coords), mode, tol,
                                  ortho_snap)
        rings.append(ir if ir is not None else
                     [tuple(q) for q in r.coords][:-1])
    try:
        ng = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        if not ng.is_valid:
            ng = ng.buffer(0)
            if isinstance(ng, MultiPolygon):
                ng = max(ng.geoms, key=lambda q: q.area)
        if ng.is_empty or ng.geom_type != 'Polygon':
            return geom, 'kept:结果无效'
    except Exception as e:
        return geom, f'kept:构造失败 {e}'
    # 守卫
    if geom.area > 0:
        da = abs(ng.area - geom.area)
        if da > max(area_tol * geom.area, area_abs):
            return geom, f'kept:面积变 {da:.1f} m²'
    okd, why = _dev_guard(geom, ng, haus_max, grid=grid)
    if not okd:
        return geom, f'kept:{why}'
    new_noise = (noise(list(ng.exterior.coords), True)[0] +
                 sum(noise(list(r.coords), True)[0]
                     for r in ng.interiors))
    if new_noise >= old_noise:
        return geom, f'kept:心电图度未改善 {old_noise}→{new_noise}'
    return ng, 'fitted'


def regularise_polygon(geom, mode='auto', tol=0.30, ortho_snap=False,
                       area_tol=0.03, area_abs=2.0, haus_max=1.0,
                       grid=False, lite_fallback=True):
    """多边形规整＋守卫。返回 (geom, 状态)。
    状态：'fitted' / 'fitted-lite'（保底梯队）/ 'kept:<原因>'。"""
    ng, st = _regularise_polygon_inner(geom, mode, tol, ortho_snap,
                                       area_tol, area_abs, haus_max,
                                       grid)
    if st == 'fitted' or not lite_fallback:
        return ng, st
    if geom is None or geom.is_empty:
        return ng, st
    try:
        old_noise = poly_noise_of(geom)
        if old_noise == 0:
            return ng, st
        lg = _collapse_lite(geom)
        if lg is None or lg.is_empty:
            return ng, st
        if geom.area > 0:
            da = abs(lg.area - geom.area)
            if da > max(0.01 * geom.area, 1.0):
                return ng, st
        okd, _why = _dev_guard(geom, lg, haus_max, grid=grid)
        if not okd:
            return ng, st
        if poly_noise_of(lg) >= old_noise:
            return ng, st
        return lg, 'fitted-lite'
    except Exception:
        return ng, st


def poly_noise_of(g):
    if g is None or g.is_empty:
        return 0
    if isinstance(g, MultiPolygon):
        return sum(poly_noise_of(q) for q in g.geoms)
    n = noise(list(g.exterior.coords), True)[0]
    for r in g.interiors:
        n += noise(list(r.coords), True)[0]
    return n


def regularise_line(pts, tol=0.30, max_dev=0.45):
    """开折线规整（道路中心线）：端点固定，DP 骨架＋逐段判形；
    守卫：全点对新线距离 ≤ max_dev、长度变 ≤1.5%、噪声严格
    改善。返回 (new_pts 或 None, 说明)。"""
    P = _clean(pts, False)
    if len(P) < 3:
        return None, '点数不足'
    old_noise, _ = noise(P, False)
    if old_noise == 0:
        return None, '已干净'
    P, _nr = _collapse_step_runs(P, False)
    if len(P) < 3:
        return None, '塌缩后点数不足'
    try:
        ls = LineString(P)
        s = ls.simplify(tol, preserve_topology=False)
        skel = [tuple(q) for q in s.coords]
    except Exception as e:
        return None, f'DP 失败 {e}'
    if len(skel) < 2:
        return None, '骨架不足'
    # 骨架点在原线中的下标
    idx = []
    used = set()
    for sp in skel:
        d = np.hypot(P[:, 0] - sp[0], P[:, 1] - sp[1])
        order = np.argsort(d)
        j = next(int(k) for k in order if int(k) not in used)
        used.add(j)
        idx.append(j)
    idx = sorted(idx)
    if idx[0] != 0:
        idx = [0] + idx
    if idx[-1] != len(P) - 1:
        idx = idx + [len(P) - 1]
    out = []
    for si in range(len(idx) - 1):
        chain = P[idx[si]:idx[si + 1] + 1]
        kind, prim = _seg_classify(chain)
        p0, p1 = chain[0], chain[-1]
        if kind == 'line':
            if si == 0:
                out.append(tuple(p0))
            out.append(tuple(p1))
        elif kind == 'arc':
            rms, (cx, cy, r) = prim
            r2 = 0.5 * (math.hypot(*(p0 - (cx, cy))) +
                        math.hypot(*(p1 - (cx, cy))))
            ap = _arc_points(p0, p1, (cx, cy), r2)
            if si == 0:
                out.extend(ap)
            else:
                out.extend(ap[1:])
        else:
            cp = [tuple(q) for q in chain]
            if si == 0:
                out.extend(cp)
            else:
                out.extend(cp[1:])
    if len(out) < 2:
        return None, '出点不足'
    nl = LineString(out)
    dev = max(Point(p).distance(nl) for p in P)
    if dev > max_dev:
        return None, f'偏离 {dev:.2f}'
    lo = LineString(P).length
    if lo > 0 and abs(nl.length - lo) / lo > 0.015:
        return None, '长度变超限'
    new_noise, _ = noise(out, False)
    if new_noise >= old_noise:
        return None, f'心电图度未改善 {old_noise}→{new_noise}'
    return out, 'ok'
