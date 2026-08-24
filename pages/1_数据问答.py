"""页 1 · 数据问答（NL2SQL）—— 复用 R1 的 answer() 一站式接口。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from agents.nl2sql_agent.generator import answer

st.set_page_config(page_title="数据问答 · NL2SQL", page_icon="📊", layout="wide")
st.title("📊 数据问答（NL2SQL）")
st.caption("用大白话问业务库，自动生成 SQL 并返回结果（只读，三层安全保险）")

EXAMPLES = [
    "2026年7月销售额最高的5个产品？",
    "VIP 客户一共有多少人？",
    "各产品类别的订单总数",
    "今年上半年退款订单有多少？",
]

if "nl2sql_history" not in st.session_state:
    st.session_state.nl2sql_history = []

with st.sidebar:
    st.subheader("💡 试试这些问题")
    for q in EXAMPLES:
        if st.button(q, key=f"ex_{hash(q)}", use_container_width=True):
            st.session_state.pending_q = q

query = st.chat_input("例如：2026年7月销售额最高的5个产品？")
if "pending_q" in st.session_state:
    query = st.session_state.pending_q
    del st.session_state.pending_q

if query:
    st.session_state.nl2sql_history.append(("user", query))
    with st.spinner("正在生成 SQL 并查询…"):
        result_md = answer(query)
    st.session_state.nl2sql_history.append(("ai", result_md))

# 倒序展示（最新在上）
for role, msg in reversed(st.session_state.nl2sql_history):
    with st.chat_message(role):
        st.markdown(msg)

if not st.session_state.nl2sql_history:
    st.info("在下方输入问题，或点左侧示例开始。")
