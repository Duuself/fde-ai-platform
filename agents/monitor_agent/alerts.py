"""R4 MON-5 · 告警触发 —— 超标时写 alert_log + 站内通知。

设计要点：
- 由 MON-3 的 on_evaluate 回调驱动：每次调度求值后拿到 CompareResult。
- 告警生命周期（去重）：同一指标「首次超标」记一条 active 告警；
  持续超标期间不再重复记（避免刷屏）；恢复达标后把该条置为 resolved。
- alert_log 表由 init_db.py 预建：alert_id/metric_id/actual_value/triggered_at/status/message。
- 站内通知：默认落内存 NotificationCenter（MON-9 前端读）；notify 可替换（扩邮件/IM）。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Callable, Dict, List, Optional

from core import config
from .compare import CompareResult
from .metric_store import get_metric


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _cmp_symbol(ct: str) -> str:
    return {">=": "≥", "<=": "≤", "==": "="}.get(ct, ct)


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _alert_message(metric_id: int, result: CompareResult, db_path: str | None) -> str:
    m = get_metric(metric_id, db_path=db_path)
    name = m["name"] if m else f"#{metric_id}"
    th = m["threshold"] if m else "?"
    ct = m["compare_type"] if m else "?"
    val = result.actual if result.actual is not None else "无数据"
    return f"指标[{name}] 实际值 {val} {_cmp_symbol(ct)} 阈值 {th}（{ct}）"


def write_alert(metric_id: int, result: CompareResult, db_path: str | None = None) -> int:
    """写一条 active 告警，返回 alert_id。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        msg = _alert_message(metric_id, result, db_path)
        cur.execute(
            "INSERT INTO alert_log (metric_id, actual_value, triggered_at, status, message) "
            "VALUES (?,?,?,?,?)",
            (metric_id, result.actual, _now(), "active", msg),
        )
        aid = cur.lastrowid
        conn.commit()
        return aid
    finally:
        conn.close()


def resolve_alert(alert_id: int, db_path: str | None = None) -> bool:
    """把一条 active 告警置为 resolved（指标恢复达标时调用）。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("UPDATE alert_log SET status='resolved' WHERE alert_id=?", (alert_id,))
        changed = cur.rowcount
        conn.commit()
        return changed > 0
    finally:
        conn.close()


def list_alerts(
    db_path: str | None = None, status: Optional[str] = None, limit: int = 100
) -> List[Dict]:
    """读取告警记录（MON-9 前端 / MON-8 趋势用）。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        if status:
            cur.execute(
                "SELECT alert_id,metric_id,actual_value,triggered_at,status,message "
                "FROM alert_log WHERE status=? ORDER BY alert_id DESC LIMIT ?",
                (status, limit),
            )
        else:
            cur.execute(
                "SELECT alert_id,metric_id,actual_value,triggered_at,status,message "
                "FROM alert_log ORDER BY alert_id DESC LIMIT ?",
                (limit,),
            )
        cols = ["alert_id", "metric_id", "actual_value", "triggered_at", "status", "message"]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


class NotificationCenter:
    """极简站内通知中心（内存）。MON-9 前端读 items 展示红点/列表。"""

    def __init__(self) -> None:
        self.items: List[Dict] = []

    def push(self, metric_id: int, result: CompareResult, alert_id: int) -> None:
        self.items.append({
            "metric_id": metric_id,
            "alert_id": alert_id,
            "message": _alert_message(metric_id, result, None),
            "at": _now(),
            "level": "warning",
        })


class AlertManager:
    """把 MON-3 的 on_evaluate 接到「写库 + 通知」，并做去重。

    用法：
        am = AlertManager(db_path)
        scheduler.on_evaluate = am.handle
    """

    def __init__(self, db_path: str | None = None, notify: Optional[NotificationCenter] = None):
        self.db_path = db_path
        self.notify = notify or NotificationCenter()
        self._active: Dict[int, int] = {}   # metric_id -> 当前 active 的 alert_id

    def handle(self, metric_id: int, result: CompareResult) -> None:
        if result.triggered:
            # 首次超标才记；持续超标不重复记
            if metric_id not in self._active:
                aid = write_alert(metric_id, result, self.db_path)
                self._active[metric_id] = aid
                self.notify.push(metric_id, result, aid)
        else:
            # 恢复达标：把当前 active 告警收尾
            aid = self._active.pop(metric_id, None)
            if aid is not None:
                resolve_alert(aid, self.db_path)
