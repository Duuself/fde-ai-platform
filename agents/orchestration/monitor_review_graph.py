"""监控→审查联动 · LangGraph 显式化
====================================

把"监控超标联动审查"这条业务链路也画成一张图，而非藏在监听者回调里：

    START → evaluate ─→ lookup ─┬─(有关联单据)─→ review ─┐
                                │                        ├─→ summarize → END
                                └─(无 / 未触发)─→ skip ───┘

节点职责：
- evaluate：跑一遍指标计算+阈值比对（复用 R4 compare.evaluate_metric），得出 triggered。
- lookup：若触发且配置了关联单据（monitor_review_map），给出 review_path；否则置空。
- review：对关联单据跑 R5 的审查图（agents.review_agent.graph.run_review），产出审查状态。
- summarize：汇总成 outcome（是否触发 / 是否审查 / 评分 / 等级）。

源对象(source)等不可序列化对象只停留在内存态，图默认不挂 checkpointer，离线可跑。
任何一个节点失败都只进 state["error"]，summarize 据此给出 ok=False 的 outcome，不向外抛。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from agents.monitor_agent.compare import evaluate_metric
from agents.monitor_agent.linkage import get_map


class MRState(TypedDict, total=False):
    """监控↔审查联动图状态（LangGraph 状态 schema）。"""

    metric_id: int
    db_path: Optional[str]
    source: Any
    triggered: Optional[bool]
    review_path: Optional[str]
    review_state: Dict
    outcome: Dict
    error: str


def _evaluate(state: Dict) -> Dict:
    if state.get("error"):
        return {}
    try:
        res = evaluate_metric(
            state["metric_id"],
            db_path=state.get("db_path"),
            source=state.get("source"),
        )
        return {"triggered": bool(getattr(res, "triggered", False))}
    except Exception as e:
        return {"error": f"指标求值失败：{e}"}


def _lookup(state: Dict) -> Dict:
    if state.get("error"):
        return {}
    if not state.get("triggered"):
        return {"review_path": None}
    m = get_map(state["metric_id"], state.get("db_path"))
    if m and m["enabled"]:
        return {"review_path": m["doc_path"]}
    return {"review_path": None}


def _review(state: Dict) -> Dict:
    if state.get("error"):
        return {}
    rp = state.get("review_path")
    if not rp:
        return {}
    try:
        with open(rp, "rb") as f:
            fb = f.read()
        filename = rp.replace("\\", "/").rsplit("/", 1)[-1]
        from agents.review_agent.graph import run_review

        st = run_review(fb, filename, db_path=state.get("db_path"))
        return {"review_state": st}
    except Exception as e:
        return {"error": f"联动审查失败：{e}"}


def _summarize(state: Dict) -> Dict:
    if state.get("error"):
        return {"outcome": {
            "ok": False,
            "error": state["error"],
            "triggered": state.get("triggered"),
            "reviewed": False,
        }}
    st = state.get("review_state")
    reviewed = st is not None and st.get("score") is not None
    outcome: Dict[str, Any] = {
        "ok": True,
        "triggered": state.get("triggered"),
        "reviewed": reviewed,
    }
    if reviewed:
        outcome["score"] = st["score"].score
        outcome["grade"] = st["score"].grade
        outcome["rule_total"] = st["score"].total_rules
        outcome["passed"] = st["score"].passed
        outcome["failed"] = st["score"].failed
    return {"outcome": outcome}


def _route_review(state: Dict) -> str:
    return "review" if state.get("review_path") else "skip"


def build_monitor_review_graph():
    g = StateGraph(MRState)
    g.add_node("evaluate", _evaluate)
    g.add_node("lookup", _lookup)
    g.add_node("review", _review)
    g.add_node("summarize", _summarize)

    g.add_edge(START, "evaluate")
    g.add_edge("evaluate", "lookup")
    g.add_conditional_edges(
        "lookup", _route_review, {"review": "review", "skip": "summarize"}
    )
    g.add_edge("review", "summarize")
    g.add_edge("summarize", END)
    return g.compile()


_G = None


def run_monitor_review(
    metric_id: int,
    db_path: Optional[str] = None,
    source: Any = None,
) -> Dict:
    """联动编排统一入口：返回含 outcome 的状态字典。"""
    global _G
    if _G is None:
        _G = build_monitor_review_graph()

    state = {"metric_id": metric_id, "db_path": db_path, "source": source}
    try:
        return _G.invoke(state)
    except Exception as e:
        return {
            "metric_id": metric_id,
            "error": f"联动流程异常：{e}",
            "outcome": {"ok": False, "error": str(e), "triggered": None, "reviewed": False},
        }
