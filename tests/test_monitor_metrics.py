"""R4 MON-1 指标配置 CRUD 测试（纯逻辑，用临时库隔离，不污染 business.db）"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from agents.monitor_agent import metric_store

# 仅建 metrics 表（无外键约束），避免拖入整库
METRICS_DDL = """
CREATE TABLE metrics (
    metric_id    INTEGER PRIMARY KEY,
    name         TEXT,
    sql_logic    TEXT,
    threshold    REAL,
    compare_type TEXT,
    freq         TEXT,
    enabled      INTEGER
);
"""


@pytest.fixture
def tmp_db(tmp_path):
    db = tmp_path / "test_metrics.db"
    conn = sqlite3.connect(db)
    conn.execute(METRICS_DDL)
    conn.commit()
    conn.close()
    return str(db)


def test_add_and_list(tmp_db):
    mid = metric_store.add_metric("日销售额", "SELECT 1", 50000, "gte", "daily", db_path=tmp_db)
    assert mid == 1
    rows = metric_store.list_metrics(db_path=tmp_db)
    assert len(rows) == 1
    assert rows[0]["name"] == "日销售额"
    assert rows[0]["threshold"] == 50000
    assert rows[0]["enabled"] == 1


def test_get(tmp_db):
    mid = metric_store.add_metric("退款率", "SELECT 0.01", 0.05, "lte", "daily", db_path=tmp_db)
    m = metric_store.get_metric(mid, db_path=tmp_db)
    assert m["compare_type"] == "lte"
    assert m["threshold"] == 0.05
    assert metric_store.get_metric(999, db_path=tmp_db) is None


def test_update(tmp_db):
    mid = metric_store.add_metric("A", "SELECT 1", 10, "gte", "daily", db_path=tmp_db)
    assert metric_store.update_metric(mid, db_path=tmp_db, threshold=20, freq="hourly") is True
    m = metric_store.get_metric(mid, db_path=tmp_db)
    assert m["threshold"] == 20
    assert m["freq"] == "hourly"


def test_update_rejects_bad_field(tmp_db):
    mid = metric_store.add_metric("A", "SELECT 1", 10, "gte", "daily", db_path=tmp_db)
    with pytest.raises(ValueError):
        metric_store.update_metric(mid, db_path=tmp_db, not_a_field=1)


def test_update_rejects_bad_enum(tmp_db):
    mid = metric_store.add_metric("A", "SELECT 1", 10, "gte", "daily", db_path=tmp_db)
    with pytest.raises(ValueError):
        metric_store.update_metric(mid, db_path=tmp_db, compare_type="between")
    with pytest.raises(ValueError):
        metric_store.update_metric(mid, db_path=tmp_db, freq="weekly")


def test_add_rejects_bad_enum(tmp_db):
    with pytest.raises(ValueError):
        metric_store.add_metric("A", "SELECT 1", 10, "between", "daily", db_path=tmp_db)
    with pytest.raises(ValueError):
        metric_store.add_metric("A", "SELECT 1", 10, "gte", "weekly", db_path=tmp_db)


def test_set_enabled(tmp_db):
    mid = metric_store.add_metric("A", "SELECT 1", 10, "gte", "daily", db_path=tmp_db)
    assert metric_store.set_enabled(mid, 0, db_path=tmp_db) is True
    assert metric_store.get_metric(mid, db_path=tmp_db)["enabled"] == 0


def test_delete(tmp_db):
    mid = metric_store.add_metric("A", "SELECT 1", 10, "gte", "daily", db_path=tmp_db)
    assert metric_store.delete_metric(mid, db_path=tmp_db) is True
    assert metric_store.get_metric(mid, db_path=tmp_db) is None
    assert metric_store.delete_metric(999, db_path=tmp_db) is False
