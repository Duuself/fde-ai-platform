"""页 5 · 智能审查（R5）· REVIEW-8 前端收口。

把 R5 全部后端能力接到一个工作台（界面层零业务计算，全部委托 agents.review_agent）：
- 文件解析（REVIEW-2）→ 规则引擎（REVIEW-3）→ 逐条审查（REVIEW-4）→ 评分（REVIEW-5）
- LLM 辅助（REVIEW-6，可选开关）→ 报告导出（REVIEW-7）
- 规则模板 CRUD（REVIEW-1）在「规则配置」Tab

设计文档 3.4.4 UI 原型：左侧上传+配置，右侧逐条结果+合规评分+导出。这里用两个 Tab 收纳。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from agents.review_agent import export_report, llm_review, review, rule_store, score
from agents.review_agent.parser import parse_document

CATEGORIES = ("合规", "格式", "完整性")
CHECK_TYPES = ("presence", "consistency", "regex", "required_fields")
SEVERITIES = ("high", "medium", "low")
SEV_CN = {"high": "高", "medium": "中", "low": "低"}


def _verdict_badge(r) -> str:
    if r.manual:
        return "🟡 需人工"
    return "🟢 通过" if r.passed else "🔴 不通过"


st.set_page_config(page_title="智能审查 · R5", page_icon="🔍", layout="wide")
st.title("🔍 智能审查")
st.caption("上传单据/合同 → 套用规则模板 → 逐条审查 → 合规评分 → 导出报告")

tab1, tab2 = st.tabs(["📋 审查与评分", "⚙️ 规则配置"])

# ───────────────────────── Tab 1：审查与评分 ─────────────────────────
with tab1:
    uploaded = st.file_uploader(
        "上传待审文档（txt / md / pdf / docx）",
        type=["txt", "md", "pdf", "docx"],
    )
    use_llm = st.checkbox(
        "启用 LLM 辅助（复杂/歧义项调用 DeepSeek 判定，无 Key 自动降级）",
        value=False,
    )

    if uploaded is not None:
        file_bytes = uploaded.getvalue()
        filename = uploaded.name
        with st.spinner("解析并审查中…"):
            try:
                # 统一走 LangGraph 编排（agents/review_agent/graph.py），
                # 解析→逐条审查→可选LLM→评分→报告，节点异常都被收进 state["error"]。
                from agents.review_agent.graph import run_review

                state = run_review(file_bytes, filename, use_llm=use_llm)
                if state.get("error"):
                    st.error(f"审查失败：{state['error']}")
                    st.stop()
                doc = state["doc"]
                run = state["run"]
                sr = state["score"]
            except Exception as e:  # 兜底：任何异常都不让页面崩
                st.error(f"审查失败：{e}")
                st.stop()

        if doc.warnings:
            for w in doc.warnings:
                st.warning(w)

        # 评分概览
        st.subheader("合规评分概览")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("合规评分", f"{sr.score}")
        c2.metric("等级", sr.grade)
        c3.metric("规则总数", sr.total_rules)
        c4.metric("自动通过", sr.passed)
        c5.metric("需人工", sr.manual_rules)
        if sr.note:
            st.info(sr.note)

        # 逐条结果
        st.subheader("逐条审查结果")
        rows = []
        for r in run.results:
            rows.append({
                "规则": r.name,
                "类别": r.category,
                "类型": r.check_type,
                "严重度": SEV_CN.get(r.severity, r.severity),
                "结论": _verdict_badge(r),
                "命中内容": r.hit or "-",
                "原因": r.reason,
                "修改建议": r.suggestion or "-",
            })
        st.dataframe(rows, use_container_width=True, height=320)

        # 叙述
        with st.expander("📝 审查结论摘要", expanded=True):
            st.write(sr and (export_report.build_report_dict(run, sr, doc)["narrative"]))

        # 导出
        st.subheader("📤 导出报告")
        report = export_report.build_report_dict(run, sr, doc)
        from agents.report_agent.exporter import render_html
        html = render_html(report)
        st.download_button(
            "⬇️ 下载 HTML（自包含，双击可看）",
            data=html, file_name="智能审查报告.html", mime="text/html",
        )
        for fmt, label, mime in (
            ("pdf", "PDF", "application/pdf"),
            ("word", "Word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ):
            if st.button(f"生成并下载 {label} 报告", key=f"dl_{fmt}"):
                try:
                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=f".{fmt}")
                    tmp.close()
                    path = export_report.export_review(run, sr, fmt=fmt, path=tmp.name, doc=doc)
                    with open(path, "rb") as f:
                        st.download_button(
                            f"⬇️ 下载 {label}", data=f.read(),
                            file_name=f"智能审查报告.{fmt}", mime=mime,
                        )
                except ImportError:
                    st.warning(f"本机未安装生成 {label} 所需的依赖（reportlab / python-docx），请先 pip 安装。")
    else:
        st.info("请先上传一份待审文档（如 txt/md 合同或报销单）。")

# ───────────────────────── Tab 2：规则配置 ─────────────────────────
with tab2:
    st.subheader("现有规则模板")
    rules = rule_store.list_rules()
    if not rules:
        st.info("尚未配置任何审查规则。")
    else:
        for r in rules:
            cols = st.columns([3, 2, 2, 2, 4, 1])
            cols[0].write(f"**{r['name']}**")
            cols[1].write(r["category"])
            cols[2].write(r["check_type"])
            cols[3].write(SEV_CN.get(r["severity"], r["severity"]))
            cols[4].code(r["expression"], language="text")
            if cols[5].button("🗑", key=f"del_{r['rule_id']}"):
                rule_store.delete_rule(r["rule_id"])
                st.rerun()

    st.divider()
    st.subheader("➕ 新增规则")
    with st.form("add_rule", clear_on_submit=True):
        name = st.text_input("规则名称")
        c1, c2 = st.columns(2)
        category = c1.selectbox("类别", CATEGORIES)
        check_type = c2.selectbox("检查类型", CHECK_TYPES)
        c3, c4 = st.columns(2)
        severity = c3.selectbox("严重度", SEVERITIES)
        expression = c4.text_input("表达式", help=(
            "presence: 关键字用 | 分隔；regex: 合法 Python 正则；"
            "required_fields: 逗号分隔字段；consistency: field:NAME 或 A,B"
        ))
        submitted = st.form_submit_button("新增")
        if submitted:
            if not name.strip():
                st.error("规则名称不能为空")
            else:
                try:
                    rule_store.add_rule(name, category, check_type, expression, severity)
                    st.success("已新增规则")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
