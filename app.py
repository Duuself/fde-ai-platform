"""FDE 智能业务平台 —— Streamlit 统一入口（首页仪表盘）。

左侧导航由 Streamlit 原生多页机制自动生成（pages/ 下的脚本）。
本文件只做"首页 + 五个应用总览 + 实时进度"。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 确保项目根在 sys.path（从首页直接 python -m streamlit 时也稳）
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(
    page_title="FDE 智能业务平台",
    page_icon="🧠",
    layout="wide",
)

st.title("🧠 FDE 智能业务平台")
st.caption("AI 落地工程师 · 五大智能应用 · 统一平台")

st.markdown(
    """
    本平台把 JD 里的 5 个 AI 应用集成到一个工作台。**左侧导航**已自动生成，
    五大应用全部上线（均用真实模型验证）：数据问答、文档问答、智能报告、智能监控、智能审查。
    """
)

apps = [
    ("📊 数据问答（NL2SQL）", "用大白话问数据库，自动生成 SQL 并返回结果", "✅ 已上线 · 真模型验证"),
    ("📚 文档问答（RAG）", "上传制度/手册，基于资料回答并标注引用来源", "✅ 已上线 · 真模型验证"),
    ("📝 智能报告", "按模板自动生成业务报告（KPI+图表+LLM 叙述，可导出）", "✅ 已上线 · 真模型验证"),
    ("📡 智能监控", "指标异常自动预警（配置→计算→比对→告警→趋势→AI归因）", "✅ 已上线 · 真模型验证"),
    ("🔍 智能审查", "单据/合同自动合规审查（规则引擎→逐条审查→评分→导出）", "✅ 已上线 · 真模型验证"),
]

cols = st.columns(2)
for i, (name, desc, status) in enumerate(apps):
    c = cols[i % 2]
    with c:
        st.subheader(name, divider="rainbow")
        st.write(desc)
        if status.startswith("✅"):
            st.success(status)
        else:
            st.info(status)

st.divider()
st.markdown("### 技术底座（完整公共层）")
st.markdown(
    """
    - **模型**：DeepSeek V3（问答/生成）+ 本地 bge-base-zh（向量化，可插拔切换智谱）
    - **向量库**：ChromaDB（按知识库类型隔离）
    - **业务库**：SQLite 模拟电商库（只读，三层安全保险）
    - **编排**：LangGraph 思路的 Agent 节点化（schema→提示词→生成→校验→执行）
    """
)

st.caption("本页为演示工作台，密钥与业务库均不进版本库。")
