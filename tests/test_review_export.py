"""REVIEW-7 报告导出 测试。

覆盖：report dict 组装（KPI/表格/叙述）、HTML 零依赖导出、PDF/Word 导出（若依赖可用）。
"""
import os

from agents.review_agent.export_report import build_report_dict, export_review
from agents.review_agent.parser import parse_text
from agents.review_agent.review import review_document
from agents.review_agent.score import score


def _run_and_score():
    rules = [
        {"rule_id": 1, "name": "履约期限", "category": "合规", "check_type": "presence",
         "severity": "high", "expression": "履约期限|交付期限"},
        {"rule_id": 2, "name": "报销必填", "category": "完整性", "check_type": "required_fields",
         "severity": "medium", "expression": "amount,reason"},
    ]
    # 缺 reason → 第 2 条挂
    doc = parse_text("履约期限：30天\namount: 100", "单据B.txt")
    run = review_document(doc, rules)
    sr = score(run.results)
    return doc, run, sr


def test_build_report_dict_structure():
    doc, run, sr = _run_and_score()
    rep = build_report_dict(run, sr, doc)
    assert rep["name"].startswith("智能审查报告")
    assert rep["generated_at"]
    assert len(rep["kpis"]) == 5                       # 评分/等级/通过/不通过/需人工
    assert rep["kpis"][0]["label"] == "合规评分"
    assert rep["tables"][0]["title"] == "逐条审查结果"
    cols = rep["tables"][0]["columns"]
    assert "结论" in cols and "严重度" in cols
    assert len(rep["tables"][0]["rows"]) == 2
    # 失败项进叙述
    assert "不通过项摘要" in rep["narrative"]
    assert "60" in rep["narrative"] or "评分" in rep["narrative"]


def test_export_html_zero_dep(tmp_path):
    doc, run, sr = _run_and_score()
    out = str(tmp_path / "r.html")
    path = export_review(run, sr, fmt="html", path=out, doc=doc)
    assert os.path.exists(path)
    html = open(path, encoding="utf-8").read()
    assert "<html" in html and "逐条审查结果" in html
    assert "履约期限" in html


def test_export_pdf_if_available(tmp_path):
    doc, run, sr = _run_and_score()
    out = str(tmp_path / "r.pdf")
    try:
        path = export_review(run, sr, fmt="pdf", path=out, doc=doc)
    except ImportError:
        return  # 本机无 reportlab 则跳过该格式
    assert os.path.exists(path) and os.path.getsize(path) > 0


def test_export_word_if_available(tmp_path):
    doc, run, sr = _run_and_score()
    out = str(tmp_path / "r.docx")
    try:
        path = export_review(run, sr, fmt="word", path=out, doc=doc)
    except ImportError:
        return
    assert os.path.exists(path) and os.path.getsize(path) > 0


def test_export_unknown_format_raises():
    doc, run, sr = _run_and_score()
    try:
        export_review(run, sr, fmt="xyz", path="x.out")
    except ValueError as e:
        assert "不支持" in str(e)
    else:
        raise AssertionError("应拒绝未知格式")
