"""RAG-1 上传落盘 + RAG-4 向量化 + RAG-5 入库 —— 一条龙。

ingest_document(path, kb_type, title=None)：
  1. 把源文件落盘到 data/kb/<kb_type>/（RAG-1 上传）
  2. 解析纯文本（RAG-2）
  3. 切片（RAG-3）
  4. embedding + 写入 ChromaDB（RAG-4/5，按 kb_type 分 collection 隔离）
  5. 登记 kb_documents 元数据
返回切片数（chunk_count）。

⚠️ 运行时依赖 ChromaDB（core.vectorstore 懒加载），首次需装好依赖并下载 bge 模型。
"""
from __future__ import annotations

import shutil
from pathlib import Path

from core.config import DATA_DIR
from core.vectorstore import VectorStore

from . import chunker, kb_store, parser

KB_DIR = DATA_DIR / "kb"


def ingest_document(
    path: str,
    kb_type: str,
    title: str | None = None,
    chunk_size: int = 500,
    overlap: int = 80,
) -> int:
    """把一份文档解析、切片、向量化并入库；返回切片数。"""
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"源文件不存在：{path}")

    # 1) 落盘（按知识库类型分目录）
    dest_dir = KB_DIR / kb_type
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    title = title or src.stem

    # 2) 解析 + 3) 切片
    text = parser.extract_text(str(dest))
    chunks = chunker.chunk_text(text, chunk_size=chunk_size, overlap=overlap)
    if not chunks:
        raise ValueError("解析后无有效文本，无法入库（文件可能为空或解析失败）")

    # 4) 向量化 + 入库（按 kb_type 隔离成独立 collection）
    vs = VectorStore(kb_type)
    metas = [
        {"source": dest.name, "title": title, "kb_type": kb_type, "chunk_index": i}
        for i in range(len(chunks))
    ]
    ids = [f"{kb_type}_{dest.stem}_{i}" for i in range(len(chunks))]
    vs.add_documents(chunks, metas, ids)

    # 5) 登记元数据目录卡
    kb_store.add_doc(title, kb_type, str(dest), len(chunks))
    return len(chunks)
