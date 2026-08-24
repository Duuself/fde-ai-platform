"""页 3 · 智能报告生成（R3）—— 左配置 / 右预览 + 导出。

复用 R3 的 build_report() 一站式接口：界面层几乎零逻辑，只负责收集参数、展示、导出。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from agents.report_agent import build_report, list_templates
from agents.report_agent.exporter import render_html, export_pdf, export_word


st.set_page_config(page_title="智能报告 · R3", page_icon="📝", layout="wide")
st.title("📝 智能报告生成")
st.caption("选模板 → 填参数 → 一键生成结构化经营报告（KPI + 图表 + LLM 叙述，可导出）")

templates = list_templates()
tmap = {t["key"]: t for t in templates}

with st.sidebar:
    st.subheader("⚙️ 报告配置")
    choice = st.selectbox("报告类型", templates,
                          format_func=lambda t: t["name"], index=0)
    params: dict = {}
    for p in choice["params"]:
        if p["kind"] == "month_select":
            params[p["name"]] = st.selectbox(p["label"], p["options"],
                                             index=(p["options"].index(p["default"])
                                                    if p["default"] in p["options"] else 0))
        elif p["kind"] == "date":
            params[p["name"]] = st.date_input(p["label"],
                value=__import__("datetime").date.fromisoformat(p["default"])
                if p["default"] else None).isoformat()
    generate = st.button("🚀 生成报告", type="primary", use_container_width=True)
    st.divider()
    st.caption(choice["description"])

if "report" not in st.session_state:
    st.session_state.report = None

if generate:
    with st.spinner("取数 → 分析 → 画图 → 生成叙述中…"):
        try:
            st.session_state.report = build_report(choice["key"], params)
        except Exception as e:  # noqa: BLE001
            st.error(f"生成失败：{e}")
            st.session_state.report = None

report = st.session_state.report
if not report:
    st.info("在左侧选择报告类型并点击「生成报告」。")
    st.stop()

# ── 右侧：KPI 卡片 ──
st.subheader(report["name"])
st.caption(f"生成时间：{report['generated_at']} ｜ 参数：{report['params']}")
cols = st.columns(len(report["kpis"]) or 1)
for i, k in enumerate(report["kpis"]):
    with cols[i]:
        st.metric(k["label"], k["display"])

# ── 表格 + 图表 + 分析 ──
for t in report["tables"]:
    st.divider()
    st.subheader(t["title"])
    if t.get("chart_png"):
        st.image(f"data:image/png;base64,{t['chart_png']}")
    if t["rows"]:
        st.dataframe(t["rows"], use_container_width=True, hide_index=True)
    else:
        st.caption("（无数据）")

    # 时序表的趋势 / 异常解读
    ana = report["analyses"].get(t["key"])
    if ana:
        tr = ana["trend"]
        st.info(f"📈 趋势：{tr['direction']}（后半段较前半段 {tr['pct_change']}%）")
        if ana["anomalies"]:
            dates = "、".join(f"{a['date']}(z={a['z']})" for a in ana["anomalies"])
            st.warning(f"⚠️ 异常日：{dates}")

# ── LLM 叙述 ──
st.divider()
st.subheader("🧠 经营分析（AI 生成）")
st.markdown(report["narrative"] or "（未生成）")

# ── 导出 ──
st.divider()
st.subheader("📤 导出")
c1, c2, c3 = st.columns(3)
html = render_html(report)
with c1:
    st.download_button("HTML", html, file_name=f"{report['template_key']}_report.html",
                       mime="text/html", use_container_width=True)
with c2:
    if st.button("生成 PDF", use_container_width=True):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            path = export_pdf(report, f.name)
        with open(path, "rb") as fh:
            st.download_button("⬇️ 下载 PDF", fh.read(),
                               file_name=f"{report['template_key']}_report.pdf",
                               mime="application/pdf", use_container_width=True)
with c3:
    if st.button("生成 Word", use_container_width=True):
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
            path = export_word(report, f.name)
        with open(path, "rb") as fh:
            st.download_button("⬇️ 下载 Word", fh.read(),
                               file_name=f"{report['template_key']}_report.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                               use_container_width=True)
