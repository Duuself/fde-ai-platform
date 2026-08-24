"""MON-6 仪表盘数据聚合层测试。"""
import os
import sqlite3
import tempfile
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest

from agents.monitor_agent import metric_store
from agents.monitor_agent.dashboard import build_dashboard
from agents.monitor_agent.scheduler import MonitorScheduler
from core.datasource import DataSource

SCHEMA = """
CREATE TABLE metrics (
    metric_id INTEGER PRIMARY KEY, name TEXT, sql_logic TEXT,
    threshold REAL, compare_type TEXT, freq TEXT, enabled INTEGER
);
CREATE TABLE metric_history (
    history_id INTEGER PRIMARY KEY, metric_id INTEGER, value REAL, ts TEXT,
    triggered INTEGER, compare_type TEXT, threshold REAL, status TEXT,
    FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
);
CREATE TABLE alert_log (
    alert_id INTEGER PRIMARY KEY, metric_id INTEGER, actual_value REAL,
    triggered_at TEXT, status TEXT, message TEXT
);
CREATE TABLE tm (v REAL);
"""


@pytest.fixture
def tmpdb():
    d = tempfile.mkdtemp()
    db = os.path.join(d, "mon.db")
    c = sqlite3.connect(db)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO tm VALUES (100.0),(200.0),(300.0)")
    c.commit()
    c.close()
    yield db


def test_build_refresh_records_history(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 250.0, "lte", "daily", 1, db_path=tmpdb)
    dash = build_dashboard(db_path=tmpdb, source=DataSource(tmpdb), run_refresh=True)
    assert len(dash["metrics"]) == 1
    card = dash["metrics"][0]
    assert card["value"] == 200.0
    assert card["status"] == "ok"
    assert card["history_count"] == 1
    assert isinstance(card["trend_chart"], str) and card["trend_chart"]


def test_status_mapping_ok_triggered_no_data(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    metric_store.add_metric("空", "SELECT AVG(v) FROM tm WHERE 1=0", 150.0, "lte", "daily", 1, db_path=tmpdb)
    dash = build_dashboard(db_path=tmpdb, source=DataSource(tmpdb), run_refresh=True)
    by = {c["name"]: c for c in dash["metrics"]}
    assert by["超"]["status"] == "triggered"
    assert by["空"]["status"] == "no_data"
    assert by["空"]["value"] is None


def test_alert_summary_counts_active(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    c = sqlite3.connect(tmpdb)
    c.execute("INSERT INTO alert_log (metric_id, actual_value, triggered_at, status, message) "
              "VALUES (1,200.0,'2026-08-17 10:00:00','active','x')")
    c.commit()
    c.close()
    dash = build_dashboard(db_path=tmpdb, source=DataSource(tmpdb))
    assert dash["summary"]["active_alerts"] == 1
    assert any(a["status"] == "active" for a in dash["active_alerts"])


def test_summary_overview_counts(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    metric_store.add_metric("空", "SELECT AVG(v) FROM tm WHERE 1=0", 150.0, "lte", "daily", 0, db_path=tmpdb)
    dash = build_dashboard(db_path=tmpdb, source=DataSource(tmpdb), run_refresh=True)
    s = dash["summary"]
    assert s["total"] == 2
    assert s["enabled"] == 1
    assert s["triggered"] == 1


def test_uses_running_scheduler_snapshot(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    s = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    s.run_all_now()  # 未 start，不会进入后台线程
    dash = build_dashboard(db_path=tmpdb, scheduler=s)
    assert dash["is_running"] is False
    assert dash["metrics"][0]["value"] == 200.0
