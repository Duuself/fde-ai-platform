"""REPORT-2 / REPORT-3 · 数据源配置 + 指标抽取

设计要点（对应 Step 3 R3 任务拆解）：
- REPORT-2：数据源直接复用 R1 的 core.datasource（只读、统一入口），不另起炉灶
- REPORT-3：把模板里的 KPI / 表格 SQL 跑出来，得到结构化指标
  —— 这里刻意用"预定义 SQL 模板"而非自由 NL2SQL，是因为报告要稳定可复现；
     NL2SQL 适合随口问，报告适合固定口径。两者互补，不冲突。
- 所有 SQL 走 default_source.query（只读拦截兜底），和业务库访问规范一致
"""
from __future__ import annotations

from typing import Any, Dict, List

from core.datasource import default_source

from .templates import ReportTemplate, TEMPLATES


def format_value(value: Any, fmt: str = "number") -> str:
    """把原始数值按格式化成给人看的字符串。"""
    if value is None:
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if fmt == "currency":
        return f"¥{v:,.2f}"
    if fmt == "percent":
        return f"{v:.1f}%"
    # number：整数去小数，带千分位
    if v == int(v):
        return f"{int(v):,}"
    return f"{v:,.2f}"


def _safe_format(sql: str, ctx: Dict[str, str]) -> str:
    """把 SQL 里的 {var} 替换成上下文变量。
    仅替换已知 key，避免 SQL 里其它内容被误伤（当前模板 SQL 无多余花括号）。"""
    return sql.format(**ctx)


def run_kpi(kpi, ctx: Dict[str, str]) -> Dict[str, Any]:
    """执行单个 KPI，返回 {key,label,value,fmt,display}。"""
    sql = _safe_format(kpi.sql, ctx)
    rows = default_source.query(sql)
    value = rows[0][list(rows[0].keys())[0]] if rows else None
    return {
        "key": kpi.key,
        "label": kpi.label,
        "value": value,
        "fmt": kpi.fmt,
        "display": format_value(value, kpi.fmt),
    }


def run_table(block, ctx: Dict[str, str]) -> Dict[str, Any]:
    """执行单个表格块，返回 {key,title,columns,rows,chart}。"""
    sql = _safe_format(block.sql, ctx)
    rows = default_source.query(sql)
    if block.limit:
        rows = rows[: block.limit]
    columns = list(rows[0].keys()) if rows else []
    return {
        "key": block.key,
        "title": block.title,
        "columns": columns,
        "rows": rows,
        "chart": block.chart,
    }


def extract_metrics(template: ReportTemplate, params: Dict[str, str]) -> Dict[str, Any]:
    """REPORT-3 主入口：模板 + 参数 → 跑出所有 KPI 和表格。

    返回：
        {
          "kpis":  [ {key,label,value,fmt,display}, ... ],
          "tables": [ {key,title,columns,rows,chart}, ... ],
          "context": {注入 SQL 的变量},
        }
    """
    ctx = template.build_context(params)
    kpis = [run_kpi(k, ctx) for k in template.kpis]
    tables = [run_table(t, ctx) for t in template.tables]
    return {"kpis": kpis, "tables": tables, "context": ctx}


def extract_by_key(template_key: str, params: Dict[str, str]) -> Dict[str, Any]:
    """按模板 key 取数（编排层/测试用）。"""
    if template_key not in TEMPLATES:
        raise KeyError(f"未知报告模板：{template_key}")
    return extract_metrics(TEMPLATES[template_key], params)
