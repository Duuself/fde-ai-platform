"""R4 MON-4 · 阈值比对 —— actual vs threshold 按 compare_type 判定是否超标。

纯函数，零副作用，单测友好。被 MON-3 调度循环、MON-5 告警直接复用。

compare_type 语义（与 MON-1 枚举一致）：
    gte : actual >= threshold 才算「达标」，低于则触发（如日销售额底线）
    lte : actual <= threshold 才算「达标」，高于则触发（如退款率上限）
    eq  : actual == threshold 才算「达标」，不等则触发
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .metric_store import COMPARE_TYPES, get_metric
from .engine import compute_metric


@dataclass
class CompareResult:
    triggered: bool                  # 是否超标（需告警）
    direction: Optional[str]         # above / below / equal / not_equal / None(无数据)
    actual: Optional[float]
    threshold: float
    compare_type: str
    reason: str                      # 人类可读说明（含无数据原因）


def compare(actual, threshold, compare_type: str) -> CompareResult:
    """actual vs threshold 单值比对（纯函数）。

    actual 为 None（本次无取值）→ 不触发，direction=None，reason 标注 no_data。
    """
    if compare_type not in COMPARE_TYPES:
        raise ValueError(f"compare_type 必须是 {COMPARE_TYPES}，收到 {compare_type!r}")

    t = float(threshold)

    if actual is None:
        return CompareResult(
            triggered=False, direction=None, actual=None,
            threshold=t, compare_type=compare_type,
            reason="no_data: 本次无取值，跳过比对（不误报）",
        )

    a = float(actual)
    if compare_type == "gte":
        ok = a >= t
        direction = "above" if ok else "below"
    elif compare_type == "lte":
        ok = a <= t
        direction = "below" if ok else "above"
    else:  # eq
        ok = abs(a - t) < 1e-9
        direction = "equal" if ok else "not_equal"

    return CompareResult(
        triggered=not ok, direction=direction, actual=a,
        threshold=t, compare_type=compare_type,
        reason="",
    )


def evaluate_metric(
    metric_id: int,
    db_path: Optional[str] = None,
    source=None,
) -> CompareResult:
    """MON-2 + MON-4 组合：取配置 → 取数 → 比对，一步到位。

    返回 CompareResult 供 MON-3 调度 / MON-5 告警直接消费。
    配置缺失或无数据时均不触发（triggered=False），不会误报。
    """
    m = get_metric(metric_id, db_path=db_path)
    if m is None:
        return CompareResult(
            triggered=False, direction=None, actual=None,
            threshold=float("nan"), compare_type="?",
            reason=f"指标 {metric_id} 不存在",
        )

    cr = compute_metric(metric_id, db_path=db_path, source=source)
    if not cr.ok:
        return CompareResult(
            triggered=False, direction=None, actual=None,
            threshold=m["threshold"], compare_type=m["compare_type"],
            reason=f"no_data: {cr.error}",
        )
    return compare(cr.value, m["threshold"], m["compare_type"])
