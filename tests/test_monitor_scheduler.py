"""R4 MON-3 定时调度测试 —— 用临时库隔离 + 真实库行为复现。"""
import os
import sqlite3
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.datasource import DataSource
from agents.monitor_agent.scheduler import MonitorScheduler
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
    p = tmp_path / "s.db"
    conn = sqlite3.connect(p)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO tm VALUES (100.0,'a'),(200.0,'b'),(300.0,'c')")
    conn.commit()
    conn.close()
    return str(p)


def test_init_not_running(tmpdb):
    s = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    assert s.is_running is False


def test_run_all_now_skips_disabled(tmpdb):
    metric_store.add_metric("A", "SELECT AVG(v) FROM tm", 0.0, "gte", "daily", 1, db_path=tmpdb)
    metric_store.add_metric("B", "SELECT AVG(v) FROM tm", 0.0, "gte", "daily", 0, db_path=tmpdb)
    s = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    results = s.run_all_now()
    assert len(results) == 1                      # 只跑了启用那条
    assert len(s.snapshot()) == 1
    assert 1 in s.snapshot()


def test_run_all_now_populates_latest(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 150.0, "gte", "daily", 1, db_path=tmpdb)
    s = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    s.run_all_now()
    snap = s.snapshot()
    assert 1 in snap and snap[1].actual == 200.0


def test_on_evaluate_callback(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 150.0, "gte", "daily", 1, db_path=tmpdb)
    seen = []
    s = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    s.on_evaluate = lambda mid, res: seen.append((mid, res))
    s.run_all_now()
    assert len(seen) == 1 and seen[0][0] == 1 and seen[0][1].actual == 200.0


def test_start_stop_thread(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 0.0, "gte", "daily", 1, db_path=tmpdb)
    s = MonitorScheduler(
        db_path=tmpdb, source=DataSource(tmpdb),
        tick=0.2, freq_intervals={"daily": 1, "hourly": 1, "realtime": 1},
    )
    s.start()
    assert s.is_running is True
    time.sleep(0.6)                  # 让循环至少跑一轮
    assert s.is_running is True
    s.stop()
    assert s.is_running is False


def test_loop_fires_callback(tmpdb):
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 0.0, "gte", "daily", 1, db_path=tmpdb)
    hits = []
    s = MonitorScheduler(
        db_path=tmpdb, source=DataSource(tmpdb),
        tick=0.2, freq_intervals={"daily": 1, "hourly": 1, "realtime": 1},
    )
    s.on_evaluate = lambda mid, res: hits.append(mid)
    s.start()
    time.sleep(0.6)
    s.stop()
    assert len(hits) >= 1            # 后台循环确实执行了求值


def test_real_db_behavior():
    # 真实 business.db（只读求值）：与手动 compute_metric 结果一致
    s = MonitorScheduler()
    s.run_all_now()
    snap = s.snapshot()
    # 3 条样例指标都应有结果
    assert 1 in snap and 2 in snap and 3 in snap
    # #1 日销售额当天无订单 → 无数据不误报
    assert snap[1].triggered is False and snap[1].direction is None
    # #3 退款率 0.18 > 0.05(lte) → 触发
    assert snap[3].triggered is True and snap[3].direction == "above"
