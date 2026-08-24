"""页 4 · 智能监控（R4）· MON-9 前端收口。

把 R4 全部后端能力接到一个工作台：
- 指标配置 CRUD（MON-1）      —— 侧边栏 / 「指标配置」页
- 实时计算比对（MON-2+4）     —— 后台调度器 / 立即刷新
- 定时调度（MON-3）           —— 启动/停止监控（后台线程）
- 告警（MON-5）               —— 「告警」页（active 红点 + 历史）
- 历史趋势（MON-8）           —— 仪表盘卡片内折线图
- 仪表盘（MON-6）             —— 「仪表盘」页（卡片 + 健康概览）
- AI 归因（MON-7）            —— 「归因」页（按指标按需调用，失败不影响主流程）

界面层零业务计算，全部委托 agents.monitor_agent 各模块；本文件只收集参数、展示、兜底。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from core.datasource import default_source
from agents.monitor_agent import metric_store
from agents.monitor_agent.scheduler import MonitorScheduler
from agents.monitor_agent.dashboard import build_dashboard
from agents.monitor_agent.alerts import AlertManager, NotificationCenter, list_alerts
from agents.monitor_agent.attribution import analyze
from agents.monitor_agent.linkage import ReviewLinker, list_links

COMPARE_OPTS = ["gte", "lte", "eq"]
FREQ_OPTS = ["daily", "hourly", "realtime"]


# ── session state：常驻一个调度器（后台线程随 Streamlit 会话存活）──
if "sched" not in st.session_state:
    st.session_state.sched = MonitorScheduler(source=default_source)
sched = st.session_state.sched

# ── 接线告警 + 监控↔审查联动（session 守卫：刷新不重复注册监听者）──
if "mon_wired" not in st.session_state:
    nc = NotificationCenter()
    st.session_state.am = AlertManager(db_path=None, notify=nc)
    st.session_state.linker = ReviewLinker(db_path=None)
    sched.on_evaluate = st.session_state.am.handle      # 超标写告警 + 站内通知
    sched.set_review_linker(st.session_state.linker)    # 超标联动审查关联单据（LangGraph 条件节点）
    st.session_state.mon_wired = True


def _status_badge(status: str) -> None:
    if status == "ok":
        st.success("✅ 达标")
    elif status == "triggered":
        st.error("🔴 超标")
    else:
        st.info("⚪ 无数据")


st.set_page_config(page_title="智能监控 · R4", page_icon="📡", layout="wide")
st.title("📡 智能监控")
st.caption("指标异常自动预警：配置指标 → 实时计算比对 → 超标告警 + 趋势 + AI 归因")

# ── 侧边栏：监控控制 + 新增指标 ──
with st.sidebar:
    st.subheader("⚙️ 监控控制")
    if sched.is_running:
        if st.button("⏹ 停止监控", use_container_width=True):
            sched.stop()
            st.rerun()
    else:
        if st.button("▶ 启动监控", type="primary", use_container_width=True):
            sched.start()
            st.rerun()
    if st.button("🔄 立即刷新一次", use_container_width=True):
        sched.run_all_now()
        st.rerun()
    st.caption("启动后后台线程按频率自动巡检；「立即刷新」手动跑一轮并落历史趋势。")

    st.divider()
    st.subheader("➕ 新增指标")
    with st.form("add_metric", clear_on_submit=True):
        nm = st.text_input("指标名称")
        sql = st.text_area("取数 SQL（单值 SELECT）", height=70)
        th = st.number_input("阈值", value=0.0, step=0.01)
        ct = st.selectbox("比较方式", COMPARE_OPTS,
                          format_func=lambda x: {"gte": "≥（低于即超标）", "lte": "≤（高于即超标）", "eq": "=（不等即超标）"}[x])
        fr = st.selectbox("频率", FREQ_OPTS,
                          format_func=lambda x: {"daily": "每日", "hourly": "每小时", "realtime": "实时(30s)"}[x])
        en = st.checkbox("启用", value=True)
        if st.form_submit_button("添加", type="primary", use_container_width=True):
            if nm and sql:
                metric_store.add_metric(nm, sql, th, ct, fr, 1 if en else 0)
                st.success(f"已添加指标「{nm}」")
                st.rerun()
            else:
                st.warning("名称和 SQL 必填")

# ── 主区：四个 Tab ──
tab_board, tab_cfg, tab_alert, tab_attr = st.tabs(
    ["📊 仪表盘", "⚙️ 指标配置", "🔔 告警", "🧠 AI 归因"]
)

# ===== 仪表盘 =====
with tab_board:
    dash = build_dashboard(source=default_source, scheduler=sched)
    s = dash["summary"]
    st.subheader("健康概览")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("指标总数", s["total"])
    c2.metric("已启用", s["enabled"])
    c3.metric("达标", s["ok"], delta=None)
    c4.metric("超标", s["triggered"], delta=None)
    c5.metric("活动告警", s["active_alerts"])

    st.divider()
    if not dash["metrics"]:
        st.info("暂无指标。请到「指标配置」页添加，或点左侧「立即刷新一次」。")
    for card in dash["metrics"]:
        with st.container(border=True):
            col_main, col_meta = st.columns([3, 2])
            with col_main:
                st.markdown(f"**{card['name']}**  ·  `{card['freq']}`")
                _status_badge(card["status"])
            with col_meta:
                st.write(f"当前值：**{card['value'] if card['value'] is not None else '—'}**")
                st.write(f"阈值：{card['threshold']} （{card['compare_type']}）")
                st.write(f"最后运行：{card['last_run'] or '—'}")
            if card["trend_chart"]:
                st.image(f"data:image/png;base64,{card['trend_chart']}")
            elif card["history_count"] == 0:
                st.caption("（暂无历史趋势，点「立即刷新一次」生成）")

# ===== 指标配置 =====
with tab_cfg:
    st.subheader("指标列表（可编辑 / 启停 / 删除）")
    metrics = metric_store.list_metrics()
    if not metrics:
        st.info("暂无指标。")
    for m in metrics:
        with st.expander(f"{'🟢' if m['enabled'] else '⚪'} {m['name']}", expanded=False):
            with st.form(f"edit_{m['metric_id']}"):
                e_nm = st.text_input("名称", value=m["name"])
                e_sql = st.text_area("取数 SQL", value=m["sql_logic"], height=70)
                e_th = st.number_input("阈值", value=float(m["threshold"]), step=0.01)
                e_ct = st.selectbox("比较方式", COMPARE_OPTS, index=COMPARE_OPTS.index(m["compare_type"]))
                e_fr = st.selectbox("频率", FREQ_OPTS, index=FREQ_OPTS.index(m["freq"]))
                e_en = st.checkbox("启用", value=bool(m["enabled"]))
                c_save, c_del = st.columns(2)
                if c_save.form_submit_button("💾 保存", use_container_width=True):
                    metric_store.update_metric(
                        m["metric_id"],
                        name=e_nm, sql_logic=e_sql, threshold=e_th,
                        compare_type=e_ct, freq=e_fr, enabled=1 if e_en else 0,
                    )
                    st.success("已保存")
                    st.rerun()
                if c_del.form_submit_button("🗑 删除", use_container_width=True):
                    metric_store.delete_metric(m["metric_id"])
                    st.warning(f"已删除「{m['name']}」")
                    st.rerun()

# ===== 告警 =====
with tab_alert:
    st.subheader("活动告警")
    active = [a for a in list_alerts() if a["status"] == "active"]
    if not active:
        st.success("当前无活动告警 ✅")
    else:
        for a in active:
            st.error(f"🔴 #{a['metric_id']} · {a['triggered_at']} · {a['message']}")
    st.divider()
    st.subheader("告警历史")
    all_alerts = list_alerts(limit=50)
    if not all_alerts:
        st.info("暂无告警记录。")
    else:
        for a in all_alerts:
            icon = "🔴" if a["status"] == "active" else "✅"
            st.write(f"{icon} #{a['metric_id']} · {a['triggered_at']} · {a['status']} · {a['message']}")

    # ===== 联动审查（监控超标 → 自动审查关联单据） =====
    st.divider()
    st.subheader("🔗 联动审查（监控超标自动触发智能审查）")
    st.caption("在指标上配置「关联单据」后，该指标一旦超标会自动对单据跑一遍合规审查，"
               "结果记录在此；可用 data/migrate_linkage.py 种入演示关联。")
    links = list_links()
    if not links:
        st.info("暂无联动审查记录（配置关联单据且指标超标后自动生成）。")
    else:
        for lk in links:
            sc = lk["score"]
            grade = lk["grade"]
            badge = f"评分 {sc}（{grade}）" if sc is not None else "审查未完成"
            st.write(f"🔍 指标 #{lk['metric_id']} · {badge} · 规则 {lk['rule_total']} 条"
                     f"（通过 {lk['passed']} / 不通过 {lk['failed']} / 人工 {lk['manual']}）"
                     f" · {lk['reviewed_at']}")
            with st.expander("查看单据路径", expanded=False):
                st.code(lk["doc_path"] or "-")

# ===== AI 归因 =====
with tab_attr:
    st.subheader("指标归因分析（按需调用 DeepSeek）")
    st.caption("仅对「超标 / 无数据」指标有意义；点击后调用大模型生成原因推测，失败不影响监控。")
    # 取当前仪表盘里的超标 / 无数据指标
    dash_now = build_dashboard(source=default_source, scheduler=sched)
    candidates = [c for c in dash_now["metrics"] if c["status"] in ("triggered", "no_data")]
    if not candidates:
        st.info("当前没有超标或无数据的指标，无需归因。")
    else:
        sel = st.selectbox(
            "选择指标", candidates,
            format_func=lambda c: f"#{c['metric_id']} {c['name']}（{c['status_zh']}）",
        )
        if st.button("🧠 生成归因", type="primary", use_container_width=True):
            with st.spinner("调用 DeepSeek 分析中…"):
                out = analyze(sel["metric_id"], source=default_source)
            if out["status"] == "error":
                st.error(f"归因失败（不影响监控）：{out['error']}")
            elif out["text"]:
                st.markdown(out["text"])
            else:
                st.info("该指标未超标，无需归因。")
