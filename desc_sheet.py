"""图形版检查点说明表（IOF 图形符号）渲染器 v6.16。

把生成器的说明表数据（-table.json 的 rows）渲染成一张可单独打印的
IOF 图形说明表（PNG 300 dpi + PDF），与地图本体分开下载——地图上
不印说明表是既定版式，这张是独立附件。

符号几何来自共用符号包（Purple Pen © Peter Golde, BSD 条款，
见同目录 iof_symbols.py 与 symbols.json）；本模块只做
「生成器词表 → IOF 符号编号」的映射与排版。

映射口径（与网页编辑器的 iofVocab 同源，但按生成器自己的词表建）：
- C 栏：table 的 c 字段是 3×3 格位 "列,行"（行 0 在上 = 北），
  映射到 IOF 0.1/0.2 方位符号，中心格 → 0.5。
- D 栏：desc 特征名 → D 栏符号；组合类（交汇/拐弯）按 IOF 规范
  把组合符号放 F 栏（与主程序 _glyph_combo 的既有口径一致）：
  小径交汇处 → D 5.2 + F 10.2（连接）；小径与溪流交汇处 → D 5.2
  + F 10.1（交会）；小径拐弯处 → D 5.2 + F 11.7（2018 版转弯）。
- 建筑X角：D 5.11 建筑物 + G 11.5{方位}（角外）。
- G 栏：side 方位（旗侧）→ 11.1{方位}（特征某侧）；side="C"（中心）
  无对应图形符号 → 文字回退；side="auto"/空 = 无 G 栏内容（空着，
  这是 IOF 表的正常形态，不是缺失）。
- 无图形符号对应的特征（长凳、饮水点、门、野餐桌、喷泉、山顶、
  水边、标记点及用户自填文本）→ D 栏居中打印中文文字，绝不空格。

积分赛（mode="score"，仿 Allerdale 2026 Score-O 成品图）：在
B（代码）栏后插入一列「分值」（分值由代码按 course_audit.
score_points 派生、写在 rows 的 points 字段里，本模块只排版）；
表头改印「总分值」与「限时」（time_limit 分钟，未设则不印），
不再印全长/爬升（无固定顺序时这两个数无意义）。普通模式的版式
与此前版本完全一致。

v6.16：网页说明表加紫笔式符号选择器后，rows 可带显式符号字段
c_sym/d_sym/e_sym/g_sym/h_sym（网页端点选写入，口径与编辑器
Phase G 相同）。各栏渲染优先级：显式符号 id ＞ 词表映射 ＞
文字；显式 id 在数据中不存在（失效）时回落词表映射，绝不空格。
E/H 两栏此前从不渲染，本版起按 e/h 文字字段 + e_sym/h_sym
渲染；F 栏新增 f 文字字段（尺寸），有文字时优先于 desc 派生
的组合符号。无新字段的旧 rows 渲染结果与 v6.15 逐像素一致。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

import iof_symbols

# ---------- 词表 → IOF 符号编号 ----------

# C 栏： "列,行"（行 0 = 上/北）→ 符号 id
C_MAP = {
    "1,0": "0.1N", "2,0": "0.2NE", "2,1": "0.1E", "2,2": "0.2SE",
    "1,2": "0.1S", "0,2": "0.2SW", "0,1": "0.1W", "0,0": "0.2NW",
    "1,1": "0.5",
}

# G 栏：旗侧方位键 → 符号 id（11.1 系列 = 在特征某侧）
G_SIDE_MAP = {
    "N": "11.1N", "NE": "11.1NE", "E": "11.1E", "SE": "11.1SE",
    "S": "11.1S", "SW": "11.1SW", "W": "11.1W", "NW": "11.1NW",
}
G_SIDE_TEXT = {"C": "中心"}   # 无图形符号 → 文字回退

_DIR_CN = {"北东": "NE", "北西": "NW", "南东": "SE", "南西": "SW"}

# D 栏：desc → (D 符号 id, F 符号 id 或 None, F 的 standard 或 None)
D_MAP = {
    "独立树": ("4.9", None, None),
    "泉": ("3.10", None, None),
    "巨石": ("2.4", None, None),
    "小丘": ("1.9", None, None),
    "凹地": ("1.12", None, None),
    "山洞": ("2.3", None, None),
    "水塔": ("5.15", None, None),
    "高塔": ("5.15", None, None),
    "小径旁": ("5.2", None, None),
    "小径交汇处": ("5.2", "10.2", None),
    "小径与溪流交汇处": ("5.2", "10.1", None),
    "小径拐弯处": ("5.2", "11.7", "2018"),
}

# 已知词表中无图形符号、走文字回退的特征（未知自填文本同样回退）
D_TEXT_KNOWN = {"长凳", "饮水点", "门", "野餐桌", "喷泉",
                "山顶", "水边", "标记点"}

# E 栏（外形/第二特征）词表：与编辑器 iofVocab 的 e 栏同口径
E_MAP = {
    "浅": "8.2", "深": "8.3", "长满植被": "8.4", "开阔": "8.5",
    "石质": "8.6", "沼泽": "8.7", "沙质": "8.8", "倒塌": "8.11",
}

# G 栏文字词表（旗位描述词 → 符号；side 字段的 11.1 系列另走
# G_SIDE_MAP，这里是 g 文字字段的映射，与编辑器 iofVocab g 栏同口径）
G_TEXT_MAP = {
    "北侧": "11.1N", "东侧": "11.1E", "南侧": "11.1S", "西侧": "11.1W",
    "顶部": "11.11", "脚下": "11.13", "弯处": "11.7", "之间": "11.15",
}

# H 栏（特殊说明）词表：与编辑器 iofVocab 的 h 栏同口径
H_MAP = {
    "急救站": "12.1", "饮水站": "12.2", "无线电检查点": "12.3",
    "人工检查站": "12.4",
}


def _sym_standard(sym_id):
    """符号 id 绘制时需要的 standard 参数：id 唯一 → None；
    1.10/11.7 这类双版本 id → "2018"（与编辑器取 2018 版同口径）；
    id 不存在 → 抛 KeyError 由调用方处理。"""
    matches = iof_symbols.get_symbols(sym_id)
    if not matches:
        raise KeyError(sym_id)
    if len(matches) == 1:
        return None
    iof_symbols.get_symbol(sym_id, standard="2018")   # 验唯一性
    return "2018"


def valid_sym(sym_id):
    """显式符号 id → (id, standard)；空/非字符串/数据中不存在 → None。
    失效 id 回落词表映射的判定就靠这个函数（绝不让坏 id 进渲染）。"""
    if not sym_id or not isinstance(sym_id, str):
        return None
    sym_id = sym_id.strip()
    if not sym_id:
        return None
    try:
        return sym_id, _sym_standard(sym_id)
    except Exception:
        return None


def map_desc(desc):
    """desc 字符串 → dict(d=符号id 或 None, f=..., f_standard=...,
    g=..., text=回退文字 或 None)。"""
    desc = (desc or "").strip()
    out = {"d": None, "f": None, "f_standard": None, "g": None,
           "text": None}
    if not desc:
        return out
    if desc in D_MAP:
        d, f, fs = D_MAP[desc]
        out.update(d=d, f=f, f_standard=fs)
        return out
    # 建筑X角（北东/北西/南东/南西）：D 建筑物 + G 角外
    if desc.startswith("建筑") and desc.endswith("角") and len(desc) == 5:
        dkey = desc[2:4]
        if dkey in _DIR_CN:
            out.update(d="5.11", g="11.5" + _DIR_CN[dkey])
            return out
    # 组合语义兜底（用户自填文本含交汇/拐弯时，至少给 F 栏符号）
    if "交汇" in desc:
        out["f"] = "10.1" if "溪流" in desc else "10.2"
    elif "拐弯" in desc:
        out.update(f="11.7", f_standard="2018")
    out["text"] = desc
    return out


def map_c(cval):
    """table 的 c 字段 → C 栏符号 id；无标记（None/"none"）→ None。"""
    if not cval or cval == "none":
        return None
    return C_MAP.get(str(cval))


def map_side(side):
    """side 字段 → (G 符号 id 或 None, 回退文字 或 None)。
    "auto"/空 → (None, None)：无 G 栏内容。"""
    if not side or side == "auto":
        return None, None
    if side in G_SIDE_MAP:
        return G_SIDE_MAP[side], None
    if side in G_SIDE_TEXT:
        return None, G_SIDE_TEXT[side]
    return None, None


def mapping_coverage():
    """已知词表的映射覆盖统计（供自检/文档）。"""
    known = set(D_MAP) | D_TEXT_KNOWN | {"建筑北东角", "建筑北西角",
                                         "建筑南东角", "建筑南西角"}
    mapped = {k for k in known if map_desc(k)["d"]}
    return {"known": sorted(known), "mapped": sorted(mapped),
            "text_fallback": sorted(known - mapped)}


# ---------- 渲染 ----------

CELL = 8.0          # C–H 栏格宽/行高（毫米）
W_A, W_B = 8.0, 13.0
W_PTS = 11.0        # 积分赛「分值」栏宽（毫米）
COLS = ["A", "B", "C", "D", "E", "F", "G", "H"]


def _columns(score):
    """栏位布局：普通模式 A–H；积分赛在 B 后插入 P（分值）栏。
    返回 (栏名列表, {栏名: (x, 宽)}, 表总宽)。"""
    spec = [("A", W_A), ("B", W_B)]
    if score:
        spec.append(("P", W_PTS))
    spec += [(c, CELL) for c in "CDEFGH"]
    col_x, x = {}, 0.0
    for name, w in spec:
        col_x[name] = (x, w)
        x += w
    return [n for n, _ in spec], col_x, x
MARGIN = 6.0
HEADER_H = 15.0
LETTER_H = 4.5
FIN_ROW_H = 12.0
FOOTER_H = 9.0


def _ensure_cjk_font():
    import matplotlib.font_manager as fm
    names = {f.name for f in fm.fontManager.ttflist}
    for cand in ("Noto Sans CJK SC", "Noto Sans CJK JP",
                 "Source Han Sans SC", "PingFang SC", "STHeiti"):
        if cand in names:
            plt.rcParams["font.family"] = "sans-serif"
            plt.rcParams["font.sans-serif"] = [cand, "DejaVu Sans"]
            return
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]


def _fit_fontsize(text, base=8.0):
    n = len(text or "")
    if n <= 2:
        return base
    if n <= 4:
        return base - 1.0
    return base - 2.0


def render_sheet(rows, out_base, title="", scale=None, interval=None,
                 total=None, climb=None, mode_label="", mode="normal",
                 time_limit=None):
    """rows = table.json 的 rows；out_base 不含扩展名。
    写出 <out_base>.png（300 dpi）与 <out_base>.pdf，返回 (png, pdf)。
    mode="score" 时加「分值」栏与总分值/限时表头（rows 需带 points）。"""
    _ensure_cjk_font()
    score = (mode == "score")
    cols, COL_X, TABLE_W = _columns(score)
    n_ctrl = max(len(rows) - 2, 0)
    body_h = CELL * max(len(rows) - 1, 0) + FIN_ROW_H
    page_w = TABLE_W + 2 * MARGIN
    page_h = MARGIN + HEADER_H + LETTER_H + body_h + FOOTER_H + MARGIN
    fig = plt.figure(figsize=(page_w / 25.4, page_h / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, page_w)
    ax.set_ylim(0, page_h)
    ax.set_aspect("equal")
    ax.axis("off")
    x0 = MARGIN
    top = page_h - MARGIN

    # 表头
    t1 = f"{title} — 检查点说明表" if title else "检查点说明表"
    ax.text(x0, top - 4.2, t1, fontsize=11, fontweight="bold",
            va="center", ha="left")
    bits = []
    if scale:
        bits.append(f"1:{scale}")
    if interval:
        bits.append(f"等高距 {interval:g} 米")
    if score:
        total_pts = sum(r.get("points") or 0 for r in rows
                        if isinstance(r.get("n"), int))
        bits.append(f"{n_ctrl} 个检查点")
        bits.append(f"总分值 {total_pts} 分")
        if time_limit:
            bits.append(f"限时 {time_limit} 分钟")
    else:
        if total:
            bits.append(f"全长 {total:.0f} 米")
        if climb:
            bits.append(f"爬升 {climb:.0f} 米")
        bits.append(f"{n_ctrl} 个检查点")
    if mode_label:
        bits.append(mode_label)
    bits_text = ax.text(x0, top - 10.5, " · ".join(bits), fontsize=7.5,
                        va="center", ha="left", color="#333333")
    if score:
        # 积分赛表头信息更多（总分值 + 限时），一行排不下时等比
        # 缩小字号到表格宽度内（普通模式版式保持原样不动）
        fig.canvas.draw()
        _aw = ax.get_window_extent().width * (TABLE_W / page_w)
        _tw = bits_text.get_window_extent().width
        if _tw > _aw > 0:
            bits_text.set_fontsize(
                max(5.5, 7.5 * _aw / _tw * 0.99))

    # 栏字母行（积分赛的分值栏标「分值」而非字母）
    ly = top - HEADER_H
    for c in cols:
        cx, w = COL_X[c]
        ax.text(x0 + cx + w / 2, ly - LETTER_H / 2,
                "分值" if c == "P" else c, fontsize=6.5,
                va="center", ha="center", color="#888888")

    # 行（自上而下画，记录待画符号，最后统一绘制以保证线宽换算）
    pending = []   # (symbol_id, cx_mm, cy_mm, size_mm, standard)
    y = ly - LETTER_H
    for row in rows:
        n = row.get("n")
        is_fin = (n == "F")
        rh = FIN_ROW_H if is_fin else CELL
        y_top, y_bot = y, y - rh
        cy = (y_top + y_bot) / 2
        # 网格
        for c in cols:
            cx, w = COL_X[c]
            ax.add_patch(Rectangle((x0 + cx, y_bot), w, rh, fill=False,
                                   edgecolor="black", lw=0.7))
        def cell_cx(c):
            cx, w = COL_X[c]
            return x0 + cx + w / 2
        if n == "S":
            pending.append(("start", cell_cx("A"), cy, CELL * 0.92, None))
        elif not is_fin:
            ax.text(cell_cx("A"), cy, str(n), fontsize=9,
                    va="center", ha="center")
        if not is_fin and row.get("code"):
            ax.text(cell_cx("B"), cy, str(row["code"]), fontsize=10,
                    va="center", ha="center")
        if score and not is_fin and n != "S" \
                and row.get("points") is not None:
            ax.text(cell_cx("P"), cy, str(row["points"]), fontsize=9,
                    va="center", ha="center")
        m = map_desc(row.get("desc"))
        g_id, g_text = map_side(row.get("side"))
        if m["g"]:   # desc 自带 G（如建筑角）优先于 flag side
            g_id, g_text = m["g"], None
        cid = map_c(row.get("c")) if not is_fin else None
        if is_fin:
            # 终点行：14.1 导航指示（宽符号）跨 C–H + 段长文字
            fx, fw = COL_X["C"]
            wide = fw + CELL * 5
            pending.append(("14.1", x0 + fx + wide / 2, cy + 1.8,
                            wide / 8.0, None))
            leg = row.get("leg")
            if leg:
                ax.text(x0 + fx + wide / 2, y_bot + 2.2,
                        f"距上一点 {leg} 米", fontsize=7,
                        va="center", ha="center", color="#333333")
        else:
            # v6.16：各栏优先级 = 显式符号 id（*_sym，有效才算）
            # ＞ 词表映射 ＞ 文字；旧 rows 无新字段时与 v6.15 一致。
            cs = valid_sym(row.get("c_sym"))
            if cs:
                pending.append((cs[0], cell_cx("C"), cy, CELL * 0.92,
                                cs[1]))
            elif cid:
                pending.append((cid, cell_cx("C"), cy, CELL * 0.92, None))
            ds = valid_sym(row.get("d_sym"))
            if ds:
                pending.append((ds[0], cell_cx("D"), cy, CELL * 0.92,
                                ds[1]))
            elif m["d"]:
                pending.append((m["d"], cell_cx("D"), cy, CELL * 0.92,
                                None))
            elif m["text"]:
                ax.text(cell_cx("D"), cy, m["text"],
                        fontsize=_fit_fontsize(m["text"]),
                        va="center", ha="center")
            # E 栏（v6.16 新增渲染）：e_sym ＞ E_MAP[e 文字] ＞ e 文字
            es = valid_sym(row.get("e_sym"))
            etext = str(row.get("e") or "").strip()
            if es:
                pending.append((es[0], cell_cx("E"), cy, CELL * 0.92,
                                es[1]))
            elif etext and etext in E_MAP:
                pending.append((E_MAP[etext], cell_cx("E"), cy,
                                CELL * 0.92, None))
            elif etext:
                ax.text(cell_cx("E"), cy, etext,
                        fontsize=_fit_fontsize(etext),
                        va="center", ha="center")
            # F 栏：f 尺寸文字优先；否则 desc 派生的组合符号（旧口径）
            ftext = str(row.get("f") or "").strip()
            if ftext:
                ax.text(cell_cx("F"), cy, ftext,
                        fontsize=_fit_fontsize(ftext),
                        va="center", ha="center")
            elif m["f"]:
                pending.append((m["f"], cell_cx("F"), cy, CELL * 0.92,
                                m["f_standard"]))
            # G 栏：g_sym ＞ desc 派生（建筑角）＞ side 映射
            # ＞ G_TEXT_MAP[g 文字] ＞ 文字（g 文字 / side 的「中心」）
            gs = valid_sym(row.get("g_sym"))
            gtext = str(row.get("g") or "").strip()
            if gs:
                pending.append((gs[0], cell_cx("G"), cy, CELL * 0.92,
                                gs[1]))
            elif g_id:
                pending.append((g_id, cell_cx("G"), cy, CELL * 0.92, None))
            elif gtext and gtext in G_TEXT_MAP:
                gid2 = G_TEXT_MAP[gtext]
                pending.append((gid2, cell_cx("G"), cy, CELL * 0.92,
                                _sym_standard(gid2)))
            elif gtext:
                ax.text(cell_cx("G"), cy, gtext,
                        fontsize=_fit_fontsize(gtext),
                        va="center", ha="center")
            elif g_text:
                ax.text(cell_cx("G"), cy, g_text, fontsize=7.5,
                        va="center", ha="center")
            # H 栏（v6.16 新增渲染）：h_sym ＞ H_MAP[h 文字] ＞ h 文字
            hs = valid_sym(row.get("h_sym"))
            htext = str(row.get("h") or "").strip()
            if hs:
                pending.append((hs[0], cell_cx("H"), cy, CELL * 0.92,
                                hs[1]))
            elif htext and htext in H_MAP:
                pending.append((H_MAP[htext], cell_cx("H"), cy,
                                CELL * 0.92, None))
            elif htext:
                ax.text(cell_cx("H"), cy, htext,
                        fontsize=_fit_fontsize(htext),
                        va="center", ha="center")
        y = y_bot

    # 页脚（符号数据署名，BSD 条款要求）
    ax.text(x0, MARGIN + 5.2,
            "图形符号：IOF 检查点说明符号（数据衍生自 Purple Pen",
            fontsize=5.5, va="center", ha="left", color="#888888")
    ax.text(x0, MARGIN + 1.6,
            "© Peter Golde，BSD 条款）；文字格 = 无对应图形符号的特征",
            fontsize=5.5, va="center", ha="left", color="#888888")

    fig.canvas.draw()   # 先落定变换，符号线宽换算才准
    for sid, cx, cy, size, std in pending:
        iof_symbols.draw_symbol(ax, sid, center=(cx, cy), size=size,
                                standard=std, zorder=10)
    png = f"{out_base}.png"
    pdf = f"{out_base}.pdf"
    fig.savefig(png, dpi=300)
    fig.savefig(pdf)
    plt.close(fig)
    return png, pdf
