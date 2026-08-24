"""R4 MON-4 阈值比对测试 —— 纯函数 + evaluate_metric 组合。"""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.datasource import DataSource
from agents.monitor_agent.compare import compare, evaluate_metric, CompareResult
from agents.monitor_agent import metric_store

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
    p = tmp_path / "c.db"
    conn = sqlite3.connect(p)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO tm VALUES (100.0,'a'),(200.0,'b'),(300.0,'c')")
    conn.commit()
    conn.close()
    return str(p)


def test_gte_above_triggers():
    r = compare(600.0, 500.0, "gte")
    assert r.triggered is False and r.direction == "above"


def test_gte_below_triggers():
    r = compare(400.0, 500.0, "gte")
    assert r.triggered is True and r.direction == "below"


def test_lte_below_ok():
    r = compare(30.0, 50.0, "lte")
    assert r.triggered is False and r.direction == "below"


def test_lte_above_triggers():
    r = compare(80.0, 50.0, "lte")
    assert r.triggered is True and r.direction == "above"


def test_eq_match():
    r = compare(0.05, 0.05, "eq")
    assert r.triggered is False and r.direction == "equal"


def test_eq_mismatch_triggers():
    r = compare(0.18, 0.05, "eq")
    assert r.triggered is True and r.direction == "not_equal"


def test_none_actual_no_trigger():
    r = compare(None, 50.0, "lte")
    assert r.triggered is False and r.direction is None and "no_data" in r.reason


def test_invalid_compare_type():
    with pytest.raises(ValueError):
        compare(1.0, 1.0, "gt")


def test_evaluate_metric_integration(tmpdb):
    # 退款率型指标：实际 0.18 超 0.05（lte）→ 触发
    mid = metric_store.add_metric(
        "退款率", "SELECT AVG(v)/100 FROM tm", 0.05, "lte", "daily", 1, db_path=tmpdb
    )
    r = evaluate_metric(mid, db_path=tmpdb, source=DataSource(tmpdb))
    assert isinstance(r, CompareResult)
    assert r.triggered is True and r.direction == "above"


def test_evaluate_metric_no_data(tmpdb):
    # 指向空结果 → 不触发，reason 含 no_data
    mid = metric_store.add_metric(
        "空指标", "SELECT SUM(v) FROM tm WHERE label='nope'", 1.0, "gte", "daily", 1, db_path=tmpdb
    )
    r = evaluate_metric(mid, db_path=tmpdb, source=DataSource(tmpdb))
    assert r.triggered is False and "no_data" in r.reason


def test_evaluate_metric_missing(tmpdb):
    r = evaluate_metric(999, db_path=tmpdb)
    assert r.triggered is False and "不存在" in r.reason
