"""R4 MON-3（增强）· 监控求值流水线 —— 把调度器主循环里的「一次指标求值」显式画成 LangGraph。

为什么把主循环迁到图：
- 原先 _run_once 是一段顺序过程：计算 → 告警(on_evaluate) → 落历史(内置) → 联动审查(监听者)。
  逻辑是对的，但"谁先谁后、哪些只在超标时跑、出错会不会拖垮主循环"全藏在代码里。
- 现在用 StateGraph 显式表达：
      START → evaluate → alert → history ─┬(triggered 且挂了 linker)→ linkage → extras → END
                                          └(否则)────────────────────────→ extras → END
  - 每个副作用是一个节点，单一职责、可被单独测试/替换；
  - 联动审查用「条件边」表达"超标才审查关联单据"，意图一目了然；
  - 节点内一律 try/except 吞异常，保证图执行绝不抛出（沿用 MON-7 归因同一条纪律）。

注意：线程调度循环（按 freq 周期触发、daemon 线程）仍在 MonitorScheduler 里，本图只负责
「单次求值」的编排，二者职责清晰分离——图负责"做什么"，循环负责"什么时候做"。
"""
from __future__ import annotations

from typing import Any, Callable, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from .compare import CompareResult, evaluate_metric
from .history_store import HistoryRecorder
from .linkage import ReviewLinker


class MonitorPipelineState(TypedDict, total=False):
    """单次监控求值流水线的状态（全部字段可选，便于 LangGraph 增量更新）。"""

    metric_id: int
    db_path: Optional[str]
    source: Any
    result: Optional[CompareResult]          # evaluate 产出
    on_evaluate: Optional[Callable[[int, CompareResult], None]]   # 告警回调（MON-5）
    history_recorder: Optional[HistoryRecorder]                  # 内置落历史（MON-8）
    review_linker: Optional[ReviewLinker]                        # 监控↔审查联动（R5）
    extra_listeners: List[Callable[[int, CompareResult], None]]  # 用户扩展监听者
    error: Optional[str]


# ── 节点（每个副作用单一职责，异常各自吞掉）──
def _evaluate(state: MonitorPipelineState) -> dict:
    try:
        res = evaluate_metric(
            state["metric_id"], db_path=state.get("db_path"), source=state.get("source")
        )
    except Exception as e:  # 取数/比对失败：标记 error，下游节点读到 result=None 自动空转
        return {"result": None, "error": str(e)[:200]}
    return {"result": res}


def _alert(state: MonitorPipelineState) -> dict:
    cb = state.get("on_evaluate")
    res = state.get("result")
    if cb is not None and res is not None:
        try:
            cb(state["metric_id"], res)
        except Exception:
            pass
    return {}


def _history(state: MonitorPipelineState) -> dict:
    rec = state.get("history_recorder")
    res = state.get("result")
    if rec is not None and res is not None:
        try:
            rec.handle(state["metric_id"], res)
        except Exception:
            pass
    return {}


def _should_link(state: MonitorPipelineState) -> str:
    """条件边：仅当指标达标超标 且 挂了联动器 时才走联动审查。"""
    res = state.get("result")
    linker = state.get("review_linker")
    if res is not None and res.triggered and linker is not None:
        return "link"
    return "skip"


def _linkage(state: MonitorPipelineState) -> dict:
    linker = state.get("review_linker")
    res = state.get("result")
    if linker is not None and res is not None:
        try:
            linker.handle(state["metric_id"], res)
        except Exception:
            pass
    return {}


def _extras(state: MonitorPipelineState) -> dict:
    """用户扩展监听者（外部通知/血缘等），与告警/历史/联动互不干扰。"""
    res = state.get("result")
    for cb in state.get("extra_listeners", []) or []:
        if res is not None:
            try:
                cb(state["metric_id"], res)
            except Exception:
                pass
    return {}


def build_pipeline_graph():
    """编译监控求值流水线 StateGraph。"""
    g = StateGraph(MonitorPipelineState)
    g.add_node("evaluate", _evaluate)
    g.add_node("alert", _alert)
    g.add_node("history", _history)
    g.add_node("linkage", _linkage)
    g.add_node("extras", _extras)

    g.add_edge(START, "evaluate")
    g.add_edge("evaluate", "alert")
    g.add_edge("alert", "history")
    g.add_conditional_edges(
        "history", _should_link, {"link": "linkage", "skip": "extras"}
    )
    g.add_edge("linkage", "extras")
    g.add_edge("extras", END)
    return g.compile()


def run_pipeline(
    metric_id: int,
    db_path: Optional[str] = None,
    source: Any = None,
    on_evaluate: Optional[Callable[[int, CompareResult], None]] = None,
    history_recorder: Optional[HistoryRecorder] = None,
    review_linker: Optional[ReviewLinker] = None,
    extra_listeners: Optional[List[Callable[[int, CompareResult], None]]] = None,
) -> dict:
    """跑一次指标求值流水线，返回最终状态（含 result / error）。"""
    state = {
        "metric_id": metric_id,
        "db_path": db_path,
        "source": source,
        "on_evaluate": on_evaluate,
        "history_recorder": history_recorder,
        "review_linker": review_linker,
        "extra_listeners": extra_listeners or [],
    }
    return build_pipeline_graph().invoke(state)
