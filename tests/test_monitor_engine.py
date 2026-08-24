"""R4 MON-2 计算引擎测试 —— 用临时库隔离，绝不碰真实 business.db。

覆盖：标量正常、0 行、NULL、多行、多列、非数值、坏 SQL、
指标不存在、端到端集成（真意义指标成功）、无数据收口。
"""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.datasource import DataSource
from agents.monitor_agent.engine import (
    compute_sql_value,
    compute_metric,
    ComputeError,
    ComputeResult,
)
from agents.monitor_agent import metric_store

# 最小 schema：metrics（与 metric_store 期望一致）+ 一张数据表 tm
SCHEMA = """
CREATE TABLE metrics (
    metric_id INTEGER PRIMARY KEY,
    name TEXT, sql_logic TEXT, threshold REAL,
    compare_type TEXT, freq TEXT, enabled INTEGER
);
CREATE TABLE tm (v REAL, label TEXT);
"""


@pytest.fixture
def tmpdb(tmp_path):
    p = tmp_path / "m.db"
    conn = sqlite3.connect(p)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO tm VALUES (100.0,'a'),(200.0,'b'),(300.0,'c')")
    conn.commit()
    conn.close()
    return str(p)


def _src(db):
    return DataSource(db)


def test_scalar_ok(tmpdb):
    assert compute_sql_value("SELECT SUM(v) FROM tm", source=_src(tmpdb)) == 600.0
    assert compute_sql_value("SELECT AVG(v) FROM tm", source=_src(tmpdb)) == 200.0


def test_empty_rows_raises(tmpdb):
    # 非聚合 + 无命中 → 0 行
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT v FROM tm WHERE label='zzz'", source=_src(tmpdb))


def test_null_value_raises(tmpdb):
    # 聚合空集合 → 1 行 [NULL]（如「当天无订单」）
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT SUM(v) FROM tm WHERE label='zzz'", source=_src(tmpdb))


def test_multi_row_raises(tmpdb):
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT v FROM tm", source=_src(tmpdb))


def test_multi_col_raises(tmpdb):
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT v, label FROM tm", source=_src(tmpdb))


def test_non_numeric_raises(tmpdb):
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT label FROM tm LIMIT 1", source=_src(tmpdb))


def test_bad_sql_raises(tmpdb):
    with pytest.raises(ComputeError):
        compute_sql_value("SELECT * FROM nonexistent_tbl", source=_src(tmpdb))


def test_compute_metric_missing(tmpdb):
    r = compute_metric(999, db_path=tmpdb)
    assert isinstance(r, ComputeResult)
    assert r.ok is False and r.value is None and "不存在" in (r.error or "")


def test_compute_metric_integration(tmpdb):
    mid = metric_store.add_metric(
        "测试均值", "SELECT AVG(v) FROM tm", 150.0, "gte", "daily", 1, db_path=tmpdb
    )
    r = compute_metric(mid, db_path=tmpdb, source=_src(tmpdb))
    assert r.ok is True
    assert r.value == 200.0
    assert r.name == "测试均值"


def test_compute_metric_no_data(tmpdb):
    # 指向无数据的查询 → 收口为 ok=False / value=None / error 有内容（不误报）
    mid = metric_store.add_metric(
        "空指标", "SELECT SUM(v) FROM tm WHERE label='nope'", 1.0, "gte", "daily", 1, db_path=tmpdb
    )
    r = compute_metric(mid, db_path=tmpdb, source=_src(tmpdb))
    assert r.ok is False
    assert r.value is None
    assert r.error
