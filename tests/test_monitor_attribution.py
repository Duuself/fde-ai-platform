"""MON-7 归因分析测试。"""
import os
import sqlite3
import tempfile
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest

from agents.monitor_agent import metric_store
from agents.monitor_agent.attribution import analyze, build_prompt, AttributionListener
from core.datasource import DataSource

SCHEMA = """
CREATE TABLE metrics (
    metric_id INTEGER PRIMARY KEY, name TEXT, sql_logic TEXT,
    threshold REAL, compare_type TEXT, freq TEXT, enabled INTEGER
);
CREATE TABLE metric_history (
    history_id INTEGER PRIMARY KEY, metric_id INTEGER, value REAL, ts TEXT,
    triggered INTEGER, compare_type TEXT, threshold REAL, status TEXT
);
CREATE TABLE tm (v REAL);
"""


@pytest.fixture
def tmpdb():
    d = tempfile.mkdtemp()
    db = os.path.join(d, "attr.db")
    c = sqlite3.connect(db)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO tm VALUES (100.0),(200.0),(300.0)")
    c.commit()
    c.close()
    yield db


def test_ok_metric_no_llm_call(tmpdb):
    metric_store.add_metric("达标", "SELECT AVG(v) FROM tm", 250.0, "lte", "daily", 1, db_path=tmpdb)
    out = analyze(1, db_path=tmpdb, source=DataSource(tmpdb), llm_fn=lambda *a, **k: "不应被调用")
    assert out["analyzed"] is False
    assert out["status"] == "ok"
    assert out["text"] == ""


def test_no_data_metric_template(tmpdb):
    metric_store.add_metric("空", "SELECT AVG(v) FROM tm WHERE 1=0", 150.0, "lte", "daily", 1, db_path=tmpdb)
    out = analyze(1, db_path=tmpdb, source=DataSource(tmpdb), llm_fn=lambda *a, **k: "不应被调用")
    assert out["analyzed"] is False
    assert out["status"] == "no_data"
    assert "无数据" in out["text"]


def test_triggered_metric_calls_llm(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    captured = {}
    def fake_llm(prompt, system=None, model="v3"):
        captured["prompt"] = prompt
        return "疑似数据源异常导致均值偏高"
    out = analyze(1, db_path=tmpdb, source=DataSource(tmpdb), llm_fn=fake_llm)
    assert out["analyzed"] is True
    assert out["status"] == "triggered"
    assert out["text"] == "疑似数据源异常导致均值偏高"
    assert "指标名称：超" in captured["prompt"]
    assert "阈值：150.0" in captured["prompt"]


def test_llm_failure_is_swallowed(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    def boom(prompt, system=None, model="v3"):
        raise RuntimeError("DeepSeek 限流 429")
    out = analyze(1, db_path=tmpdb, source=DataSource(tmpdb), llm_fn=boom)
    assert out["analyzed"] is False
    assert out["status"] == "error"
    assert "429" in out["error"]
    assert out["text"] == ""   # 不抛出，主流程安全


def test_build_prompt_contains_history(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    from agents.monitor_agent.history_store import record_evaluation
    from agents.monitor_agent.compare import evaluate_metric
    rec = evaluate_metric(1, db_path=tmpdb, source=DataSource(tmpdb))
    record_evaluation(1, rec, db_path=tmpdb)
    p = build_prompt({"name": "超", "sql_logic": "SELECT 1"}, rec, [{"ts": "t", "value": 200.0, "triggered": 1}])
    assert "最近取值历史" in p
    assert "200.0" in p


def test_listener_only_on_triggered(tmpdb):
    metric_store.add_metric("超", "SELECT AVG(v) FROM tm", 150.0, "lte", "daily", 1, db_path=tmpdb)
    seen = {}
    listener = AttributionListener(db_path=tmpdb, source=DataSource(tmpdb), on_result=lambda mid, txt: seen.setdefault(mid, txt))
    # 用注入方式让 handle 走 analyze；这里直接验证：超标才回调
    from agents.monitor_agent.compare import evaluate_metric
    res = evaluate_metric(1, db_path=tmpdb, source=DataSource(tmpdb))
    # 用假 llm 让 analyze 产出文本
    import agents.monitor_agent.attribution as A
    orig = A._default_chat
    A._default_chat = lambda *a, **k: "归因文本"
    try:
        listener.handle(1, res)
    finally:
        A._default_chat = orig
    assert 1 in seen and seen[1] == "归因文本"
