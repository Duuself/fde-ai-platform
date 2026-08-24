"""REVIEW · LangGraph 编排测试（离线，零网络/零 Key）。"""
from __future__ import annotations

from agents.review_agent import graph, rule_store

COMPLIANT = """合同编号：〔2026〕1号
甲方：A公司
乙方：B公司
履约期限：合同签订后30日内交付
invoice_no: INV-001
amount: 100000
approver: 张三
reason: 采购办公设备
"""

BAD = """合同
甲方：A公司
"""


def _seed_rules(db: str) -> None:
    rule_store.add_rule("合同必备条款-履约期限", "合规", "presence", "履约期限|交付期限", "high", db_path=db)
    rule_store.add_rule("金额一致性", "合规", "consistency", "field:amount", "high", db_path=db)
    rule_store.add_rule("公文编号格式", "格式", "regex", r"〔\d{4}〕\d+号", "medium", db_path=db)
    rule_store.add_rule("报销单必填", "完整性", "required_fields", "invoice_no,amount,approver,reason", "medium", db_path=db)


def test_run_review_compliant(tmp_path):
    db = str(tmp_path / "bus.db")
    _seed_rules(db)
    st = graph.run_review(COMPLIANT.encode("utf-8"), "c.txt", db_path=db)
    assert st.get("error") is None, st.get("error")
    assert st["run"] is not None and st["score"] is not None
    assert st["score"].failed == 0
    assert st["score"].passed >= 3
    assert st["report_html"]
    assert st["score"].score == 100


def test_run_review_bad(tmp_path):
    db = str(tmp_path / "bus.db")
    _seed_rules(db)
    st = graph.run_review(BAD.encode("utf-8"), "b.txt", db_path=db)
    assert st.get("error") is None, st.get("error")
    assert st["score"].failed >= 3
    assert st["score"].score < 100


def test_run_review_with_llm(tmp_path):
    db = str(tmp_path / "bus.db")
    _seed_rules(db)
    llm = lambda p: "通过"  # mock：一律判通过
    st = graph.run_review(COMPLIANT.encode("utf-8"), "c.txt", db_path=db, use_llm=True, llm_fn=llm)
    assert st.get("error") is None, st.get("error")
    assert st["run"] is not None
    assert st["run"].manual == 0  # LLM 升级了所有 manual 项
