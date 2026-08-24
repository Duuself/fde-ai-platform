"""REVIEW-6 LLM 辅助审查 测试。

离线确定性：用 fake llm_fn 注入，验证 manual→passed/failed 升级、解析不出则保留 manual；
并验证 review_document_with_llm / make_llm_fn 不崩（mock 模式走真实 chat 降级）。
"""
from agents.review_agent.llm_review import (
    assist_manual,
    make_llm_fn,
    review_document_with_llm,
)
from agents.review_agent.parser import parse_text
from agents.review_agent.review import review_document


def _manual_run() -> tuple:
    """构造一个含 1 条 manual（一致性字段缺失）的 ReviewRun。"""
    rules = [
        {"rule_id": 1, "name": "金额一致", "category": "合规", "check_type": "consistency",
         "severity": "high", "expression": "field:不存在字段"},
    ]
    doc = parse_text("履约期限：30天\namount: 100", "单据.txt")
    run = review_document(doc, rules)
    assert run.manual == 1
    return doc, run


def test_make_llm_fn_returns_callable():
    fn = make_llm_fn("r1")
    assert callable(fn)
    out = fn("测试 prompt")
    assert isinstance(out, str) and len(out) > 0  # mock 或真实均返回文本


def test_review_document_with_llm_returns_run():
    doc, _ = _manual_run()
    rules = [
        {"rule_id": 1, "name": "金额一致", "category": "合规", "check_type": "consistency",
         "severity": "high", "expression": "field:不存在字段"},
    ]
    run = review_document_with_llm(doc, rules, model="r1")
    assert run.rules_total == 1  # 不崩，返回结构化结果


def test_assist_manual_resolves_to_pass():
    doc, run = _manual_run()
    fn = lambda p: "通过，条款齐全"
    new = assist_manual(doc, run, llm_fn=fn)
    assert new.manual == 0
    assert new.passed == 1
    assert new.failed == 0
    assert new.results[0].manual is False
    assert "LLM 辅助判定" in new.results[0].reason


def test_assist_manual_resolves_to_fail():
    doc, run = _manual_run()
    fn = lambda p: "不通过，缺少必要条款"
    new = assist_manual(doc, run, llm_fn=fn)
    assert new.manual == 0
    assert new.failed == 1
    assert new.results[0].passed is False


def test_assist_manual_keeps_manual_when_unparseable():
    doc, run = _manual_run()
    fn = lambda p: "抱歉，我无法判断"
    new = assist_manual(doc, run, llm_fn=fn)
    assert new.manual == 1  # 解析不出 → 保留 manual 原状
    assert new.results[0].manual is True


def test_assist_manual_no_manual_items_passthrough():
    """全自动通过的 run，assist 后计数不变。"""
    rules = [
        {"rule_id": 1, "name": "履约期限", "category": "合规", "check_type": "presence",
         "severity": "high", "expression": "履约期限"},
    ]
    doc = parse_text("履约期限：30天", "c.txt")
    run = review_document(doc, rules)
    assert run.manual == 0
    new = assist_manual(doc, run, llm_fn=lambda p: "通过")
    assert new.passed == 1 and new.manual == 0
