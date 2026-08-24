"""R4 MON-1 · 监控指标配置 CRUD —— 维护 metrics 表。

为什么单独写可写连接（同 R2 kb_store 的设计理由）：
- metrics 是「监控配置」辅助表，不是业务查询表（NL2SQL 把它列入 AUX_TABLES 永不查询）。
- R1 的 datasource 是**只读**的（防危险 SQL），不能用来写；
  这里用独立的**可写** sqlite 连接做配置增删改查，两条路径互不干扰。
"""
from __future__ import annotations

import sqlite3

from core import config

# 与 MON-2 计算引擎、MON-4 阈值比对对齐的合法取值
COMPARE_TYPES = ("gte", "lte", "eq")
FREQ_TYPES = ("daily", "hourly", "realtime")


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    _ensure(conn)
    return conn


def _ensure(conn: sqlite3.Connection) -> None:
    """幂等建表（与 data/init_db.py 的 metrics 结构一致）；便于测试/独立库直接可用。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS metrics ("
        "metric_id INTEGER PRIMARY KEY, name TEXT, sql_logic TEXT, threshold REAL, "
        "compare_type TEXT, freq TEXT, enabled INTEGER)"
    )
    conn.commit()


def _row_to_dict(row) -> dict:
    cols = ["metric_id", "name", "sql_logic", "threshold", "compare_type", "freq", "enabled"]
    return dict(zip(cols, row))


def list_metrics(db_path: str | None = None) -> list:
    """列出全部指标（按 metric_id 升序）。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT metric_id, name, sql_logic, threshold, compare_type, freq, enabled "
            "FROM metrics ORDER BY metric_id"
        )
        return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_metric(metric_id: int, db_path: str | None = None) -> dict | None:
    """按 id 取单条配置；不存在返回 None。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT metric_id, name, sql_logic, threshold, compare_type, freq, enabled "
            "FROM metrics WHERE metric_id=?", (metric_id,)
        )
        row = cur.fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def add_metric(
    name: str,
    sql_logic: str,
    threshold: float,
    compare_type: str,
    freq: str,
    enabled: int = 1,
    db_path: str | None = None,
) -> int:
    """新增一条指标配置，返回新 metric_id。"""
    if compare_type not in COMPARE_TYPES:
        raise ValueError(f"compare_type 必须是 {COMPARE_TYPES}，收到 {compare_type!r}")
    if freq not in FREQ_TYPES:
        raise ValueError(f"freq 必须是 {FREQ_TYPES}，收到 {freq!r}")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO metrics (name, sql_logic, threshold, compare_type, freq, enabled) "
            "VALUES (?,?,?,?,?,?)",
            (name, sql_logic, float(threshold), compare_type, freq, int(enabled)),
        )
        new_id = cur.lastrowid
        conn.commit()
        return new_id
    finally:
        conn.close()


def update_metric(metric_id: int, db_path: str | None = None, **fields) -> bool:
    """按字段更新一条指标配置，返回是否有行被改。

    允许改的字段：name / sql_logic / threshold / compare_type / freq / enabled。
    compare_type / freq 受枚举约束；threshold→float、enabled→int。
    """
    allowed = {"name", "sql_logic", "threshold", "compare_type", "freq", "enabled"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"不允许修改的字段：{sorted(bad)}")
    if "compare_type" in fields and fields["compare_type"] not in COMPARE_TYPES:
        raise ValueError(f"compare_type 必须是 {COMPARE_TYPES}")
    if "freq" in fields and fields["freq"] not in FREQ_TYPES:
        raise ValueError(f"freq 必须是 {FREQ_TYPES}")

    sets, vals = [], []
    for k in allowed:
        if k in fields:
            v = fields[k]
            if k == "threshold":
                v = float(v)
            elif k == "enabled":
                v = int(v)
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return False
    vals.append(metric_id)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(f"UPDATE metrics SET {', '.join(sets)} WHERE metric_id=?", vals)
        changed = cur.rowcount
        conn.commit()
        return changed > 0
    finally:
        conn.close()


def set_enabled(metric_id: int, enabled: int, db_path: str | None = None) -> bool:
    """快捷开关：启用 / 停用某指标。"""
    return update_metric(metric_id, db_path=db_path, enabled=enabled)


def delete_metric(metric_id: int, db_path: str | None = None) -> bool:
    """删除一条指标配置，返回是否有行被删。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM metrics WHERE metric_id=?", (metric_id,))
        changed = cur.rowcount
        conn.commit()
        return changed > 0
    finally:
        conn.close()
