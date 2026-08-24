"""R5 · 审查编排的 LangGraph 显式化
================================

把原先散落在 review.py / 前端里的「审查函数编排」显式化成一张 LangGraph 状态图：

    START → parse ─┬─(use_llm)─→ llm_check ─┐
                   │                         ├─→ score → report → END
                   └─(plain)──→ check ──────┘

设计要点：
- 每个节点是「纯步进 + 异常自吞」：出错只把 message 写进 state["error"]，
  下游节点见到 error 直接空转返回，绝不向外抛——和 R3/R4 的"异常不崩主流程"纪律一致。
- 状态用 TypedDict(total=False)，节点只回写自己负责的字段，LangGraph 自动 merge。
- LLM 分支（REVIEW-6）在图里是显式的第二条路：consistency 注入 LLM + 对剩余 manual 升级。
  无 Key 时 llm_fn 默认走 core.llm.chat，调用失败被 _ask_resolution / check_all 内部吞掉，
  所以离线（无 Key）也能跑，只是 manual 不会被升级。
- 对外只暴露 run_review(...)，前端 / 联动模块统一从这张图取结果，单一事实来源。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from .engine import RuleResult
from .parser import ParsedDoc
from .review import ReviewRun
from .rule_store import list_rules
from .score import ScoreResult


class ReviewState(TypedDict, total=False):
    """审查图的运行状态（LangGraph 状态 schema，必须用 TypedDict 声明字段）。

    输入：file_bytes, filename, db_path, use_llm, model, llm_fn
    产出：doc, rules, run, score, report, report_html
    异常：error（任意节点失败时的错误信息；下游节点见 error 即空转）
    """

    file_bytes: bytes
    filename: str
    db_path: Optional[str]
    use_llm: bool
    model: str
    llm_fn: Optional[Callable[[str], str]]
    doc: ParsedDoc
    rules: List[Dict]
    run: ReviewRun
    score: ScoreResult
    report: Dict
    report_html: str
    error: str


# ───────────────────────── 节点 ─────────────────────────
def _parse(state: Dict) -> Dict:
    if state.get("error"):
        return {}
    try:
        from .parser import parse_document

        doc = parse_document(state["file_bytes"], state["filename"])
        rules = list_rules(state.get("db_path"))
        return {"doc": doc, "rules": rules}
    except Exception as e:  # 解析失败直接终止后续
        return {"error": f"解析失败：{e}"}


def _check(state: Dict) -> Dict:
    if state.get("error") or state.get("doc") is None:
        return {}
    try:
        from .review import review_document

        run = review_document(state["doc"], state["rules"])
        return {"run": run}
    except Exception as e:
        return {"error": f"逐条审查失败：{e}"}


def _llm_check(state: Dict) -> Dict:
    if state.get("error") or state.get("doc") is None:
        return {}
    try:
        from .llm_review import assist_manual, review_document_with_llm
        from .review import review_document

        doc, rules = state["doc"], state["rules"]
        llm_fn = state.get("llm_fn")
        model = state.get("model", "r1")
        if llm_fn is not None:
            # 测试 / 自定义注入：直接把 llm_fn 透传两层
            run = review_document(doc, rules, llm_fn=llm_fn)
            run = assist_manual(doc, run, llm_fn=llm_fn)
        else:
            # 生产默认：consistency 注入 LLM，再对剩余 manual 升级
            run = review_document_with_llm(doc, rules, model=model)
            run = assist_manual(doc, run, model=model)
        return {"run": run}
    except Exception as e:
        return {"error": f"LLM 辅助审查失败：{e}"}


def _score(state: Dict) -> Dict:
    if state.get("error") or state.get("run") is None:
        return {}
    try:
        from .score import score_run

        return {"score": score_run(state["run"])}
    except Exception as e:
        return {"error": f"评分失败：{e}"}


def _report(state: Dict) -> Dict:
    if state.get("error") or state.get("run") is None or state.get("score") is None:
        return {}
    try:
        from .export_report import build_report_dict
        from agents.report_agent.exporter import render_html

        report = build_report_dict(state["run"], state["score"], state.get("doc"))
        return {"report": report, "report_html": render_html(report)}
    except Exception as e:
        return {"error": f"报告生成失败：{e}"}


def _route_llm(state: Dict) -> str:
    return "llm" if state.get("use_llm") else "plain"


# ───────────────────────── 构图 ─────────────────────────
def build_review_graph():
    g = StateGraph(ReviewState)
    g.add_node("parse", _parse)
    g.add_node("check", _check)
    g.add_node("llm_check", _llm_check)
    g.add_node("score", _score)
    g.add_node("report", _report)

    g.add_edge(START, "parse")
    g.add_conditional_edges(
        "parse", _route_llm, {"llm": "llm_check", "plain": "check"}
    )
    g.add_edge("llm_check", "score")
    g.add_edge("check", "score")
    g.add_edge("score", "report")
    g.add_edge("report", END)
    return g.compile()


_GRAPH = None


def run_review(
    file_bytes: bytes,
    filename: str,
    db_path: Optional[str] = None,
    use_llm: bool = False,
    model: str = "r1",
    llm_fn: Optional[Callable[[str], str]] = None,
) -> Dict:
    """审查管线的统一入口（LangGraph 执行）。

    返回最终状态字典，调用方用 .get() 取字段；任一环节失败会有 error 字段且
    run/score/report 可能为 None。这样前端 / 联动模块无需各自 try/except。
    """
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_review_graph()

    state = {
        "file_bytes": file_bytes,
        "filename": filename,
        "db_path": db_path,
        "use_llm": use_llm,
        "model": model,
        "llm_fn": llm_fn,
    }
    try:
        return _GRAPH.invoke(state)
    except Exception as e:  # 图本身跑崩的最后兜底
        state["error"] = f"审查流程异常：{e}"
        return state
