"""RAG-2 / RAG-3 / RAG-1(元数据) 单元测试（纯逻辑，不依赖 ChromaDB / 大模型）。

覆盖：纯文本解析、不支持类型报错、切片（重叠/空串/参数校验）、kb_documents 增删查。
pdf/docx 解析需装 pdfplumber / python-docx，待装好后补对应用例。
"""
import os
import sqlite3
import tempfile

import pytest

from agents.rag_agent import chunker, kb_store, parser

FIXTURE = "tests/fixtures/sample_finance_policy.txt"


# ---------------- RAG-2 文档解析 ----------------
def test_extract_plain(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("年假每年5天。", encoding="utf-8")
    assert "年假" in parser.extract_text(str(f))


def test_extract_sample_fixture():
    text = parser.extract_text(FIXTURE)
    assert "报销" in text and "年假" in text


def test_unsupported_type(tmp_path):
    f = tmp_path / "a.xyz"
    f.write_text("x")
    with pytest.raises(ValueError):
        parser.extract_text(str(f))


def test_missing_file():
    with pytest.raises(FileNotFoundError):
        parser.extract_text("no_such_file.txt")


# ---------------- RAG-3 切片 ----------------
def test_chunk_basic():
    text = "甲" * 1200
    chunks = chunker.chunk_text(text, chunk_size=500, overlap=80)
    assert len(chunks) == 3
    assert all(len(c) <= 500 for c in chunks)
    # 重叠保证相邻块有交集（否则长句被切断）
    assert chunks[1].startswith("甲")


def test_chunk_empty():
    assert chunker.chunk_text("   ") == []
    assert chunker.chunk_text("") == []


def test_chunk_invalid_params():
    with pytest.raises(ValueError):
        chunker.chunk_text("abc", chunk_size=100, overlap=200)


def test_chunk_short_text():
    text = "短文本"
    assert chunker.chunk_text(text) == [text]


# ---------------- RAG-1 元数据登记（kb_documents） ----------------
@pytest.fixture
def temp_kb_db(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE kb_documents (
            doc_id INTEGER PRIMARY KEY,
            title TEXT, kb_type TEXT, file_path TEXT,
            chunk_count INTEGER, uploaded_at TEXT)"""
    )
    conn.commit()
    conn.close()
    from core import config

    monkeypatch.setattr(config, "DB_PATH", path)
    yield path
    os.remove(path)


def test_kb_store_crud(temp_kb_db):
    did = kb_store.add_doc("测试制度", "制度", "/data/kb/x.pdf", 10)
    assert did == 1
    docs = kb_store.list_docs()
    assert len(docs) == 1
    assert docs[0]["title"] == "测试制度"
    assert docs[0]["chunk_count"] == 10
    assert docs[0]["kb_type"] == "制度"

    kb_store.delete_doc(did)
    assert kb_store.list_docs() == []
