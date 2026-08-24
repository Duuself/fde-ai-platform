"""R4 MON-7 · 归因分析 —— 指标超标时 LLM 生成「为什么偏离」解释。

设计要点（对应 Step 3 任务拆解）：
- 复用 core.llm（DeepSeek V3）生成自然语言归因；无 Key 自动走 mock，不烧钱也能跑通。
- **失败不影响主流程**：analyze() 内部吞掉一切异常（LLM 限流/网络抖动），
  返回 {ok:False, error} 而不是抛出，监控调度循环绝不会被它拖垮。
- 只在「超标(triggered)」时调 LLM；未超标 / 无数据走轻量模板，不浪费额度。
- analyze() 是纯函数式入口，frontend(MON-9) 点「归因」时按需调用；
  也提供 AttributionListener 可挂到调度器 on_evaluate（仅超标时触发，异常被吞）。
"""
from __future__ import annotations

from typing import Callable, Dict, Optional

from .compare import evaluate_metric, CompareResult
from .metric_store import get_metric
from .history_store import get_history
from core.llm import chat as _default_chat

SYSTEM_PROMPT = (
    "你是一名业务监控分析助手。用户会给你一个超标指标的名称、当前值、阈值、"
    "比较方向和最近若干次历史取值，请用简洁中文（不超过 120 字）指出可能的原因方向"
    "（如数据源问题、业务季节性、异常单据、统计口径变化等），并给出 1-2 条核查建议。"
    "不要编造具体数字，只做合理推断。"
)

# 比较方向 -> 中文
_DIR_ZH = {
    "above": "高于上限",
    "below": "低于底线",
    "equal": "等于",
    "not_equal": "不等于",
    "none": "无数据",
}


def _format_history(history: list) -> str:
    if not history:
        return "（无历史记录）"
    lines = []
    for r in history[-8:]:
        v = r["value"]
        tag = "无数据" if v is None else f"{v}"
        lines.append(f"  - {r['ts']}: {tag}（{'超标' if r['triggered'] else '正常'}）")
    return "\n".join(lines)


def build_prompt(metric: dict, result: CompareResult, history: list) -> str:
    """构造发给 LLM 的归因提示词。"""
    direction = _DIR_ZH.get(result.direction or "none", result.direction or "")
    prompt = (
        f"指标名称：{metric['name']}\n"
        f"当前值：{result.actual}\n"
        f"阈值：{result.threshold}（比较方式 {result.compare_type}，即{direction}即超标）\n"
        f"SQL 逻辑：{metric['sql_logic']}\n\n"
        f"最近取值历史：\n{_format_history(history)}\n\n"
        f"请分析该指标为何超标，并给出核查建议。"
    )
    return prompt


def analyze(
    metric_id: int,
    db_path: Optional[str] = None,
    source=None,
    model: str = "v3",
    history_limit: int = 10,
    llm_fn: Optional[Callable[..., str]] = None,
) -> Dict:
    """对单个指标做归因分析。

    返回 dict：
        {
          "analyzed": bool,    # 是否真的调用了 LLM
          "status":   str,     # triggered / no_data / ok / error
          "text":     str,     # 归因文本（触发时来自 LLM；无数据时为模板；其他为空）
          "error":    Optional[str],
        }
    任何异常都被吞，绝不抛出（保证监控主流程不被拖垮）。
    """
    try:
        m = get_metric(metric_id, db_path=db_path)
        if m is None:
            return {"analyzed": False, "status": "error", "text": "", "error": f"指标 {metric_id} 不存在"}

        res = evaluate_metric(metric_id, db_path=db_path, source=source)

        if res.actual is None:
            # 无数据：不调 LLM，给轻量模板
            return {
                "analyzed": False,
                "status": "no_data",
                "text": "本次未取到数值（无数据），可能数据源无匹配记录或字段为空，"
                        "建议检查取数 SQL 与数据更新时间。",
                "error": None,
            }

        if not res.triggered:
            return {"analyzed": False, "status": "ok", "text": "", "error": None}

        # 超标：调 LLM
        history = get_history(metric_id, limit=history_limit, db_path=db_path)
        prompt = build_prompt(m, res, history)
        fn = llm_fn or _default_chat
        text = fn(prompt, system=SYSTEM_PROMPT, model=model)
        return {"analyzed": True, "status": "triggered", "text": text or "", "error": None}
    except Exception as e:  # LLM 限流 / 网络抖动 / 解析失败 —— 一律降级
        return {"analyzed": False, "status": "error", "text": "", "error": str(e)[:200]}


class AttributionListener:
    """可挂到调度器 on_evaluate / add_listener 的归因监听者。

    仅当本次「超标」时才调 LLM；异常被吞，绝不拖垮调度主循环。
    触发结果（归因文本）通过 on_result(metric_id, text) 回调吐出（默认空操作）。
    """

    def __init__(self, db_path: Optional[str] = None, model: str = "v3",
                 source=None,
                 on_result: Optional[Callable[[int, str], None]] = None):
        self.db_path = db_path
        self.model = model
        self.source = source
        self.on_result = on_result

    def handle(self, metric_id: int, result: CompareResult) -> None:
        if not result.triggered:
            return
        out = analyze(metric_id, db_path=self.db_path, source=self.source, model=self.model)
        if out.get("text") and self.on_result is not None:
            try:
                self.on_result(metric_id, out["text"])
            except Exception:
                pass
