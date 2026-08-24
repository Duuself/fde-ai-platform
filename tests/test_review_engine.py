"""R5 REVIEW-3 规则引擎测试。

约定：手动把项目根加进 sys.path（项目无 conftest）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.review_agent.parser import parse_text
from agents.review_agent.engine import check_rule, check_all, RuleResult


def _rule(check_type, expression, **kw):
    base = {"rule_id": 1, "name": "测试规则", "category": "合规",
            "check_type": check_type, "severity": "medium", "expression": expression}
    base.update(kw)
    return base


def test_presence_pass():
    doc = parse_text("本合同履约期限为 30 天。")
    r = check_rule(doc, _rule("presence", "履约期限"))
    assert r.passed and r.hit == "履约期限"


def test_presence_fail():
    doc = parse_text("本合同自签字生效。")
    r = check_rule(doc, _rule("presence", "履约期限|交付期限"))
    assert not r.passed and "未找到" in r.reason


def test_presence_clause_prefix_compat():
    # 兼容旧种子 "clause:关键字"
    doc = parse_text("履约期限：自签约起 60 日。")
    r = check_rule(doc, _rule("presence", "clause:履约期限"))
    assert r.passed and r.hit == "履约期限"


def test_regex_pass():
    doc = parse_text("文号：〔2026〕15号")
    r = check_rule(doc, _rule("regex", r"〔\d{4}〕\d+号"))
    assert r.passed and r.hit == "〔2026〕15号"


def test_regex_fail():
    doc = parse_text("没有文号")
    r = check_rule(doc, _rule("regex", r"〔\d{4}〕\d+号"))
    assert not r.passed


def test_regex_invalid_expression_marks_manual():
    doc = parse_text("随便")
    r = check_rule(doc, _rule("regex", "[unclosed"))  # 真正非法的正则
    assert not r.passed and r.manual and "合法正则" in r.reason


def test_required_fields_all_present():
    doc = parse_text("invoice_no：A1\namount：100\napprover：王\nreason：差旅")
    r = check_rule(doc, _rule("required_fields", "invoice_no,amount,approver,reason"))
    assert r.passed


def test_required_fields_missing():
    doc = parse_text("invoice_no：A1\namount：100")
    r = check_rule(doc, _rule("required_fields", "invoice_no,amount,approver,reason"))
    assert not r.passed and "approver" in r.reason and "reason" in r.reason


def test_consistency_equal():
    # 字符串严格比对：两个字段值相等才通过（中文大写 vs 数字需 REVIEW-6 LLM 辅助）
    doc = parse_text("amount_cn：100\namount：100")
    r = check_rule(doc, _rule("consistency", "field:amount"))
    assert r.passed and "amount_cn" in (r.hit or "")


def test_consistency_not_equal():
    doc = parse_text("amount_cn：壹佰\namount：200")
    r = check_rule(doc, _rule("consistency", "field:amount"))
    assert not r.passed and r.hit and "200" in r.hit


def test_consistency_missing_field_marks_manual():
    doc = parse_text("only_one：100")
    r = check_rule(doc, _rule("consistency", "field:amount"))
    assert not r.passed and r.manual


def test_consistency_explicit_keys():
    doc = parse_text("a：1\nb：1")
    r = check_rule(doc, _rule("consistency", "a,b"))
    assert r.passed


def test_unknown_check_type_marks_manual():
    doc = parse_text("x")
    r = check_rule(doc, _rule("unknown_type", "x"))
    assert not r.passed and r.manual


def test_check_all_runs_every_rule():
    doc = parse_text("履约期限：30天\ninvoice_no：A1\namount：100\napprover：王\nreason：差旅")
    rules = [
        _rule("presence", "履约期限", rule_id=1),
        _rule("required_fields", "invoice_no,amount,approver,reason", rule_id=2),
    ]
    results = check_all(doc, rules)
    assert len(results) == 2
    assert all(isinstance(r, RuleResult) for r in results)
    assert all(r.passed for r in results)
