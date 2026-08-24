"""R3 · 智能报告生成 Agent 包

编排层：把"模板 → 取数 → 分析 → 图表 → 叙述"串成一站式 build_report()。
页面（pages/3_report.py）和测试都只调 build_report / list_templates，不碰内部细节。

模块分工：
    templates.py  REPORT-1 报告类型与模板（口径外置）
    metrics.py    REPORT-2/3 数据源配置 + 指标抽取（复用 core.datasource）
    analysis.py   REPORT-4 趋势与异常分析
    charts.py     REPORT-6 图表生成（matplotlib → base64）
    narrative.py  REPORT-5 LLM 生成叙述
    exporter.py   REPORT-7 导出 HTML / PDF / Word
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from .templates import TEMPLATES, list_templates
from .metrics import extract_metrics, format_value
from .analysis import trend_summary, detect_anomalies
from .charts import render_chart
from .narrative import generate_narrative


def build_report(template_key: str, params: Dict[str, str] | None = None,
                 with_narrative: bool = True,
                 narrative_model: str = "v3") -> Dict[str, Any]:
    """R3 一站式：给定模板 key + 参数 → 产出完整报告数据结构。

    返回结构（供前端 / 导出直接消费）：
        {
          template_key, name, params, generated_at,
          kpis:  [{key,label,value,fmt,display}, ...],
          tables: [{key,title,columns,rows,chart,chart_png}, ...],
          analyses: {表key: {trend, anomalies}},
          narrative: str,
          context: {注入 SQL 的变量},
        }
    """
    params = params or {}
    if template_key not in TEMPLATES:
        raise KeyError(f"未知报告模板：{template_key}")
    template = TEMPLATES[template_key]

    # REPORT-2/3：取数
    data = extract_metrics(template, params)

    # REPORT-4：趋势 + 异常（仅对带 line 图的时序表做）
    analyses: Dict[str, Any] = {}
    for t in data["tables"]:
        if t["chart"] == "line" and t["rows"]:
            analyses[t["key"]] = {
                "trend": trend_summary(t["rows"]),
                "anomalies": detect_anomalies(t["rows"]),
            }

    # REPORT-6：为每个带图表的表生成 base64 图
    for t in data["tables"]:
        if t["chart"] and t["rows"] and t["columns"]:
            # 折线/柱：第一列作 x，第二列作 y；饼：同
            x_col, y_col = t["columns"][0], t["columns"][1]
            t["chart_png"] = render_chart(t["chart"], t["rows"], x_col, y_col, t["title"])
        else:
            t["chart_png"] = ""

    # 组装报告
    report: Dict[str, Any] = {
        "template_key": template_key,
        "name": template.name,
        "params": params,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "kpis": data["kpis"],
        "tables": data["tables"],
        "analyses": analyses,
        "narrative": "",
        "context": data["context"],
    }

    # REPORT-5：LLM 叙述（即使失败也不影响报告其余部分）
    if with_narrative:
        try:
            report["narrative"] = generate_narrative(report, model=narrative_model)
        except Exception as e:  # noqa: BLE001
            report["narrative"] = f"（叙述生成失败：{e}）"

    return report


__all__ = [
    "build_report", "list_templates", "TEMPLATES",
    "extract_metrics", "format_value",
    "trend_summary", "detect_anomalies",
]
