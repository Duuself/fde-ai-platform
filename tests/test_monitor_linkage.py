"""R4↔R5 · 监控联动审查测试（离线，零网络/零 Key）。"""
from __future__ import annotations

from agents.monitor_agent import linkage, metric_store
from agents.monitor_agent.compare import CompareResult
from agents.orchestration import run_monitor_review
from agents.review_agent.review import ReviewRun
from agents.review_agent.rule_store import add_rule
from agents.review_agent.score import ScoreResult


def _seed_review_rules(db: str) -> None:
    add_rule("履约期限", "合规", "presence", "履约期限|交付期限", "high", db_path=db)
    add_rule("公文编号", "格式", "regex", r"〔\d{4}〕\d+号", "medium", db_path=db)
    add_rule("必填字段", "完整性", "required_fields", "invoice_no,amount,approver,reason", "medium", db_path=db)


def _sample_doc(tmp_path):
    p = tmp_path / "doc.txt"
    p.write_text("合同\n甲方：A公司\n", encoding="utf-8")
    return str(p)


def test_map_crud(tmp_path):
    db = str(tmp_path / "m.db")
    linkage.set_map(1, "/x/a.txt", db_path=db)
    assert linkage.get_map(1, db_path=db)["doc_path"] == "/x/a.txt"
    assert linkage.list_maps(db_path=db)[0]["metric_id"] == 1
    linkage.delete_map(1, db_path=db)
    assert linkage.get_map(1, db_path=db) is None


def test_write_and_list_links(tmp_path):
    db = str(tmp_path / "m.db")
    sr = ScoreResult(score=80, total_rules=3, auto_rules=3, manual_rules=0,
                     passed=2, failed=1, grade="良好", note="")
    linkage.write_link(None, 1, "/x/a.txt", sr, ReviewRun(), db_path=db)
    links = linkage.list_links(db_path=db)
    assert len(links) == 1
    assert links[0]["score"] == 80 and links[0]["grade"] == "良好"


def test_linker_handle_triggered(tmp_path):
    db = str(tmp_path / "m.db")
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    linkage.set_map(1, doc, db_path=db)
    linker = linkage.ReviewLinker(db_path=db)
    res = CompareResult(triggered=True, direction="above", actual=100.0,
                        threshold=50.0, compare_type="gte", reason="")
    link_id = linker.handle(1, res)
    assert link_id is not None
    links = linkage.list_links(db_path=db)
    assert len(links) == 1
    assert links[0]["metric_id"] == 1
    assert links[0]["failed"] >= 1  # 样例单据多处不合规


def test_linker_handle_not_triggered(tmp_path):
    db = str(tmp_path / "m.db")
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    linkage.set_map(1, doc, db_path=db)
    linker = linkage.ReviewLinker(db_path=db)
    res = CompareResult(triggered=False, direction="below", actual=10.0,
                        threshold=50.0, compare_type="gte", reason="")
    assert linker.handle(1, res) is None
    assert linkage.list_links(db_path=db) == []


class FakeSource:
    def query(self, sql):
        return [{"v": 100.0}]


def test_monitor_review_graph_triggered(tmp_path):
    db = str(tmp_path / "m.db")
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    # threshold 999 gte：实际 100 < 999 → 不达标 → 触发
    metric_store.add_metric("退款率", "SELECT 1", 999.0, "gte", "daily", db_path=db)
    linkage.set_map(1, doc, db_path=db)
    out = run_monitor_review(1, db_path=db, source=FakeSource())
    assert out["outcome"]["ok"] is True
    assert out["outcome"]["triggered"] is True
    assert out["outcome"]["reviewed"] is True
    assert out["outcome"]["score"] is not None


def test_monitor_review_graph_not_triggered(tmp_path):
    db = str(tmp_path / "m.db")
    _seed_review_rules(db)
    doc = _sample_doc(tmp_path)
    # threshold 50 gte：实际 100 >= 50 → 达标 → 不触发
    metric_store.add_metric("高门槛", "SELECT 1", 50.0, "gte", "daily", db_path=db)
    linkage.set_map(1, doc, db_path=db)
    out = run_monitor_review(1, db_path=db, source=FakeSource())
    assert out["outcome"]["triggered"] is False
    assert out["outcome"]["reviewed"] is False
