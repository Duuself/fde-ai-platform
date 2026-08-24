"""REPORT-4 · 趋势与异常分析

设计要点（对应 Step 3 R3 任务拆解）：
- 输入是一张时序表（如 daily_trend：[{日期, 销售额}, ...]）
- 趋势：把序列分成前后两半，比较均值变化方向（涨/跌/持平）
- 异常：用 z-score（偏离均值超过 z 倍标准差）标记离群日
  —— 这是"轻量可解释"的做法，够报告用；要更强可换季节性/同比模型
"""
from __future__ import annotations

from typing import Any, Dict, List


def _to_floats(rows: List[Dict[str, Any]], value_col: str) -> List[float]:
    out = []
    for r in rows:
        v = r.get(value_col)
        if v is None:
            continue
        try:
            out.append(float(v))
        except (TypeError, ValueError):
            continue
    return out


def trend_summary(rows: List[Dict[str, Any]], value_col: str = "销售额") -> Dict[str, Any]:
    """前后两半均值对比，给出方向 + 变化幅度。"""
    vals = _to_floats(rows, value_col)
    if len(vals) < 2:
        return {"direction": "数据不足", "pct_change": 0.0,
                "first_half_avg": None, "second_half_avg": None}
    mid = len(vals) // 2
    first = sum(vals[:mid]) / max(len(vals[:mid]), 1)
    second = sum(vals[mid:]) / max(len(vals[mid:]), 1)
    if first == 0:
        pct = 0.0 if second == 0 else 100.0
    else:
        pct = (second - first) / first * 100.0
    if second > first * 1.001:
        direction = "↑ 上升"
    elif second < first * 0.999:
        direction = "↓ 下降"
    else:
        direction = "→ 持平"
    return {
        "direction": direction,
        "pct_change": round(pct, 1),
        "first_half_avg": round(first, 2),
        "second_half_avg": round(second, 2),
    }


def detect_anomalies(rows: List[Dict[str, Any]], value_col: str = "销售额",
                     date_col: str = "日期", z_threshold: float = 2.0) -> List[Dict[str, Any]]:
    """标记偏离均值超过 z 倍标准差的离群点。"""
    vals = _to_floats(rows, value_col)
    if len(vals) < 3:
        return []
    mean = sum(vals) / len(vals)
    var = sum((x - mean) ** 2 for x in vals) / len(vals)
    std = var ** 0.5
    if std == 0:
        return []
    anomalies: List[Dict[str, Any]] = []
    for r, v in zip(rows, vals):
        z = (v - mean) / std
        if abs(z) >= z_threshold:
            anomalies.append({
                "date": r.get(date_col),
                "value": v,
                "z": round(z, 2),
            })
    return anomalies
