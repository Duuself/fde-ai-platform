"""REPORT-5 · LLM 生成报告叙述

设计要点（对应 Step 3 R3 任务拆解）：
- 把结构化指标（KPI + 关键表前几行）喂给 DeepSeek，生成一段中文叙述
- 模型走 core.llm.chat（V3 主力 / R1 推理，可插拔）；无 Key 时自动 mock
- 叙述只是"锦上添花"：即使 LLM 失败，指标和图表照常出，报告依然可用
"""
from __future__ import annotations

from typing import Any, Dict, List

from core.llm import chat


def _summarize(report: Dict[str, Any], max_rows: int = 3) -> str:
    lines = []
    lines.append("【核心指标】")
    for k in report.get("kpis", []):
        lines.append(f"- {k['label']}：{k['display']}")
    for t in report.get("tables", []):
        lines.append(f"\n【{t['title']}】")
        rows = t.get("rows", [])[:max_rows]
        if not rows:
            lines.append("- （无数据）")
            continue
        cols = t.get("columns", [])
        for r in rows:
            cells = "，".join(f"{c}={r.get(c)}" for c in cols)
            lines.append(f"- {cells}")
    return "\n".join(lines)


def generate_narrative(report: Dict[str, Any], model: str = "v3") -> str:
    """根据报告结构化数据，生成一段中文叙述文本。"""
    brief = _summarize(report)
    prompt = (
        f"你是一名资深业务分析师。以下是一份《{report.get('name','业务')}》的"
        f"结构化数据摘要，请据此写一段 3-5 句的中文经营分析，"
        f"点出亮点与值得关注的点，语气专业、口语化、不要编造数字：\n\n"
        f"{brief}\n\n请直接输出分析段落，不要加标题。"
    )
    return chat(prompt, model=model)
