"""RAG-6 检索 + RAG-7 生成回答 —— 带引用来源 [n]。

ask(question, kb_type, top_k=4)：
  1. VectorStore(kb_type).search → top-k 相似片段（RAG-6）
  2. 拼「上下文 + 问题」提示词（引用编号对应资料文档号）
  3. 调 DeepSeek 生成回答（RAG-7）
  4. 返回 {answer, sources}；sources 去重列出被引用的文档

RAG-8 多知识库切换：直接换 kb_type 即可——VectorStore 按 kb_type 分 collection 隔离，
天然支持"财务制度 / 操作手册 / 产品规格"等不同知识库互不串味。
"""
from __future__ import annotations

from core.llm import chat
from core.prompt import get_prompt
from core.vectorstore import VectorStore


def ask(question: str, kb_type: str, top_k: int = 4) -> dict:
    """基于指定知识库回答，返回 {answer, sources}。"""
    vs = VectorStore(kb_type)
    hits = vs.search(question, top_k=top_k)  # list[(doc, meta, dist)]
    if not hits:
        return {
            "answer": "知识库中暂无相关内容，请先上传相关文档。",
            "sources": [],
        }

    context_blocks = []
    sources = []
    seen = set()
    for i, (doc, meta, _dist) in enumerate(hits, start=1):
        title = meta.get("title") or meta.get("source") or ""
        context_blocks.append(f"[文档{i}]（来源：{title}）\n{doc}")
        key = (title, meta.get("source"))
        if key not in seen:
            seen.add(key)
            sources.append({"title": title, "source": meta.get("source", "")})

    context = "\n\n".join(context_blocks)
    system = get_prompt("rag_system")
    user = (
        f"以下是知识库中与问题相关的资料：\n\n{context}\n\n"
        f"用户问题：{question}\n\n"
        f"请基于上述资料回答，并在句末用 [文档n] 标注引用来源；"
        f"若资料不足以回答，请明确说明「资料中未提及」，不要猜测。"
    )
    answer = chat(user, system=system)
    return {"answer": answer, "sources": sources}
