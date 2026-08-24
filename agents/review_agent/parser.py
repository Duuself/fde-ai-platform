"""R5 REVIEW-2 · 文件解析 —— 上传合同/公文/单据 -> 结构化文档。

设计理由：
- R5 的审查对象就是「上传的文件」（设计文档 3.4.4 早已定性，不是数据库记录）。
- 输出统一为 ParsedDoc { raw_text, fields, source_name, warnings }：
  - raw_text：全文，给 presence / regex 规则用；
  - fields：从 "key:value" / "key：value" 行抽取的字段，给 required_fields / consistency 用。
- 纯文本(txt/md)原生支持；pdf/docx 优先走可选依赖，缺失则**降级**不崩溃
  （pdf 退化为尽力解码，docx 无依赖时返回空文并告警，等装了 python-docx 再吃）。
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# 抽取形如 "申请人：张三" / "amount: 100" 的行作为结构化字段
FIELD_RE = re.compile(r"^\s*([^:：\n]{1,40})\s*[:：]\s*(.+?)\s*$")


@dataclass
class ParsedDoc:
    raw_text: str
    fields: Dict[str, str] = field(default_factory=dict)
    source_name: str = ""
    warnings: List[str] = field(default_factory=list)


def _extract_fields(text: str) -> Dict[str, str]:
    """从文本逐行抽取 'key:value' 字段（中文/英文冒号均可）。"""
    fields: Dict[str, str] = {}
    for line in text.splitlines():
        m = FIELD_RE.match(line)
        if m:
            key, val = m.group(1).strip(), m.group(2).strip()
            if key and val:
                fields[key] = val
    return fields


def parse_text(content: str, source_name: str = "") -> ParsedDoc:
    """纯文本/Markdown 统一入口：全文 + 字段抽取。"""
    return ParsedDoc(
        raw_text=content,
        fields=_extract_fields(content),
        source_name=source_name,
    )


def parse_txt(file_bytes: bytes, source_name: str = "") -> ParsedDoc:
    text = file_bytes.decode("utf-8", errors="replace")
    return parse_text(text, source_name)


def parse_markdown(file_bytes: bytes, source_name: str = "") -> ParsedDoc:
    # markdown 与纯文本走同一抽取逻辑（# 标题、粗体等不影响 key:value 行）
    return parse_txt(file_bytes, source_name)


def parse_pdf(file_bytes: bytes, source_name: str = "") -> Optional[ParsedDoc]:
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        return None
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    return parse_text(text, source_name)


def parse_docx(file_bytes: bytes, source_name: str = "") -> Optional[ParsedDoc]:
    try:
        import docx  # type: ignore
    except ImportError:
        return None
    doc = docx.Document(io.BytesIO(file_bytes))
    text = "\n".join(p.text for p in doc.paragraphs)
    return parse_text(text, source_name)


def parse_document(file_bytes: bytes, filename: str) -> ParsedDoc:
    """按扩展名分发；pdf/docx 缺依赖时降级处理，绝不抛异常。"""
    name = (filename or "").lower()
    warnings: List[str] = []
    doc: Optional[ParsedDoc] = None

    if name.endswith(".pdf"):
        doc = parse_pdf(file_bytes, filename)
        if doc is None:
            warnings.append("未安装 pdfplumber，PDF 按二进制尽力解码（文本可能不完整）")
            doc = parse_txt(file_bytes, filename)
    elif name.endswith((".docx", ".doc")):
        doc = parse_docx(file_bytes, filename)
        if doc is None:
            warnings.append("未安装 python-docx，DOC/DOCX 无法解析（请安装后重试）")
            doc = ParsedDoc(raw_text="", source_name=filename)
    else:
        # .txt / .md / 未知 → 一律按纯文本
        doc = parse_txt(file_bytes, filename)

    doc.warnings.extend(warnings)
    return doc
