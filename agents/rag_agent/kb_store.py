"""RAG-1 文档上传管理 · 元数据登记 —— 维护 kb_documents 目录卡。

为什么单独写一个可写连接：
- kb_documents 在 business.db 里，但它是「知识库目录」辅助表，
  不是业务查询表（NL2SQL 把它列入 AUX_TABLES 永不查询）。
- R1 的 datasource 是**只读**的（防危险 SQL），不能用来写；
  这里用独立的**可写** sqlite 连接登记上传记录，两条路径互不干扰。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from core import config


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def add_doc(title: str, kb_type: str, file_path: str, chunk_count: int) -> int:
    """登记一篇上传文档，返回新 doc_id。"""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO kb_documents (title, kb_type, file_path, chunk_count, uploaded_at) "
            "VALUES (?,?,?,?,?)",
            (
                title,
                kb_type,
                file_path,
                chunk_count,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        doc_id = cur.lastrowid
        conn.commit()
        return doc_id
    finally:
        conn.close()


def list_docs(kb_type: str | None = None) -> list:
    """列出已上传文档（按 doc_id 升序）。

    kb_type 省略时列全部文档；传具体类型时只列该知识库的文档
    （支撑 RAG-8 多知识库切换：前端按当前选中 kb_type 过滤展示）。
    """
    conn = _connect()
    try:
        cur = conn.cursor()
        if kb_type is not None:
            cur.execute(
                "SELECT doc_id, title, kb_type, file_path, chunk_count, uploaded_at "
                "FROM kb_documents WHERE kb_type=? ORDER BY doc_id",
                (kb_type,),
            )
        else:
            cur.execute(
                "SELECT doc_id, title, kb_type, file_path, chunk_count, uploaded_at "
                "FROM kb_documents ORDER BY doc_id"
            )
        cols = ["doc_id", "title", "kb_type", "file_path", "chunk_count", "uploaded_at"]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def delete_doc(doc_id: int) -> None:
    """删除一条上传记录（向量库里的片段由 VectorStore.delete_by_source 另行清理）。"""
    conn = _connect()
    try:
        conn.execute("DELETE FROM kb_documents WHERE doc_id=?", (doc_id,))
        conn.commit()
    finally:
        conn.close()
