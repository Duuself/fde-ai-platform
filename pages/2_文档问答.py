"""页 2 · 文档问答（RAG）—— 上传文档入库 + 基于资料带引用回答。

RAG-8 多知识库切换：左侧选 kb_type，入库/检索都按它隔离。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from agents.rag_agent.ingest import ingest_document
from agents.rag_agent.retriever import ask
from agents.rag_agent import kb_store

st.set_page_config(page_title="文档问答 · RAG", page_icon="📚", layout="wide")
st.title("📚 文档问答（RAG）")
st.caption("上传制度/手册，基于资料回答并标注 [文档n] 引用（不编造）")

KB_TYPES = ["财务制度", "操作手册", "产品规格", "其他"]

with st.sidebar:
    st.subheader("🗂️ 知识库（RAG-8 切换）")
    kb_type = st.selectbox("选择知识库类型", KB_TYPES, index=0)

    st.divider()
    st.subheader("⬆️ 上传文档")
    uploaded = st.file_uploader(
        "支持 TXT / PDF / Word", type=["txt", "pdf", "docx"]
    )
    if uploaded is not None:
        suffix = Path(uploaded.name).suffix
        with tempfile.NamedTemporaryFile(
            delete=False, suffix=suffix
        ) as tmp:
            tmp.write(uploaded.getbuffer())
            tmp_path = tmp.name
        if st.button("入库", use_container_width=True, type="primary"):
            with st.spinner("解析→切片→向量化入库中…（本地模型，稍候）"):
                try:
                    n = ingest_document(
                        tmp_path, kb_type, title=uploaded.name
                    )
                    st.success(f"✅ 已入库：{uploaded.name}（{n} 个片段）")
                except Exception as e:
                    st.error(f"入库失败：{e}")

    st.divider()
    st.subheader("📋 当前知识库文档")
    docs = kb_store.list_docs(kb_type)
    if docs:
        for d in docs:
            st.caption(f"• {d['title']}（{d['chunk_count']} 片）")
    else:
        st.caption("（暂无）")

if "rag_history" not in st.session_state:
    st.session_state.rag_history = []

query = st.chat_input("例如：年假怎么算？")
if query:
    st.session_state.rag_history.append(("user", query))
    with st.spinner("检索相关资料并生成回答…"):
        res = ask(query, kb_type)
    st.session_state.rag_history.append(("ai", res))

for role, msg in reversed(st.session_state.rag_history):
    with st.chat_message(role):
        if isinstance(msg, dict):
            st.markdown(msg["answer"])
            if msg.get("sources"):
                st.caption(
                    "引用来源：" + "、".join(s["title"] for s in msg["sources"])
                )
        else:
            st.markdown(msg)

if not st.session_state.rag_history:
    st.info("先在左侧选择知识库并上传文档，然后在下方提问。")
