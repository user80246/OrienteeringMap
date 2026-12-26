# -*- coding: utf-8 -*-
"""run.json 最小契约（2026-12-26 借想法 B，Claude 最小版）。

只对交付门/复审/A-B 对照实际直读的字段做离线键与类型
检查，不建登记表、不为每个工具写元数据。口径问题（同名
字段两种算法）靠 census 对账，本契约抓不到、也不假装抓。

字段清单来源（实际读方）：
- 交付门/验收：delivery_gate{pass,status,failures,warnings,
  metrics}、evidence_coverage、integration_beds；
- 复审/A-B：decl_deg/decl_date/decl_lock、hrdem_pinned/
  hrdem_source/hrdem_assets、lat/lon/scale/style、run_date；
- 无损对照：lossless_proof、preview_tier。
校验只公告不拦截出图（与交付门同处置：拦截冒充交付，
不没收工作图）。
"""

# 顶层键 -> 允许类型（None 表示该键可为 None，另列可空集）
RUN_RECORD_FIELDS = {
    "decl_deg": (int, float),
    "decl_src": (str,),
    "decl_date": (str,),
    "decl_lock": (dict,),
    "lat": (int, float),
    "lon": (int, float),
    "scale": (int, float),
    "style": (str,),
    "hrdem_pinned": (bool,),
    "hrdem_source": (str,),
    "hrdem_assets": (dict, list),
    "integration_beds": (dict,),
    "run_date": (str,),
    "evidence_coverage": (dict,),
    "road_standard": (dict,),
    "delivery_gate": (dict,),
    "lossless_proof": (dict,),
    "preview_tier": (bool,),
}
_NULLABLE = {"decl_src", "decl_date", "hrdem_source",
             "hrdem_assets", "integration_beds",
             "evidence_coverage", "road_standard",
             "delivery_gate"}

_GATE_FIELDS = {
    "pass": (bool,), "status": (str,),
    "failures": (list,), "warnings": (list,),
    "metrics": (dict,),
}
# metrics 中复审直读的份额/比值键（可为 None＝算不出，
# 未知≠0 由交付门判，本契约只查类型与非负）
_METRIC_NUM_KEYS = (
    "unresolved_share", "pending_share",
    "unidentified_share", "expected_green_share",
    "veg_produced_ratio", "provisional_405_ratio",
)


def _is_num(v):
    return isinstance(v, (int, float)) \
        and not isinstance(v, bool)


def _check_areas(obj, path, errors):
    """递归：*_m2 / *_area_m2 数值不得为负。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _is_num(v) and (str(k).endswith("_m2")
                               or str(k).endswith("_area")):
                if v < 0:
                    errors.append(
                        "%s.%s negative area %r" % (path, k, v))
            else:
                _check_areas(v, "%s.%s" % (path, k), errors)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_areas(v, "%s[%d]" % (path, i), errors)


def validate_run_record(rec):
    """返回错误字符串列表，空＝契约成立。纯函数不改输入。"""
    errors = []
    if not isinstance(rec, dict):
        return ["run record is not a dict"]
    for key, types in RUN_RECORD_FIELDS.items():
        if key not in rec:
            errors.append("missing key %s" % key)
            continue
        v = rec[key]
        if v is None:
            if key not in _NULLABLE:
                errors.append("%s is None (not nullable)" % key)
            continue
        if not isinstance(v, types) or (
                _is_num(v) is False
                and types == (int, float)):
            errors.append("%s wrong type %s"
                          % (key, type(v).__name__))
    gate = rec.get("delivery_gate")
    if isinstance(gate, dict):
        for key, types in _GATE_FIELDS.items():
            if key not in gate:
                errors.append("delivery_gate missing %s" % key)
            elif not isinstance(gate[key], types):
                errors.append("delivery_gate.%s wrong type %s"
                              % (key, type(gate[key]).__name__))
        metrics = gate.get("metrics")
        if isinstance(metrics, dict):
            for key in _METRIC_NUM_KEYS:
                if key in metrics and metrics[key] is not None:
                    if not _is_num(metrics[key]):
                        errors.append(
                            "metrics.%s not numeric" % key)
                    elif metrics[key] < 0:
                        errors.append(
                            "metrics.%s negative" % key)
    _check_areas(rec, "run", errors)
    return errors
