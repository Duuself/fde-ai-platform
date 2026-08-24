"""R5 REVIEW-1 · 审查规则模板 CRUD —— 维护 audit_rules 表。

设计理由（同 R4 metric_store / R2 kb_store）：
- audit_rules 是「审查配置」辅助表，不是业务查询表（NL2SQL 不查它）。
- R1 的 datasource 是**只读**的（防危险 SQL），不能用来写；
  这里用独立的**可写** sqlite 连接做配置增删改查，两条路径互不干扰。
"""
from __future__ import annotations

import sqlite3

from core import config

# 与 REVIEW-3 规则引擎对齐的合法取值（源自 data/init_db.py 预置规则）
CATEGORIES = ("合规", "格式", "完整性")
CHECK_TYPES = ("presence", "consistency", "regex", "required_fields")
SEVERITIES = ("high", "medium", "low")


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    _ensure(conn)
    return conn


def _ensure(conn: sqlite3.Connection) -> None:
    """幂等建表（与 data/init_db.py 的 audit_rules 结构一致）；便于测试/独立库直接可用。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS audit_rules ("
        "rule_id INTEGER PRIMARY KEY, name TEXT, category TEXT, "
        "check_type TEXT, expression TEXT, severity TEXT)"
    )
    conn.commit()


def _row_to_dict(row) -> dict:
    cols = ["rule_id", "name", "category", "check_type", "expression", "severity"]
    return dict(zip(cols, row))


def list_rules(db_path: str | None = None) -> list:
    """列出全部规则（按 rule_id 升序）。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT rule_id, name, category, check_type, expression, severity "
            "FROM audit_rules ORDER BY rule_id"
        )
        return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_rule(rule_id: int, db_path: str | None = None) -> dict | None:
    """按 id 取单条规则；不存在返回 None。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT rule_id, name, category, check_type, expression, severity "
            "FROM audit_rules WHERE rule_id=?", (rule_id,)
        )
        row = cur.fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def add_rule(
    name: str,
    category: str,
    check_type: str,
    expression: str,
    severity: str = "medium",
    db_path: str | None = None,
) -> int:
    """新增一条规则模板，返回新 rule_id。"""
    if category not in CATEGORIES:
        raise ValueError(f"category 必须是 {CATEGORIES}，收到 {category!r}")
    if check_type not in CHECK_TYPES:
        raise ValueError(f"check_type 必须是 {CHECK_TYPES}，收到 {check_type!r}")
    if severity not in SEVERITIES:
        raise ValueError(f"severity 必须是 {SEVERITIES}，收到 {severity!r}")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO audit_rules (name, category, check_type, expression, severity) "
            "VALUES (?,?,?,?,?)",
            (name, category, check_type, expression, severity),
        )
        new_id = cur.lastrowid
        conn.commit()
        return new_id
    finally:
        conn.close()


def update_rule(rule_id: int, db_path: str | None = None, **fields) -> bool:
    """按字段更新一条规则，返回是否有行被改。

    允许改的字段：name / category / check_type / expression / severity。
    category / check_type / severity 受枚举约束。
    """
    allowed = {"name", "category", "check_type", "expression", "severity"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"不允许修改的字段：{sorted(bad)}")
    if "category" in fields and fields["category"] not in CATEGORIES:
        raise ValueError(f"category 必须是 {CATEGORIES}")
    if "check_type" in fields and fields["check_type"] not in CHECK_TYPES:
        raise ValueError(f"check_type 必须是 {CHECK_TYPES}")
    if "severity" in fields and fields["severity"] not in SEVERITIES:
        raise ValueError(f"severity 必须是 {SEVERITIES}")

    sets, vals = [], []
    for k in allowed:
        if k in fields:
            sets.append(f"{k}=?")
            vals.append(fields[k])
    if not sets:
        return False
    vals.append(rule_id)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(f"UPDATE audit_rules SET {', '.join(sets)} WHERE rule_id=?", vals)
        changed = cur.rowcount
        conn.commit()
        return changed > 0
    finally:
        conn.close()


def set_severity(rule_id: int, severity: str, db_path: str | None = None) -> bool:
    """快捷改严重度。"""
    return update_rule(rule_id, db_path=db_path, severity=severity)


def delete_rule(rule_id: int, db_path: str | None = None) -> bool:
    """删除一条规则，返回是否有行被删。"""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM audit_rules WHERE rule_id=?", (rule_id,))
        changed = cur.rowcount
        conn.commit()
        return changed > 0
    finally:
        conn.close()
