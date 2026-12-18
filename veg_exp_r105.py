# -*- coding: utf-8 -*-
"""r105 植被五法实验 —— V1 场先行 / V2 影像描摹 / V3 身份分画法。

由 orienteering_map.main 在全部终局工序之后、落图之前按环境变量
ORIMAP_VEG_EXP 调用（V4 参数法、V5 颜色法不在本模块，分别在
main 调用点与 draw 色板处 env 门控）。

共同纪律（与台账既有裁定一致）：
- 等级不动：V1/V2 只换形状，等级取现行面在 1 m EN 格上的标签众数；
- 身份域（带/簇 unify 域）≥50% 的面豁免重塑（身份先行总纲）；
- 裁决/探针盘（L4 裁决圆＋q 点 15 m 盘）内旧面原样、新面切开；
- 新面一律减铺装/水面/住宅/施工/建筑与路径走廊（土地用途分配
  不借本实验改动，只改植被形状本身）。
"""
import numpy as np
from scipy import ndimage
from shapely.geometry import Point
from shapely.ops import unary_union
from rasterio.features import rasterize, shapes
from rasterio.transform import Affine

VEG = ("forest", "veg_slow", "veg_walk", "veg_fight",
       "under_slow", "under_fight")
CODE = {k: i + 1 for i, k in enumerate(VEG)}
KIND = {v: k for k, v in CODE.items()}


def _parts(p):
    from shapely.geometry import MultiPolygon, Polygon
    if p is None or p.is_empty:
        return []
    if isinstance(p, Polygon):
        return [p]
    if isinstance(p, MultiPolygon):
        return [g for g in p.geoms if not g.is_empty]
    out = []
    for g in getattr(p, "geoms", []):
        out.extend(_parts(g))
    return out


def _labels_en(areas, canopy, grid):
    """现行植被等级在 1 m EN 格上的**可见**标签栅格（按 draw_map
    真实绘制顺序合成：areas forest（z0.4 下层）→ canopy（z0.5）
    → areas pass-2 非植被面（z1，遮挡下层，置 0）→ areas pass-2
    植被面（z1）。不做遮挡会把被 park 盖住的冠层记录误读成
    可见绿、重塑时画到图面上——r103 退地工序正因此存在。）"""
    gh = grid.g_half
    W = int(round(2 * gh))
    tr = Affine(1.0, 0.0, -gh, 0.0, -1.0, gh)
    lab = np.zeros((W, W), dtype=np.int16)

    def _burn(pairs, zero=False):
        nonlocal lab
        for k, p in pairs:
            try:
                pe = grid.poly_to_en(p)
            except Exception:
                continue
            if pe is None or pe.is_empty:
                continue
            m = rasterize([(pe, 1)], out_shape=(W, W),
                          transform=tr, fill=0)
            if zero:
                lab = np.where(m > 0, 0, lab)
            else:
                lab = np.where(m > 0, CODE[k], lab)

    _burn([(k, p) for k, p in areas
           if k == "forest" and p is not None and not p.is_empty])
    _burn([(k, p) for k, p in canopy
           if k in CODE and p is not None and not p.is_empty])
    _burn([(k, p) for k, p in areas
           if k not in CODE and k not in ("forest", "campus")
           and p is not None and not p.is_empty], zero=True)
    va = [(k, p) for k, p in areas
          if k in CODE and k != "forest"
          and p is not None and not p.is_empty]
    va.sort(key=lambda kp: -kp[1].area)
    _burn(va)
    return lab, tr


def _fill_small_holes(mask, max_hole_cells):
    holes = ~mask
    comp, n = ndimage.label(holes, structure=np.ones((3, 3)))
    if n == 0:
        return mask
    border = set(np.unique(np.concatenate(
        [comp[0, :], comp[-1, :], comp[:, 0], comp[:, -1]])))
    sizes = ndimage.sum(holes, comp, range(1, n + 1))
    fill_ids = [i + 1 for i in range(n)
                if (i + 1) not in border and sizes[i] <= max_hole_cells]
    if fill_ids:
        mask = mask | np.isin(comp, fill_ids)
    return mask


def _mask_to_faces(mask, lab, grid, tr, min_area=120.0):
    """掩膜 + 标签栅格 → [(kind, poly_xy)]（EN 多边形化→平滑→转 xy）。
    等级口径（r105 首渲复盘后定）：**逐格保留现行标签**——场/影像
    只给域界（哪里是林地），格内等级分布照现行判级；整分量无标
    签者借最近标签（≤15 m）整级落，仍无则弃。分量 < min_area
    弃（制图最小斑块口径）。（首版「分量众数定级」实测把内部
    等级 homogenise：408 三窗全涨、绿总量反升——那是重判级、
    不是换形状，已废。）"""
    comp, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return [], {"comp": 0, "kept": 0}
    flat_c = comp.ravel().astype(np.int64)
    sizes = np.bincount(flat_c, minlength=n + 1)
    hist = np.bincount(flat_c * 8 + lab.ravel().astype(np.int64),
                       minlength=(n + 1) * 8).reshape(n + 1, 8)
    # 最近标签（供整分量无标签者借级）
    near_dist, _indt = ndimage.distance_transform_edt(
        lab == 0, return_distances=True, return_indices=True)
    near_lab = lab[_indt[0], _indt[1]]
    nhist = np.bincount(flat_c * 8 + near_lab.ravel().astype(np.int64),
                        minlength=(n + 1) * 8).reshape(n + 1, 8)
    code_img = np.where(mask, lab, 0).astype(np.int16)
    kept = 0
    for i in range(1, n + 1):
        if sizes[i] < min_area:
            code_img[comp == i] = 0
            continue
        if hist[i, 1:].sum() > 0:
            kept += 1
            continue
        med = float(np.median(near_dist[comp == i]))
        if med > 15.0 or nhist[i, 1:].sum() == 0:
            code_img[comp == i] = 0
            continue
        code = int(np.argmax(nhist[i, 1:])) + 1
        code_img[comp == i] = code
        kept += 1
    out = []
    if kept:
        from generalisation import _smooth_one_poly
        for geom, val in shapes(code_img, mask=code_img > 0,
                                transform=tr):
            from shapely.geometry import shape as _shape
            pe = _shape(geom)
            for part in _parts(pe):
                if part.area < min_area * 0.6:
                    continue
                sm = _smooth_one_poly(part, 1.2, 3.5,
                                      area_tol=0.12, rounds=2)
                if sm is None or sm.is_empty:
                    sm = part
                for q in _parts(sm):
                    pxy = grid.poly_to_xy(q)
                    for r in _parts(pxy):
                        if r.is_valid and not r.is_empty \
                                and r.area >= 25.0:
                            out.append((KIND[int(val)], r))
    return out, {"comp": int(n), "kept": int(kept)}


def _domain_gate(mask, lab, leash_m):
    """形状重塑的活动范围：场/影像掩膜与现行域互在 leash 内才采信
    （形状实验不做土地用途再分配）。lab>0 即现行域。"""
    old = lab > 0
    d_new = ndimage.distance_transform_edt(~mask)
    d_old = ndimage.distance_transform_edt(~old)
    return (mask & (d_old <= leash_m)) | (old & (d_new <= leash_m))


def _replace(areas, canopy, new_faces, exempt_u, protect_u,
             blockers_u, path_u, grid):
    """以 new_faces 替换 areas/canopy 中的植被面（豁免/保护域内的
    旧面保留、新面切开）；新面按与旧 areas/canopy 植被并集的重叠
    多数决定落哪一层。返回 (areas, canopy, stats)。"""
    old_a = unary_union([p for k, p in areas
                         if k in VEG and p is not None
                         and not p.is_empty]) \
        if any(k in VEG for k, p in areas) else None
    old_c = unary_union([p for k, p in canopy
                         if k in VEG and p is not None
                         and not p.is_empty]) \
        if any(k in VEG for k, p in canopy) else None

    def _kept(lst):
        """豁免（身份域 ≥50%）或触及保护盘的旧植被面整面保留
        （与 final_sheet_split「含探针点的面不拆」同口径）；
        其余植被面不保留、由新面替换。新面在豁免/保护域内
        被切开（见 cut_u），故不会与保留面重叠双画。"""
        out = []
        for k, p in lst:
            if k not in VEG or p is None or p.is_empty:
                out.append((k, p))
                continue
            keep = False
            if exempt_u is not None and not exempt_u.is_empty:
                if p.intersection(exempt_u).area >= 0.5 * p.area:
                    keep = True
            if not keep and protect_u is not None \
                    and not protect_u.is_empty:
                if p.intersection(protect_u).area > 0:
                    keep = True
            if keep:
                out.append((k, p))
        return out

    keep_a = _kept(areas)
    keep_c = _kept(canopy)
    cut_u = unary_union([x for x in (exempt_u, protect_u)
                         if x is not None and not x.is_empty]) \
        if (exempt_u is not None or protect_u is not None) else None
    n_a = n_c = 0
    for kind, p in new_faces:
        q = p
        try:
            if cut_u is not None:
                q = q.difference(cut_u)
            if blockers_u is not None:
                q = q.difference(blockers_u)
            if path_u is not None:
                q = q.difference(path_u)
        except Exception:
            continue
        for part in _parts(q):
            if part.area < 25.0 or not part.is_valid:
                continue
            oa = part.intersection(old_a).area if old_a is not None \
                else 0.0
            oc = part.intersection(old_c).area if old_c is not None \
                else 0.0
            if oc > oa:
                keep_c.append((kind, part))
                n_c += 1
            else:
                keep_a.append((kind, part))
                n_a += 1
    return keep_a, keep_c, {"new_a": n_a, "new_c": n_c}


def _blockers(areas, buildings):
    ps = [p for k, p in areas
          if k in ("paved", "water", "residential", "construction")
          and p is not None and not p.is_empty]
    ps += [p for p in (buildings or [])
           if p is not None and not p.is_empty]
    return unary_union(ps) if ps else None


def _protect_discs():
    discs = [Point(-99.0, 24.0).buffer(20.0),
             Point(-258.0, -65.0).buffer(18.0)]
    discs += [Point(x, y).buffer(15.0)
              for x, y in ((-73.0, 48.0), (-246.0, 46.0),
                           (-263.0, -85.0), (-149.0, -145.0),
                           (-58.0, -201.0))]
    return unary_union(discs)


def _identity_union(belt_st, clu_st):
    ps = []
    for st in (belt_st, clu_st):
        dm = (st or {}).get("domain")
        if dm is not None and not dm.is_empty:
            ps.append(dm)
    return unary_union(ps) if ps else None


# ---------------- V1 场先行 ----------------

def field_v1_mask(grid):
    """连续证据场（v2 口径，实测标定后重定）：QE 帧冠层细胞占
    61%、D27≥0.2 覆盖 85%——疏冠层在叶城里无处不在，单独不
    成「林地存在」。存在场按 r103 地面身份的证据结构合成：
      Ŝ = clip(S27/0.30)（低带灌木证据，R3 门 0.30 归一化）
      D̂ = clip((D27−0.55)/0.45)（冠层只在成密时计存在——
          疏冠层下是草坪/铺面，不是林地形状）
      P = 1−(1−Ŝ)(1−D̂)，高斯 σ2 m，≥0.5 成形。
    坡度不入存在场：坡只加深等级（既有崖下/坡度通道已在
    标签里），不决定有无——报告中明示。"""
    mh = np.asarray(grid.maxh3, dtype=float)
    can = ((mh >= 2.0) & (mh > -900.0)).astype(float)
    D3 = ndimage.uniform_filter(can, size=9, mode="nearest")
    gh, dh, ds = grid.g_half, grid.d_half, grid.d_step
    W = int(round(2 * gh))
    ee = -gh + (np.arange(W) + 0.5)
    nn = gh - (np.arange(W) + 0.5)
    ci = np.clip((ee + dh) / ds - 0.5, 0, D3.shape[1] - 1)
    ri = np.clip((dh - nn) / ds - 0.5, 0, D3.shape[0] - 1)
    R, C = np.meshgrid(ri, ci, indexing="ij")
    D1 = ndimage.map_coordinates(D3, [R, C], order=1, mode="nearest")
    S27 = ndimage.uniform_filter(
        (np.asarray(grid.band_c3, dtype=float) > 0.28).astype(float),
        size=27, mode="nearest")
    if S27.shape != D1.shape:
        S27 = ndimage.zoom(S27, (D1.shape[0] / S27.shape[0],
                                 D1.shape[1] / S27.shape[1]), order=1)
    Sh = np.clip(S27 / 0.30, 0.0, 1.0)
    Dh = np.clip((D1 - 0.55) / 0.45, 0.0, 1.0)
    P = 1.0 - (1.0 - Sh) * (1.0 - Dh)
    P = ndimage.gaussian_filter(P, sigma=2.0)
    mask = P >= 0.5
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3)))
    mask = _fill_small_holes(mask, 400)
    return mask


def apply_v1(areas, canopy, grid, belt_st, clu_st, buildings,
             path_u):
    lab, tr = _labels_en(areas, canopy, grid)
    mask = field_v1_mask(grid)
    # 舞台门（实测教训）：QE 帧冠层细胞占 61%、住宅区在 27 m
    # 尺度上是连续冠层海，纯场在全帧无从分界——场先行的舞台
    # 是公园栖息地（park/open/campus 地面并集 ∪ 现行域）：园内
    # 场自由成形，园外回到 20 m leash 对现行域重塑。
    stage = unary_union(
        [p for k, p in areas
         if k in ("park", "open", "campus")
         and p is not None and not p.is_empty]
        + [p for k, p in areas
           if k in VEG and p is not None and not p.is_empty]
        + [p for k, p in canopy
           if k in VEG and p is not None and not p.is_empty])
    try:
        se = grid.poly_to_en(stage)
        sm = rasterize([(se, 1)], out_shape=lab.shape,
                       transform=tr, fill=0) > 0
    except Exception:
        sm = lab > 0
    mask = np.where(sm, mask, _domain_gate(mask, lab, 20.0))
    new_faces, st = _mask_to_faces(mask, lab, grid, tr)
    na, nc, st2 = _replace(areas, canopy, new_faces,
                           _identity_union(belt_st, clu_st),
                           _protect_discs(), _blockers(areas, buildings),
                           path_u, grid)
    print(f"  [r105-V1 场先行] 场分量 {st['comp']}（保留 {st['kept']}），"
          f"新面 areas {st2['new_a']}＋canopy {st2['new_c']}")
    return na, nc


# ---------------- V2 影像描摹 ----------------

def field_v2_mask(ortho, proj, grid):
    """Esri 正射影像植被分割（ExG 口径同 ortho_imagery._classify）：
    在 3 m d 格上算影像绿占比（积分图块均值）→ 高斯平滑 → ≥0.45
    成团；闭运算＋小孔填充＋≥120 m² 分量。返回 1 m EN 掩膜与
    覆盖标记（影像范围外的格单独标记，回退现行域）。"""
    import ortho_imagery as _oi
    ortho._classify()
    # 团块源 = 暗绿冠层（_veg_dark，引擎 canopy_fraction 同口径）；
    # ExG 全绿含草坪，草坪不是林冠团块（V2 定形对象是冠势态）。
    veg = ortho._veg_dark
    H, W = veg.shape
    integ = np.zeros((H + 1, W + 1), dtype=np.int64)
    integ[1:, 1:] = np.cumsum(np.cumsum(veg.astype(np.int64),
                                        axis=0), axis=1)
    dh, ds = grid.d_half, grid.d_step
    nd_ = int(round(2 * dh / ds))
    ee = -dh + (np.arange(nd_) + 0.5) * ds
    nn = dh - (np.arange(nd_) + 0.5) * ds
    E, N = np.meshgrid(ee, nn)
    # EN -> xy（grid 旋转）-> lat/lon（proj 逆）-> 影像像素
    x = E * grid._cos - N * grid._sin
    y = E * grid._sin + N * grid._cos
    # proj.inverse: 先反旋转得 (ex, ey)，lat=lat0+ey/ky, lon=lon0+ex/kx
    ex = x * proj._cos + y * proj._sin
    ey = -x * proj._sin + y * proj._cos
    lat = proj.lat0 + ey / proj.ky
    lon = proj.lon0 + ex / proj.kx
    px, py = _oi._px_of_arr(lat, lon, ortho.meta) \
        if hasattr(_oi, "_px_of_arr") else (None, None)
    if px is None:
        # 手工向量化 _px_of
        n2 = 2.0 ** ortho.meta["z"]
        px = (lon + 180.0) / 360.0 * n2 * 256 - ortho.meta["xa"] * 256
        latr = np.radians(lat)
        py = ((1.0 - np.log(np.tan(latr) + 1.0 / np.cos(latr))
               / np.pi) / 2.0 * n2 * 256 - ortho.meta["ya"] * 256)
    # 每格约 15 px 见方块均值（z19 ≈0.196 m/px，3 m 格 ≈15 px）
    half = 8
    x0 = np.clip(np.round(px - half).astype(int), 0, W)
    x1 = np.clip(np.round(px + half).astype(int), 0, W)
    y0 = np.clip(np.round(py - half).astype(int), 0, H)
    y1 = np.clip(np.round(py + half).astype(int), 0, H)
    area = np.maximum((x1 - x0) * (y1 - y0), 1)
    s = (integ[y1, x1] - integ[y0, x1] - integ[y1, x0]
         + integ[y0, x0])
    frac = s / area
    inside = (px >= 0) & (px < W) & (py >= 0) & (py < H)
    frac = ndimage.gaussian_filter(frac, sigma=1.0)
    m3 = (frac >= 0.45) & inside
    m3 = ndimage.binary_closing(m3, structure=np.ones((3, 3)))
    m3 = _fill_small_holes(m3, 23)
    comp, n = ndimage.label(m3, structure=np.ones((3, 3)))
    if n:
        sizes = ndimage.sum(m3, comp, range(1, n + 1))
        small = [i + 1 for i in range(n) if sizes[i] < 14]
        if small:
            m3 = m3 & ~np.isin(comp, small)
    # 3 m -> 1 m EN 格（近邻 ×3，对齐：d 格 ±645 vs 1 m 格 ±615，
    # 按 EN 坐标重采样）
    gh = grid.g_half
    W1 = int(round(2 * gh))
    ee1 = -gh + (np.arange(W1) + 0.5)
    nn1 = gh - (np.arange(W1) + 0.5)
    ci = np.clip(((ee1 + dh) / ds - 0.5).astype(int), 0, nd_ - 1)
    ri = np.clip(((dh - nn1) / ds - 0.5).astype(int), 0, nd_ - 1)
    mask = m3[np.ix_(ri, ci)]
    inside1 = inside[np.ix_(ri, ci)]
    return mask, inside1


def apply_v2(areas, canopy, grid, ortho, proj, belt_st, clu_st,
             buildings, path_u):
    lab, tr = _labels_en(areas, canopy, grid)
    mask, inside = field_v2_mask(ortho, proj, grid)
    gated = _domain_gate(mask, lab, 9.0)
    gated = np.where(inside, gated, lab > 0)  # 影像外回退现行域
    new_faces, st = _mask_to_faces(gated, lab, grid, tr)
    na, nc, st2 = _replace(areas, canopy, new_faces,
                           _identity_union(belt_st, clu_st),
                           _protect_discs(), _blockers(areas, buildings),
                           path_u, grid)
    print(f"  [r105-V2 影像描摹] 影像分量 {st['comp']}（保留 "
          f"{st['kept']}），新面 areas {st2['new_a']}＋canopy "
          f"{st2['new_c']}")
    return na, nc


# ---------------- V3 身份分画法 ----------------

def _face_means_ds(areas, grid):
    """逐面 (D27, S27)：D = maxh3 冠层 27 m 窗密度（采样到 1 m
    格），S = band_c3>0.28 的 27 格窗占比（同 r103 口径）。"""
    mh = np.asarray(grid.maxh3, dtype=float)
    can = ((mh >= 2.0) & (mh > -900.0)).astype(float)
    D3 = ndimage.uniform_filter(can, size=9, mode="nearest")
    gh, dh, ds = grid.g_half, grid.d_half, grid.d_step
    W = int(round(2 * gh))
    ee = -gh + (np.arange(W) + 0.5)
    nn = gh - (np.arange(W) + 0.5)
    ci = np.clip((ee + dh) / ds - 0.5, 0, D3.shape[1] - 1)
    ri = np.clip((dh - nn) / ds - 0.5, 0, D3.shape[0] - 1)
    R, C = np.meshgrid(ri, ci, indexing="ij")
    D1 = ndimage.map_coordinates(D3, [R, C], order=1, mode="nearest")
    sh = ndimage.uniform_filter(
        (np.asarray(grid.band_c3, dtype=float) > 0.28).astype(float),
        size=27, mode="nearest")
    if sh.shape != D1.shape:
        sh = ndimage.zoom(sh, (D1.shape[0] / sh.shape[0],
                               sh.shape[1] / sh.shape[1]), order=1)
    tr = Affine(1.0, 0.0, -gh, 0.0, -1.0, gh)

    def mean_of(p, arr):
        try:
            pe = grid.poly_to_en(p)
            m = rasterize([(pe, 1)], out_shape=arr.shape,
                          transform=tr, fill=0)
            if m.sum() < 3:
                return None
            return float(arr[m > 0].mean())
        except Exception:
            return None
    return D1, sh, mean_of


def apply_v3(areas, canopy, grid, belt_st, clu_st, cov_xy, points):
    """(a) 身份域面几何净化；(b) 开阔地孤立小绿面撤面留树点；
    (c) 406 开冠面 → 407/409 线网（移 canopy 层换 under 类）。
    返回 (areas, canopy, points, stats)。"""
    from generalisation import _chaikin_ring
    ident = _identity_union(belt_st, clu_st)
    stats = {"clean": 0, "dot_faces": 0, "dots": 0, "screen": 0,
             "screen409": 0}
    # (a) 身份面几何净化：Chaikin ×2 + 抽稀 0.8，面积守卫 ±12%
    def _clean(p):
        parts = []
        for q in _parts(p):
            try:
                cur = q.simplify(0.8, preserve_topology=True)
                for _ in range(2):
                    shell = _chaikin_ring(list(cur.exterior.coords))
                    if shell is None:
                        break
                    from shapely.geometry import Polygon as _P
                    holes = []
                    ok = True
                    for ring in cur.interiors:
                        hr = _chaikin_ring(list(ring.coords))
                        if hr is None:
                            ok = False
                            break
                        holes.append(hr)
                    if not ok:
                        break
                    nxt = _P(shell, holes)
                    if not nxt.is_valid:
                        nxt = nxt.buffer(0)
                    if nxt.is_empty or nxt.geom_type != "Polygon":
                        break
                    cur = nxt
                if cur.is_valid and not cur.is_empty \
                        and abs(cur.area - q.area) <= 0.12 * q.area:
                    parts.append(cur)
                else:
                    parts.append(q)
            except Exception:
                parts.append(q)
        if not parts:
            return p
        return unary_union(parts) if len(parts) > 1 else parts[0]

    def _clean_list(lst):
        out = []
        for k, p in lst:
            if p is None or p.is_empty or ident is None:
                out.append((k, p))
                continue
            if k in VEG or k == "garden":
                try:
                    if p.intersection(ident).area >= 0.5 * p.area:
                        q = _clean(p)
                        if q is not p:
                            stats["clean"] += 1
                        out.append((k, q))
                        continue
                except Exception:
                    pass
            out.append((k, p))
        return out

    areas = _clean_list(areas)
    canopy = _clean_list(canopy)

    # (b) 开阔地孤立小绿面 → 撤面、树点成屏
    park_u = unary_union([p for k, p in areas
                          if k in ("park", "open")
                          and p is not None and not p.is_empty]) \
        if any(k in ("park", "open") for k, _ in areas) else None
    veg_faces = [p for k, p in areas
                 if k in VEG and p is not None and not p.is_empty]
    cov = list(cov_xy or [])
    new_points = list(points or [])
    if park_u is not None and veg_faces and cov:
        kept = []
        for k, p in areas:
            drop = False
            if k in VEG and p is not None and not p.is_empty \
                    and p.area <= 400.0:
                try:
                    on_open = p.intersection(park_u).area
                    in_ident = p.intersection(ident).area \
                        if ident is not None else 0.0
                    # 孤立判：10 m 邻域内其它植被面的交叠量
                    buf = p.buffer(10.0)
                    bb = buf.bounds
                    near_a = 0.0
                    for q in veg_faces:
                        if q is p:
                            continue
                        qb = q.bounds
                        if qb[2] < bb[0] or qb[0] > bb[2] \
                                or qb[3] < bb[1] or qb[1] > bb[3]:
                            continue
                        near_a += buf.intersection(q).area
                    isolated = near_a < 0.05 * p.area
                    if on_open >= 0.8 * p.area \
                            and in_ident < 0.5 * p.area and isolated:
                        inside = [(x, y) for x, y in cov
                                  if p.contains(Point(x, y))]
                        if inside:
                            # 12 m 疏化后落 tree_dot
                            chosen = []
                            for x, y in inside:
                                if all((x - a) ** 2 + (y - b) ** 2
                                       >= 144.0 for a, b in chosen):
                                    chosen.append((x, y))
                            if chosen:
                                drop = True
                                stats["dot_faces"] += 1
                                stats["dots"] += len(chosen)
                                new_points += [(x, y, "tree_dot")
                                               for x, y in chosen]
                except Exception:
                    drop = False
            if not drop:
                kept.append((k, p))
        areas = kept

    # (c) 406 开冠 → 线网：veg_slow 且 D27<0.40、S27>=0.25
    if grid is not None:
        _D1, _S1, _mean_of = _face_means_ds(areas, grid)

        def _screen_list(lst, is_canopy):
            out, moved = [], []
            for k, p in lst:
                if k == "veg_slow" and p is not None \
                        and not p.is_empty:
                    d = _mean_of(p, _D1)
                    s = _mean_of(p, _S1)
                    if d is not None and s is not None \
                            and d < 0.40 and s >= 0.25:
                        nk = "under_fight" if s >= 0.55 \
                            else "under_slow"
                        stats["screen"] += 1
                        if nk == "under_fight":
                            stats["screen409"] += 1
                        if is_canopy:
                            out.append((nk, p))
                        else:
                            moved.append((nk, p))
                        continue
                out.append((k, p))
            return out, moved

        areas, mv1 = _screen_list(areas, False)
        canopy, mv2 = _screen_list(canopy, True)
        canopy = canopy + mv1
    print(f"  [r105-V3 身份分画法] 身份面净化 {stats['clean']}、"
          f"撤面成屏 {stats['dot_faces']} 面/{stats['dots']} 点、"
          f"406→线网 {stats['screen']}（其中 409 "
          f"{stats['screen409']}）")
    return areas, canopy, new_points, stats
