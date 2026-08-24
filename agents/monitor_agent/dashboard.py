"""R4 MON-6 · 仪表盘数据聚合层 —— 给 MON-9 前端提供「即取即用」的看板数据。

设计要点：
- 本模块是「纯数据层」，不碰 Streamlit；MON-9 只负责把这里返回的 dict 渲染成卡片/图表。
- 聚合三类信息：
    1) 每个指标一张卡片：当前值 / 阈值 / 状态 / 最后运行时间 / 趋势折线图(base64)
    2) 告警列表（active 优先）+ 活动告警数
    3) 整体健康度小结（总指标数、启用数、超标数、无数据数）
- 当前值来源：优先用传入的 scheduler.snapshot()（实时、含 last_run），
  否则现场跑一次 evaluate_metric（MON-2+MON-4）保证值新鲜。
- 趋势图直接复用 MON-8 的 get_trend_chart（底层走 R3 charts.make_line）。
- run_refresh=True 时会临时起一个 MonitorScheduler 跑一轮 run_all_now()，
  既补历史（MON-8 落库）又刷新快照；不传 scheduler 时这也是唯一的「手动刷新」入口。
"""
from __future__ import annotations

from typing import Dict, List, Optional

from .metric_store import list_metrics, COMPARE_TYPES
from .compare import evaluate_metric, CompareResult
from .history_store import get_history, get_trend_chart
from .alerts import list_alerts


# 状态 -> 中文标签 / 徽标色（给前端直接用）
STATUS_ZH = {
    "ok": "达标",
    "triggered": "超标",
    "no_data": "无数据",
}
STATUS_COLOR = {
    "ok": "#2E7D32",        # 绿
    "triggered": "#C62828",  # 红
    "no_data": "#9E9E9E",    # 灰
}


def _status(result: CompareResult) -> str:
    """由 CompareResult 推状态标签。"""
    if result.triggered:
        return "triggered"
    if result.actual is None:
        return "no_data"
    return "ok"


def _metric_card(m: dict, result: CompareResult, db_path: Optional[str]) -> dict:
    """构造单个指标卡片数据。"""
    mid = m["metric_id"]
    hist = get_history(mid, db_path=db_path)
    last_run = hist[-1]["ts"] if hist else None
    chart = get_trend_chart(mid, title=m["name"], db_path=db_path)
    return {
        "metric_id": mid,
        "name": m["name"],
        "sql_logic": m["sql_logic"],
        "threshold": m["threshold"],
        "compare_type": m["compare_type"],
        "freq": m["freq"],
        "enabled": bool(m["enabled"]),
        "value": result.actual,                 # None 表示本次无取值
        "triggered": result.triggered,
        "status": _status(result),
        "status_zh": STATUS_ZH[_status(result)],
        "color": STATUS_COLOR[_status(result)],
        "reason": result.reason,
        "last_run": last_run,
        "history_count": len(hist),
        "trend_chart": chart,                   # base64 PNG，空串表示无图
    }


def build_dashboard(
    db_path: Optional[str] = None,
    source=None,
    scheduler=None,
    run_refresh: bool = False,
) -> dict:
    """聚合整个监控看板数据。

    参数：
        db_path     : 指标/历史库路径（默认 business.db）
        source      : 只读数据源（MON-2 取数用）
        scheduler   : 可选，传入运行中的 MonitorScheduler 则直接读其 snapshot（实时值+最后运行）
        run_refresh : True 时先临时跑一轮 run_all_now()（补历史+刷新），不依赖线程

    返回 dict：
        {
          "metrics": [卡片...],
          "alerts": [告警记录...],
          "active_alerts": [活动告警...],
          "is_running": bool,
          "summary": {...},
        }
    """
    if run_refresh and scheduler is None:
        from .scheduler import MonitorScheduler
        tmp = MonitorScheduler(db_path=db_path, source=source)
        tmp.run_all_now()

    snap = {}
    running = False
    if scheduler is not None:
        snap = scheduler.snapshot()
        running = scheduler.is_running

    metrics: List[dict] = []
    for m in list_metrics(db_path):
        mid = m["metric_id"]
        if mid in snap:
            res = snap[mid]
        else:
            res = evaluate_metric(mid, db_path=db_path, source=source)
        metrics.append(_metric_card(m, res, db_path))

    # 告警：active 在前，便于前端红点
    alerts = list_alerts(db_path=db_path, limit=50)
    active = [a for a in alerts if a["status"] == "active"]

    summary = {
        "total": len(metrics),
        "enabled": sum(1 for c in metrics if c["enabled"]),
        "triggered": sum(1 for c in metrics if c["status"] == "triggered"),
        "no_data": sum(1 for c in metrics if c["status"] == "no_data"),
        "ok": sum(1 for c in metrics if c["status"] == "ok"),
        "active_alerts": len(active),
    }

    return {
        "metrics": metrics,
        "alerts": alerts,
        "active_alerts": active,
        "is_running": running,
        "summary": summary,
    }
