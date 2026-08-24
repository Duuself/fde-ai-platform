"""R4 MON-8 · 历史趋势 单元测试

覆盖：
- 建表兜底 / 落库（ok 与 no_data 两种状态）
- get_history 升序 + limit
- get_trend_chart 返回有效 base64 PNG
- 调度器 × 历史：run_all_now 自动落历史（MON-3 × MON-8 集成）
"""
import os
import sqlite3
import sys
import tempfile
import base64

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.monitor_agent import metric_store
from agents.monitor_agent.compare import compare
from agents.monitor_agent.history_store import (
    ensure_history_table,
    record_evaluation,
    get_history,
    get_trend_chart,
    HistoryRecorder,
)
from agents.monitor_agent.scheduler import MonitorScheduler
from core.datasource import DataSource


@pytest.fixture
def tmpdb():
    d = tempfile.mkdtemp()
    db = os.path.join(d, "mon.db")
    c = sqlite3.connect(db)
    c.executescript(
        """
        CREATE TABLE metrics (
            metric_id INTEGER PRIMARY KEY, name TEXT, sql_logic TEXT,
            threshold REAL, compare_type TEXT, freq TEXT, enabled INTEGER
        );
        CREATE TABLE metric_history (
            history_id INTEGER PRIMARY KEY, metric_id INTEGER, value REAL, ts TEXT,
            triggered INTEGER, compare_type TEXT, threshold REAL, status TEXT,
            FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
        );
        """
    )
    # 满足 metric_history 对 metrics 的外键：预置 metric_id=1
    c.execute(
        "INSERT INTO metrics (metric_id, name, sql_logic, threshold, compare_type, freq, enabled) "
        "VALUES (1,'m','SELECT 1',0,'lte','daily',1)"
    )
    c.commit()
    c.close()
    yield db


def test_ensure_idempotent(tmpdb):
    ensure_history_table(tmpdb)
    ensure_history_table(tmpdb)  # 再跑一次不应报错（IF NOT EXISTS）


def test_record_ok_status(tmpdb):
    res = compare(200.0, 150.0, "lte")  # 200>150 → triggered
    hid = record_evaluation(1, res, db_path=tmpdb)
    assert hid >= 1
    rows = get_history(1, db_path=tmpdb)
    assert len(rows) == 1
    r = rows[0]
    assert r["value"] == 200.0
    assert r["status"] == "ok"
    assert r["triggered"] == 1


def test_record_no_data_status(tmpdb):
    res = compare(None, 150.0, "lte")  # 无数据 → actual None, triggered False
    record_evaluation(1, res, db_path=tmpdb)
    rows = get_history(1, db_path=tmpdb)
    assert len(rows) == 1
    r = rows[0]
    assert r["value"] is None           # SQL NULL 读回为 None
    assert r["status"] == "no_data"
    assert r["triggered"] == 0          # 不误记超标


def test_order_and_limit(tmpdb):
    for v in (10.0, 20.0, 30.0):
        record_evaluation(1, compare(v, 100.0, "lte"), db_path=tmpdb)
    all_rows = get_history(1, db_path=tmpdb)
    assert [r["value"] for r in all_rows] == [10.0, 20.0, 30.0]  # 升序
    limited = get_history(1, limit=2, db_path=tmpdb)
    assert [r["value"] for r in limited] == [10.0, 20.0]         # 最早 2 条


def test_trend_chart_returns_base64(tmpdb):
    for v in (10.0, 20.0, 30.0):
        record_evaluation(1, compare(v, 100.0, "lte"), db_path=tmpdb)
    b64 = get_trend_chart(1, title="演示趋势", db_path=tmpdb)
    assert isinstance(b64, str) and len(b64) > 50
    # 能解码为字节（matplotlib PNG）
    raw = base64.b64decode(b64)
    assert raw[:4] == b"\x89PNG"        # PNG 魔数


def test_trend_chart_empty(tmpdb):
    assert get_trend_chart(999, db_path=tmpdb) == ""


def test_scheduler_autorecords_history(tmpdb):
    """MON-3 × MON-8：调度器 run_all_now 应自动落历史（内置监听者）。"""
    metric_store.add_metric("均值", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    c = sqlite3.connect(tmpdb)
    c.execute("CREATE TABLE tm (v REAL)")
    c.executemany("INSERT INTO tm VALUES (?)", [(100.0,), (200.0,), (300.0,)])
    c.commit()
    c.close()

    sched = MonitorScheduler(db_path=tmpdb, source=DataSource(tmpdb))
    assert isinstance(sched._history, HistoryRecorder)
    sched.run_all_now()

    # 历史应包含两个被求值指标（fixture 的 metric_id=1 + 本次 add_metric 的 metric_id=2）
    hist = get_history(1, db_path=tmpdb) + get_history(2, db_path=tmpdb)
    assert len(hist) == 2
    assert any(r["value"] == 200.0 for r in hist)   # 均值指标落库值=200
    assert all(r["status"] == "ok" for r in hist)
