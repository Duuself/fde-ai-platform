"""REVIEW-4 逐条审查 + REVIEW-5 汇总评分 测试。

覆盖：编排聚合、分类汇总、manual 分离计数、加权评分、边界（空/全 manual）。
"""
import os
import sqlite3
import tempfile

import pytest

from agents.review_agent import review, score
from agents.review_agent.parser import parse_text
from agents.review_agent.review import ReviewRun, review_document, review_file
from agents.review_agent.rule_store import add_rule, delete_rule, list_rules
from agents.review_agent.score import ScoreResult, score, score_run


# ---- 构造规则与文档的辅助 ----

def _ruleset() -> list:
    """合规合同规则集：1 条 presence(high)、1 条 required_fields(medium)。"""
    return [
        {"rule_id": 1, "name": "履约期限", "category": "合规", "check_type": "presence",
         "severity": "high", "expression": "履约期限|交付期限"},
        {"rule_id": 2, "name": "报销必填", "category": "完整性", "check_type": "required_fields",
         "severity": "medium", "expression": "amount,reason"},
    ]


def _good_doc() -> tuple:
    """同时含『履约期限』和『amount/reason』字段 → 全过。"""
    text = "履约期限：30天\namount: 100\nreason: 采购款"
    doc = parse_text(text, "合同A.txt")
    return doc, text


def _bad_doc() -> tuple:
    """含『履约期限』但缺『reason』 → presence 过、required 挂。"""
    text = "履约期限：30天\namount: 100"
    doc = parse_text(text, "单据B.txt")
    return doc, text


# ---- REVIEW-4 逐条审查 ----

def test_review_document_good_all_pass():
    doc, _ = _good_doc()
    run = review_document(doc, _ruleset())
    assert isinstance(run, ReviewRun)
    assert run.rules_total == 2
    assert run.passed == 2
    assert run.failed == 0
    assert run.manual == 0
    assert run.source_name == "合同A.txt"
    assert len(run.results) == 2


def test_review_document_bad_one_fail():
    doc, _ = _bad_doc()
    run = review_document(doc, _ruleset())
    assert run.passed == 1
    assert run.failed == 1
    # 失败的那条应是 required_fields 的 reason 缺失
    failed = [r for r in run.results if not r.passed and not r.manual]
    assert len(failed) == 1
    assert "reason" in failed[0].reason


def test_review_document_category_breakdown():
    doc, _ = _bad_doc()
    run = review_document(doc, _ruleset())
    cats = run.by_category()
    assert cats["合规"]["passed"] == 1
    assert cats["完整性"]["failed"] == 1


def test_review_document_manual_separated():
    """consistency 找不到字段 → manual，不进 failed/passed。"""
    rules = [
        {"rule_id": 3, "name": "金额一致", "category": "合规", "check_type": "consistency",
         "severity": "high", "expression": "field:不存在的关键字"},
    ]
    doc, _ = _good_doc()
    run = review_document(doc, rules)
    assert run.manual == 1
    assert run.passed == 0
    assert run.failed == 0
    assert run.results[0].manual is True


def test_review_file_end_to_end(tmp_path):
    """review_file：临时库塞规则 → 解析文件 → 跑全量。"""
    db = str(tmp_path / "review_test.db")
    # 初始化 audit_rules 表（复用业务库建表逻辑的最小子集）
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE audit_rules (rule_id INTEGER PRIMARY KEY, name TEXT, category TEXT, "
        "check_type TEXT, expression TEXT, severity TEXT)"
    )
    conn.commit()
    conn.close()

    add_rule("履约期限", "合规", "presence", "履约期限|交付期限", "high", db_path=db)
    add_rule("报销必填", "完整性", "required_fields", "amount,reason", "medium", db_path=db)
    assert len(list_rules(db_path=db)) == 2

    doc, text = _bad_doc()
    run = review_file(text.encode("utf-8"), "单据B.txt", db_path=db)
    assert run.rules_total == 2
    assert run.failed == 1

    # 清理临时规则（顺手验 delete 可用）
    for r in list_rules(db_path=db):
        delete_rule(r["rule_id"], db_path=db)


# ---- REVIEW-5 汇总评分 ----

def test_score_all_pass_grade_excellent():
    doc, _ = _good_doc()
    run = review_document(doc, _ruleset())
    sr: ScoreResult = score(run.results)
    assert sr.score == 100
    assert sr.grade == "优秀"
    assert sr.auto_rules == 2
    assert sr.manual_rules == 0


def test_score_weighted_partial_fail():
    """high(3) 过 + medium(2) 挂 → 通过权重 3 / 总权重 5 = 60 → 合格。"""
    doc, _ = _bad_doc()
    run = review_document(doc, _ruleset())
    sr = score(run.results)
    assert sr.score == 60
    assert sr.grade == "合格"
    assert sr.passed == 1 and sr.failed == 1


def test_score_manual_excluded_from_denominator():
    """manual 不计入分母：1 条自动过(high=3) + 1 条 manual → 100 分但标需人工。"""
    rules = [
        {"rule_id": 1, "name": "履约期限", "category": "合规", "check_type": "presence",
         "severity": "high", "expression": "履约期限"},
        {"rule_id": 2, "name": "金额一致", "category": "合规", "check_type": "consistency",
         "severity": "high", "expression": "field:XYZ"},
    ]
    doc, _ = _good_doc()
    run = review_document(doc, rules)
    sr = score(run.results)
    assert sr.manual_rules == 1
    assert sr.auto_rules == 1
    # 自动部分满分 → 等级仍为优秀；manual 项通过 manual_rules + note 单独提示，不拉低自动分
    assert sr.score == 100
    assert sr.grade == "优秀"
    assert "人工" in sr.note


def test_score_empty_rules():
    run = review_document(parse_text("", "空.txt"), [])
    sr = score(run.results)
    assert sr.total_rules == 0
    assert sr.score == 100
    assert sr.grade == "无规则"


def test_score_all_manual():
    rules = [
        {"rule_id": 1, "name": "复杂条款", "category": "合规", "check_type": "consistency",
         "severity": "high", "expression": "field:无此字段"},
    ]
    doc, _ = _good_doc()
    run = review_document(doc, rules)
    sr = score(run.results)
    assert sr.auto_rules == 0
    assert sr.manual_rules == 1
    assert sr.grade == "需人工复核"


def test_score_run_convenience():
    doc, _ = _good_doc()
    run = review_document(doc, _ruleset())
    sr = score_run(run)
    assert isinstance(sr, ScoreResult)
    assert sr.score == 100
