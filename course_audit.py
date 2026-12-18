"""路线一致性检查（Event Audit 精简版）。

规则来源：Purple Pen 的 Event Audit（Reports.cs），按生成器现有
数据裁剪到九条。只产出提示，绝不阻断出图——调用方自行决定如何
呈现（-audit.txt 报告 + 网页端检查报告块 + 命令行摘要）。

输入口径：points 是按路线顺序排列的点位列表，每项为 dict：
    {"role": "start"|"control"|"finish",
     "num":  检查点序号（1 起，仅 control 有）,
     "code": 检查点代码（仅 control 有）,
     "x", "y": 投影坐标（米，图幅中心原点，与渲染同一套）,
     "desc": D 栏特征名（与说明表同一份数据）}
未被指定的起点/终点不放进列表——NO_START / NO_FINISH 据此判定
（生成器在自选模式下会给未指定的起终点自动补位，那不算「指定」）。

规则与严重度：
    错误  CODE_LOW（代码 <31）、CODE_DUP（代码重复）、
          NO_START、NO_FINISH（有检查点却缺起/终点）
    警告  TOO_CLOSE（两检查点 <30 m）、SIMILAR_CLOSE（同特征
          两检查点 <60 m）、LEG_SHORT（段长 <30 m）、
          OFF_MAP（点位超出图幅）、DESC_MISSING（D 栏特征为空）
    提示  CLIMB_MISSING（全长 >1 km 但爬升为 0/不可用，数据质量）

积分赛（Score）模式（mode="score"）的差异：没有路线顺序与段长
概念——LEG_SHORT 不适用（跳过）；CODE_LOW 由 SCORE_CODE（警告）
取代：代码不在 110–199 的检查点不得分（分值为 0）。分值规则
（score_points）：110–199 内按十位定分，11x=10、12x=20、13x=30、
14x=40、15x=50……19x=90；区间外为 0。

每条警告 = {"rule": 规则 id, "severity": "错误"|"警告"|"提示",
"message": 中文说明（点名涉及的检查点）}。
"""

import math
import time
from collections import defaultdict

SEV_ERROR = "错误"
SEV_WARN = "警告"
SEV_NOTE = "提示"

MIN_CODE = 31            # IOF：检查点代码须 ≥31
MIN_SPACING = 30.0       # 两检查点最小间距（米）
MIN_SIMILAR = 60.0       # 同特征两检查点最小间距（米）
MIN_LEG = 30.0           # 最短段长（米）
CLIMB_MIN_TOTAL = 1000.0  # 爬升缺失提示只针对 >1 km 的路线
SCORE_CODE_MIN = 110     # 积分赛得分代码区间 110–199
SCORE_CODE_MAX = 199


def score_points(code):
    """积分赛分值：代码 110–199 按十位定分——(⌊code/10⌋ − 10) × 10，
    即 11x=10、12x=20、13x=30、14x=40、15x=50……19x=90；
    区间外（或无代码）为 0 分。主程序、说明表、网页端共用此口径。"""
    if code is None:
        return 0
    try:
        code = int(code)
    except (TypeError, ValueError):
        return 0
    if SCORE_CODE_MIN <= code <= SCORE_CODE_MAX:
        return (code // 10 - 10) * 10
    return 0


def _label(pt):
    if pt["role"] == "start":
        return "起点"
    if pt["role"] == "finish":
        return "终点"
    return f"检查点 {pt['num']}"


def audit_course(points, total, climb, half_w, half_h, mode="normal"):
    """points/total/climb/half_w/half_h 见模块说明；mode="score"
    时按积分赛口径（跳过 LEG_SHORT，CODE_LOW 换成 SCORE_CODE）。
    返回警告列表，顺序为 错误 → 警告 → 提示（同级按规则与点号顺序）。"""
    warnings = []
    score = (mode == "score")

    def add(rule, severity, message):
        warnings.append({"rule": rule, "severity": severity,
                         "message": message})

    controls = [p for p in points if p["role"] == "control"]
    has_start = any(p["role"] == "start" for p in points)
    has_finish = any(p["role"] == "finish" for p in points)

    # ---- 错误 ----
    if controls and not has_start:
        add("NO_START", SEV_ERROR,
            "路线缺少起点：有检查点但未指定起点位置")
    if controls and not has_finish:
        add("NO_FINISH", SEV_ERROR,
            "路线缺少终点：有检查点但未指定终点位置")
    # D2 修复（2026-11-16 故障排查）：起/终点已由生成端自动安放并
    # 画进成品时，不再报缺失错误，降为提示，标明系自动安放。
    for p in points:
        if p["role"] == "start" and p.get("auto"):
            add("AUTO_START", SEV_NOTE,
                "起点由程序自动安放（未显式指定），位置可按需调整")
        if p["role"] == "finish" and p.get("auto"):
            add("AUTO_FINISH", SEV_NOTE,
                "终点由程序自动安放（未显式指定），位置可按需调整")
    if not score:
        for p in controls:
            if p.get("code") is not None and p["code"] < MIN_CODE:
                add("CODE_LOW", SEV_ERROR,
                    f"检查点 {p['num']} 的代码 {p['code']} 小于 31"
                    "（IOF 规定检查点代码须为 31 以上）")
    by_code = defaultdict(list)
    for p in controls:
        if p.get("code") is not None:
            by_code[p["code"]].append(p["num"])
    for code in sorted(by_code):
        nums = by_code[code]
        if len(nums) >= 2:
            add("CODE_DUP", SEV_ERROR,
                f"代码 {code} 被检查点 "
                + "、".join(str(n) for n in nums) + " 重复使用")

    # ---- 警告 ----
    if score:
        for p in controls:
            if score_points(p.get("code")) == 0:
                add("SCORE_CODE", SEV_WARN,
                    f"检查点 {p['num']} 的代码 {p.get('code')} 不在 "
                    "110–199 积分代码区间内，该点分值为 0"
                    "（积分赛按代码定分：11x=10、12x=20、13x=30、"
                    "14x=40……）")
    for p in points:
        if abs(p["x"]) > half_w or abs(p["y"]) > half_h:
            add("OFF_MAP", SEV_WARN,
                f"{_label(p)} 超出图幅范围（不在已绘制区域内）")
    for i, a in enumerate(controls):
        for b in controls[i + 1:]:
            d = math.dist((a["x"], a["y"]), (b["x"], b["y"]))
            if d < MIN_SPACING:
                add("TOO_CLOSE", SEV_WARN,
                    f"检查点 {a['num']} 与检查点 {b['num']} 相距仅 "
                    f"{d:.0f} 米（小于 30 米最小间距）")
            da = (a.get("desc") or "").strip()
            if da and da == (b.get("desc") or "").strip() \
                    and d < MIN_SIMILAR:
                add("SIMILAR_CLOSE", SEV_WARN,
                    f"检查点 {a['num']} 与检查点 {b['num']} 特征相同"
                    f"（{da}）且相距仅 {d:.0f} 米（小于同特征 60 米）")
    if not score:   # 积分赛无路线顺序与段长概念，不查 LEG_SHORT
        for a, b in zip(points, points[1:]):
            d = math.dist((a["x"], a["y"]), (b["x"], b["y"]))
            if d < MIN_LEG:
                add("LEG_SHORT", SEV_WARN,
                    f"{_label(a)} → {_label(b)} 段长仅 {d:.0f} 米"
                    "（小于 30 米）")
    for p in controls:
        if not (p.get("desc") or "").strip():
            add("DESC_MISSING", SEV_WARN,
                f"检查点 {p['num']} 未填写特征说明（说明表 D 栏为空）")

    # ---- 提示 ----
    # 积分赛说明表头不印全长/爬升，此提示不适用
    if not score and total and total > CLIMB_MIN_TOTAL and not climb:
        add("CLIMB_MISSING", SEV_NOTE,
            f"路线全长约 {total:.0f} 米，但爬升数据不可用（为 0），"
            "说明表的爬升数据缺失，仅作数据质量提示")

    order = {SEV_ERROR: 0, SEV_WARN: 1, SEV_NOTE: 2}
    warnings.sort(key=lambda w: order[w["severity"]])
    return warnings


def format_report(title, coords, scale, n_controls, total, climb,
                  warnings, mode="normal", score_total=None):
    """把警告列表排成 -audit.txt 的文本（表头 + 按严重度分组）。
    积分赛（mode="score"）无路线顺序，表头改印总分值。"""
    if mode == "score":
        summary = (f"检查点 {n_controls} 个（积分赛，无固定顺序），"
                   f"总分值 {score_total or 0} 分")
    else:
        summary = (f"检查点 {n_controls} 个，全长约 {total:.0f} 米，"
                   f"爬升约 {climb:.0f} 米")
    lines = [
        "路线一致性检查报告（仅提示，不影响出图）",
        f"路线：{title}（中心 {coords}）  比例尺 1:{scale}",
        summary,
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M')}",
        "",
    ]
    if not warnings:
        lines.append("一致性检查：未发现问题")
        return "\n".join(lines) + "\n"
    for sev in (SEV_ERROR, SEV_WARN, SEV_NOTE):
        group = [w for w in warnings if w["severity"] == sev]
        if not group:
            continue
        lines.append(f"【{sev}】{len(group)} 项")
        for w in group:
            lines.append(f"- [{w['rule']}] {w['message']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
