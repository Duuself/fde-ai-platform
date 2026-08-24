"""R4 MON-8 · 历史趋势 —— 每次求值结果落 metric_history，支持查长期趋势与绘图。

与 metrics / alert_log 同库（默认 config.DB_PATH = business.db）：
- record_evaluation(metric_id, result) ：把一次 CompareResult 写进 metric_history
- get_history(metric_id, limit)        ：按时间升序取历史，给 MON-6 趋势线 / MON-9 前端
- get_trend_chart(metric_id, title)    ：折线图 base64 PNG（复用 R3 charts.make_line）

设计要点：
- 历史记录是「监控的强制性副作用」——只要调度器跑过求值，就该留痕，
  因此 HistoryRecorder.handle 作为调度器内置监听者自动挂上（见 scheduler.py）。
- status 区分 ok / no_data：actual 非 None=ok；None=本次无取值（不误记超标，但留痕以便看断点）。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Optional

from core import config
from .compare import CompareResult


def _connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_history_table(db_path: Optional[str] = None) -> None:
    """确保 metric_history 表存在。

    init_db.py 的 create_tables 也会建它；这里兜底，方便真库 / 测试库不跑整库重建也能用。
    CREATE TABLE IF NOT EXISTS，幂等可重复调用。
    """
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metric_history (
                history_id   INTEGER PRIMARY KEY,
                metric_id    INTEGER,
                value        REAL,
                ts           TEXT,
                triggered    INTEGER,
                compare_type TEXT,
                threshold    REAL,
                status       TEXT,
                FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def record_evaluation(
    metric_id: int,
    result: CompareResult,
    db_path: Optional[str] = None,
) -> int:
    """把一次求值（CompareResult）落库，返回新 history_id。

    status : actual 非 None → "ok"；None → "no_data"（无数据 / 配置缺失）。
    triggered: 取 result.triggered（无数据时恒为 False，不误记超标）。
    """
    ensure_history_table(db_path)
    status = "ok" if result.actual is not None else "no_data"
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO metric_history "
            "(metric_id, value, ts, triggered, compare_type, threshold, status) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                metric_id,
                result.actual,                   # None → SQL NULL
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                1 if result.triggered else 0,
                result.compare_type,
                result.threshold,
                status,
            ),
        )
        new_id = cur.lastrowid
        conn.commit()
        return new_id
    finally:
        conn.close()


def get_history(
    metric_id: int,
    limit: Optional[int] = None,
    db_path: Optional[str] = None,
) -> list:
    """按时间升序取某指标的历史。

    limit 给定时取「最近 N 条」（底层 ORDER BY ts ASC, history_id ASC，先全量再截尾由调用方理解；
    这里直接 LIMIT，配合升序即最近 N 条最早的——如需最近 N 条最新的调用方再 reverse）。
    为简单明确：limit 取「最早的 N 条」用于趋势起点的稳定；MON-6 一般取全量画趋势。
    """
    ensure_history_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        if limit:
            cur.execute(
                "SELECT history_id, metric_id, value, ts, triggered, compare_type, threshold, status "
                "FROM metric_history WHERE metric_id=? ORDER BY ts ASC, history_id ASC LIMIT ?",
                (metric_id, int(limit)),
            )
        else:
            cur.execute(
                "SELECT history_id, metric_id, value, ts, triggered, compare_type, threshold, status "
                "FROM metric_history WHERE metric_id=? ORDER BY ts ASC, history_id ASC",
                (metric_id,),
            )
        cols = ["history_id", "metric_id", "value", "ts", "triggered",
                "compare_type", "threshold", "status"]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def get_trend_chart(
    metric_id: int,
    title: str = "",
    limit: Optional[int] = None,
    db_path: Optional[str] = None,
) -> str:
    """生成该指标的值趋势折线图（base64 PNG）；无数据 / matplotlib 不可用时返回空串。"""
    rows = get_history(metric_id, limit=limit, db_path=db_path)
    if not rows:
        return ""
    series = [{"ts": r["ts"], "value": r["value"]} for r in rows]
    try:
        from agents.report_agent.charts import make_line
    except Exception:
        return ""
    return make_line(series, x_col="ts", y_col="value", title=title or f"指标 {metric_id} 趋势")


class HistoryRecorder:
    """挂到调度器 on_evaluate / listener 上的历史记录器（绑定 db_path）。

    接口与 MON-5 AlertManager.handle 一致：(metric_id, CompareResult) -> None，
    因此可直接作为调度器监听者。
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path
        ensure_history_table(db_path)

    def handle(self, metric_id: int, result: CompareResult) -> None:
        record_evaluation(metric_id, result, db_path=self.db_path)
