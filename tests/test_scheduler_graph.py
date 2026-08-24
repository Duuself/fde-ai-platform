"""REVIEW-收尾 · 调度器主循环 LangGraph 化测试。

验证：把 _run_once 的编排迁到 pipeline_graph 后，行为与旧实现完全等价——
- 求值后 latest / last_run 更新
- 历史强制落库（MON-8）
- 超标且挂了 linker → 自动联动审查并落库；不超标 → 不联动；且不重复落历史
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from agents.monitor_agent import metric_store
from agents.monitor_agent.scheduler import MonitorScheduler
from agents.monitor_agent.history_store import get_history
from agents.monitor_agent.linkage import (
    ReviewLinker,
    set_map,
    list_links,
    _ensure,
)
from agents.review_agent import rule_store


class FakeSource:
    """返回固定值 100 的只读数据源（离线测试用）。"""

    def query(self, sql: str):
        return [{"v": 100.0}]


def _ensure_tables(db: str) -> None:
    conn = sqlite3.connect(db)
    _ensure(conn)
    conn.commit()
    conn.close()


def _seed_review_rules(db: str) -> None:
    rule_store.add_rule("履约期限", "合规", "presence", "履约期限|交付期限", "high", db_path=db)
    rule_store.add_rule("公文编号", "格式", "regex", r"〔\d{4}〕\d+号", "medium", db_path=db)
    rule_store.add_rule(
        "必填字段", "完整性", "required_fields", "invoice_no,amount,approver,reason",
        "medium", db_path=db,
    )


def _sample_doc(tmp_path: Path) -> str:
    p = tmp_path / "doc.txt"
    p.write_text(
        "合同编号：〔2026〕1号\n履约期限：30日内\n"
        "invoice_no: INV-001\namount: 100000\napprover: 张三\nreason: 采购\n",
        encoding="utf-8",
    )
    return str(p)


@pytest.fixture
def setup(tmp_path):
    db = str(tmp_path / "m.db")
    _ensure_tables(db)
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    # 退款率：实际 100，阈值 999（gte：100<999 → 不达标 → triggered）
    metric_store.add_metric("退款率", "SELECT 1", 999.0, "gte", "daily", 1, db_path=db)
    set_map(1, doc, db_path=db)
    return db, doc


def test_pipeline_records_history_and_links_when_triggered(setup):
    db, doc = setup
    linker = ReviewLinker(db_path=db)
    sched = MonitorScheduler(db_path=db, source=FakeSource())
    sched.set_review_linker(linker)
    results = sched.run_all_now()
    assert len(results) == 1
    res = results[0]
    assert res is not None and res.triggered is True

    # latest / last_run 已更新
    snap = sched.snapshot()
    assert 1 in snap and snap[1].triggered is True

    # 历史强制落库（MON-8）
    hist = get_history(1, limit=10, db_path=db)
    assert len(hist) == 1 and hist[0]["triggered"] == 1

    # 超标 + 挂了 linker → 联动审查落库（R5）
    links = list_links(db_path=db)
    assert len(links) == 1
    assert links[0]["score"] is not None


def test_pipeline_no_link_when_not_triggered(tmp_path):
    db = str(tmp_path / "m.db")
    _ensure_tables(db)
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    # 高门槛：实际 100，阈值 50（gte：100>=50 → 达标 → 不触发）
    metric_store.add_metric("高门槛", "SELECT 1", 50.0, "gte", "daily", 1, db_path=db)
    set_map(1, doc, db_path=db)
    linker = ReviewLinker(db_path=db)
    sched = MonitorScheduler(db_path=db, source=FakeSource())
    sched.set_review_linker(linker)
    sched.run_all_now()

    # 历史仍落（达标也落趋势）
    assert len(get_history(1, limit=10, db_path=db)) == 1
    # 不超标 → 不联动
    assert len(list_links(db_path=db)) == 0


def test_pipeline_history_not_duplicated(setup):
    db, _ = setup
    sched = MonitorScheduler(db_path=db, source=FakeSource())
    sched.run_all_now()
    sched.run_all_now()
    # 每次求值只落一条历史，不重复
    assert len(get_history(1, limit=10, db_path=db)) == 2
