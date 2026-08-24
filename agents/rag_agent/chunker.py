"""RAG-3 切片 —— 把长文按 chunk_size + overlap 切成片段。

为什么需要：
- embedding 模型对单条输入长度有限（bge 建议 ≤512 token，中文约 300~500 字），
  长文档必须切块。
- overlap 让相邻块有重叠，避免一句话被切在两半导致检索不到。
"""
from __future__ import annotations


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list:
    """返回切片列表（自动剔除空串）。

    :param text: 待切片纯文本
    :param chunk_size: 每块最大字符数
    :param overlap: 相邻块重叠字符数（必须 < chunk_size）
    """
    if chunk_size <= overlap:
        raise ValueError(f"chunk_size({chunk_size}) 必须大于 overlap({overlap})")

    text = (text or "").strip()
    if not text:
        return []

    chunks: list = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = end - overlap
    return chunks
