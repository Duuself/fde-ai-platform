"""R5 REVIEW-2 文件解析测试。

约定（同其他测试）：手动把项目根加进 sys.path（项目无 conftest）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.review_agent.parser import (
    parse_text, parse_document, parse_txt, ParsedDoc,
)


def test_parse_text_extracts_fields():
    text = "申请人：张三\namount: 100\napprover：李四\n正文随便写"
    doc = parse_text(text, "demo.txt")
    assert isinstance(doc, ParsedDoc)
    assert doc.fields["申请人"] == "张三"
    assert doc.fields["amount"] == "100"
    assert doc.fields["approver"] == "李四"
    assert "正文随便写" in doc.raw_text


def test_parse_txt_decodes_bytes():
    doc = parse_txt("key：value\n其他行".encode("utf-8"), "x.txt")
    assert doc.fields["key"] == "value"
    assert doc.source_name == "x.txt"


def test_parse_markdown_same_as_text():
    md = "# 标题\nname：甲\nbody"
    doc = parse_document(md.encode("utf-8"), "a.md")
    assert doc.fields["name"] == "甲"
    assert "标题" in doc.raw_text


def test_unknown_extension_treated_as_text():
    doc = parse_document("foo：bar".encode("utf-8"), "weird.xyz")
    assert doc.fields["foo"] == "bar"


def test_pdf_degrades_without_pdfplumber():
    # pdfplumber 未安装时不应抛异常，应退化并给出 warning
    doc = parse_document(b"%PDF-1.4 binary garbage", "c.pdf")
    assert isinstance(doc, ParsedDoc)
    assert any("pdfplumber" in w for w in doc.warnings)


def test_no_field_lines_yields_empty_fields():
    doc = parse_text("纯文本没有冒号字段\n第二行", "plain.txt")
    assert doc.fields == {}
    assert doc.raw_text
