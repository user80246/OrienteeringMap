"""v6.69 回归：道路线符号强平滑——端点/路口节点钉住、漂移 ≤ 上限、确实变平滑。
平滑器取自 orienteering_map.py 的真实 _r22_smooth_polyline（AST 抽取，不 import 整模块）。"""
import ast, math, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.dirname(HERE)
sys.path.insert(0, ENG)
import road_smooth as rs


def _load_r22():
    src = open(os.path.join(ENG, "orienteering_map.py"), encoding="utf-8").read()
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef) and n.name == "_r22_smooth_polyline":
            ns = {"np": np}
            exec(compile(ast.Module([n], []), "r22", "exec"), ns)
            return ns["_r22_smooth_polyline"]
    raise AssertionError("_r22_smooth_polyline missing")


def _roughness(pl):  # 总转角 / 长度（rad/m）
    t = 0.0
    for a, b, c in zip(pl, pl[1:], pl[2:]):
        h1 = math.atan2(b[1] - a[1], b[0] - a[0])
        h2 = math.atan2(c[1] - b[1], c[0] - b[0])
        d = abs((h2 - h1 + math.pi) % (2 * math.pi) - math.pi)
        t += d
    L = sum(math.dist(a, b) for a, b in zip(pl, pl[1:]))
    return t / L


def test():
    r22 = _load_r22()
    rng = np.random.default_rng(7)
    # 锯齿路：沿 x 100 m，每 2 m 一个顶点，±0.35 m 随机抖动
    xs = np.arange(0, 100.01, 2.0)
    ys = 0.35 * rng.uniform(-1, 1, len(xs))
    pc = [(float(x), float(y)) for x, y in zip(xs, ys)]
    pc[0] = (0.0, 0.0); pc[-1] = (100.0, 0.0)
    node = pc[25]
    pins = {rs._q(node)}
    out = rs.smooth_piece(pc, r22, pins, 0.5)
    assert out[0] == pc[0] and out[-1] == pc[-1], "端点必须不动"
    assert any(rs._q(p) == rs._q(node) for p in out), "路口节点必须保留"
    md = rs.max_drift(pc, out)
    print(f"max drift vs original = {md:.3f} m (cap 0.5)")
    assert md <= 0.5 + 1e-6
    r0, r1 = _roughness(pc), _roughness(out)
    print(f"roughness {r0:.3f} -> {r1:.3f} rad/m")
    assert r1 < 0.5 * r0, "平滑后粗糙度须明显下降"
    # 大振幅弯路：封顶生效（漂移不超上限）
    xs = np.arange(0, 60.01, 10.0)
    ys = np.array([0, 8, -8, 8, -8, 8, 0.0])
    pc2 = [(float(x), float(y)) for x, y in zip(xs, ys)]
    out2 = rs.smooth_piece(pc2, r22, set(), 0.5)
    md2 = rs.max_drift(pc2, out2)
    print(f"sparse zigzag drift = {md2:.3f} m")
    assert md2 <= 0.5 + 1e-6 and out2[0] == pc2[0] and out2[-1] == pc2[-1]
    # 直线不变形
    pc3 = [(float(x), 0.0) for x in range(0, 31, 3)]
    out3 = rs.smooth_piece(pc3, r22, set(), 0.5)
    assert rs.max_drift(pc3, out3) < 1e-6
    # 两点线/平滑器异常 → 回退原线
    assert rs.smooth_piece([(0, 0), (5, 0)], r22) == [(0.0, 0.0), (5.0, 0.0)]
    def boom(*a, **k): raise RuntimeError("x")
    assert rs.smooth_piece(pc, boom, set()) == [(float(a), float(b)) for a, b in pc]
    # 路口识别：同顶点出现在两条不同折线
    a = [(0, 0), (5, 0), (10, 0)]; b = [(5, 0), (5, 5), (5, 10)]
    assert rs.pinned_nodes([a, b]) == {(5.0, 0.0)}
    print("PASS test_road_smooth")


if __name__ == "__main__":
    test()
