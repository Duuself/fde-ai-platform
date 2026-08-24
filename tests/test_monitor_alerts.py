"""R4 MON-5 告警触发测试 —— 含 alert_log 表的临时库隔离。"""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.monitor_agent.alerts import (
    write_alert,
    resolve_alert,
    list_alerts,
    AlertManager,
    NotificationCenter,
)
from agents.monitor_agent.compare import CompareResult
from agents.monitor_agent import metric_store

SCHEMA = """
CREATE TABLE metrics (
    metric_id INTEGER PRIMARY KEY,
    name TEXT, sql_logic TEXT, threshold REAL,
    compare_type TEXT, freq TEXT, enabled INTEGER
);
CREATE TABLE tm (v REAL, label TEXT);
CREATE TABLE alert_log (
    alert_id INTEGER PRIMARY KEY,
    metric_id INTEGER, actual_value REAL,
    triggered_at TEXT, status TEXT, message TEXT
);
"""


@pytest.fixture
def tmpdb(tmp_path):
    p = tmp_path / "a.db"
    conn = sqlite3.connect(p)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO tm VALUES (100.0,'a'),(200.0,'b'),(300.0,'c')")
    conn.commit()
    conn.close()
    return str(p)


def _res(value, triggered=True, direction="above"):
    return CompareResult(triggered=triggered, direction=direction, actual=value,
                          threshold=1.0, compare_type="lte", reason="")


def test_write_alert(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    aid = write_alert(mid, _res(0.18), db_path=tmpdb)
    rows = list_alerts(db_path=tmpdb)
    assert len(rows) == 1
    assert rows[0]["alert_id"] == aid and rows[0]["status"] == "active"
    assert rows[0]["metric_id"] == mid and rows[0]["actual_value"] == 0.18


def test_resolve_alert(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    aid = write_alert(mid, _res(0.18), db_path=tmpdb)
    assert resolve_alert(aid, db_path=tmpdb) is True
    rows = list_alerts(db_path=tmpdb, status="resolved")
    assert len(rows) == 1 and rows[0]["status"] == "resolved"


def test_list_alerts_filter(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    aid = write_alert(mid, _res(0.18), db_path=tmpdb)
    resolve_alert(aid, db_path=tmpdb)
    assert len(list_alerts(db_path=tmpdb, status="active")) == 0
    assert len(list_alerts(db_path=tmpdb, status="resolved")) == 1


def test_manager_first_trigger_writes(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    am = AlertManager(db_path=tmpdb)
    am.handle(mid, _res(0.18))          # 首次超标
    am.handle(mid, _res(0.20))          # 持续超标：应去重，不记新条
    rows = list_alerts(db_path=tmpdb)
    assert len(rows) == 1
    assert mid in am._active


def test_manager_recover_resolves(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    am = AlertManager(db_path=tmpdb)
    am.handle(mid, _res(0.18))          # 触发
    am.handle(mid, _res(0.03, triggered=False, direction="below"))  # 恢复达标
    rows = list_alerts(db_path=tmpdb, status="resolved")
    assert len(rows) == 1
    assert mid not in am._active


def test_manager_notify_called(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    nc = NotificationCenter()
    am = AlertManager(db_path=tmpdb, notify=nc)
    am.handle(mid, _res(0.18))
    assert len(nc.items) == 1
    assert nc.items[0]["metric_id"] == mid


def test_manager_no_data_no_alert(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    am = AlertManager(db_path=tmpdb)
    # 无数据：triggered=False 且 direction=None → 不应记告警
    am.handle(mid, CompareResult(triggered=False, direction=None, actual=None,
                                 threshold=0.05, compare_type="lte", reason="no_data"))
    assert len(list_alerts(db_path=tmpdb)) == 0
    assert mid not in am._active


def test_manager_retrigger_after_recover(tmpdb):
    mid = metric_store.add_metric("退款率", "SELECT 1", 0.05, "lte", "daily", 1, db_path=tmpdb)
    am = AlertManager(db_path=tmpdb)
    am.handle(mid, _res(0.18))                                       # 触发 #1
    am.handle(mid, _res(0.03, triggered=False, direction="below"))  # 恢复
    am.handle(mid, _res(0.22))                                       # 再次触发 #2
    rows = list_alerts(db_path=tmpdb)
    assert len(rows) == 2
    assert {r["status"] for r in rows} == {"resolved", "active"}
