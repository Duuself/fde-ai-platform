"""数据源抽象层 —— 所有数据查询的统一入口。

设计要点（对应 Step 3 数据源抽象层决策）：
- 现在用 SQLite（模拟数据），将来切 MySQL / PostgreSQL 只改这里
- 默认只读模式，杜绝误执行写操作 —— 这是 NL2SQL 安全的基石
- query() 返回字典列表，业务代码不用碰裸游标
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from .config import DB_PATH


class DataSource:
    def __init__(self, db_path: str = DB_PATH, read_only: bool = True):
        self.db_path = db_path
        self.read_only = read_only

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row  # 让结果能用字段名访问
        try:
            yield conn
        finally:
            conn.close()

    def query(self, sql: str, params: Optional[Dict] = None) -> List[Dict[str, Any]]:
        """执行只读查询，返回字典列表。写操作会被拦截。"""
        if self.read_only and not _is_readonly_safe(sql):
            raise PermissionError(
                f"[datasource] 只读模式已拦截非查询语句：{sql[:80]}"
            )
        with self._connect() as conn:
            cur = conn.execute(sql, params or {})
            rows = cur.fetchall()
        return [dict(r) for r in rows]

    def execute(self, sql: str) -> int:
        """执行写操作（默认禁用）。需要写库时请显式使用可写实例。"""
        if self.read_only:
            raise PermissionError("[datasource] 当前为只读模式，禁止写操作")
        with self._connect() as conn:
            cur = conn.execute(sql)
            conn.commit()
            return cur.rowcount

    def tables(self) -> List[str]:
        """列出当前库所有表名。"""
        rows = self.query(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        return [r["name"] for r in rows]

    def schema(self, table: str) -> List[Dict[str, Any]]:
        """返回某张表的字段结构（名称 / 类型 / 是否主键）。"""
        return self.query(f"PRAGMA table_info({table})")


def _is_readonly_safe(sql: str) -> bool:
    """判定一条 SQL 是否属于"只读"范畴（SELECT / WITH / PRAGMA）。"""
    s = sql.strip().lower()
    return (
        s.startswith("select")
        or s.startswith("with")
        or s.startswith("pragma")
    )


# 全局默认实例：5 个应用共用（默认只读，最安全）
default_source = DataSource()
