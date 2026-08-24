"""RAG-2 文档解析 —— 把 PDF / Word / 纯文本 抽成纯文本。

设计：按文件后缀分发；重型依赖（pdfplumber / python-docx）**懒加载**，
没装时不会拖累整个包。纯文本（.txt/.md）零依赖，立即可用。
"""
from __future__ import annotations

from pathlib import Path

SUPPORTED = {".txt", ".md", ".text", ".pdf", ".docx", ".doc"}


def extract_text(path: str) -> str:
    """读取文件并抽出纯文本。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在：{path}")
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(
            f"不支持的文件类型 {suffix!r}，仅支持 {sorted(SUPPORTED)}"
        )
    if suffix in (".txt", ".md", ".text"):
        return _read_plain(p)
    if suffix == ".pdf":
        return _read_pdf(p)
    if suffix in (".docx", ".doc"):
        return _read_docx(p)
    raise ValueError(f"未实现的后缀：{suffix}")


def _read_plain(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="ignore")


def _read_pdf(p: Path) -> str:
    import pdfplumber

    parts = []
    with pdfplumber.open(str(p)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return "\n".join(parts)


def _read_docx(p: Path) -> str:
    from docx import Document

    doc = Document(str(p))
    return "\n".join(par.text for par in doc.paragraphs if par.text)
