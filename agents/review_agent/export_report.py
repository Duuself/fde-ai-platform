"""R5 REVIEW-7 · 审查报告导出 —— 复用 R3 报告导出底座。

设计理由（复用纪律）：
- 报告「长什么样」（HTML 内嵌图 / PDF / Word）的渲染逻辑 R3 已经写透
  （`report_agent.exporter`），R5 不该重写一遍——只负责把自己的数据结构
  （ReviewRun + ScoreResult）**映射成 R3 exporter 认的 report dict**，再交出去。
- 导出器对依赖是懒加载（reportlab / python-docx 只在调 PDF/Word 时才 import），
  HTML 零依赖最稳，PDF/Word 缺失也只是那一格式不可用，不影响整体。

report dict 约定（与 R3 exporter 对齐）：
  { name, generated_at, params, kpis:[{label,display}], tables:[{title,columns,rows,chart_png}], narrative }
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .parser import ParsedDoc
from .review import ReviewRun
from .score import ScoreResult

_SEV_CN = {"high": "高", "medium": "中", "low": "低"}


def _verdict(r) -> str:
    if r.manual:
        return "需人工"
    return "通过" if r.passed else "不通过"


def build_report_dict(
    run: ReviewRun,
    sr: ScoreResult,
    doc: Optional[ParsedDoc] = None,
) -> dict:
    """把一次审查结果 + 评分，组装成 R3 exporter 通用的 report dict。"""
    source = run.source_name or (doc.source_name if doc else "") or "未命名文档"

    kpis = [
        {"label": "合规评分", "display": f"{sr.score} 分"},
        {"label": "等级", "display": sr.grade},
        {"label": "自动通过", "display": str(sr.passed)},
        {"label": "自动不通过", "display": str(sr.failed)},
        {"label": "需人工复核", "display": str(sr.manual_rules)},
    ]

    columns = ["规则", "类别", "类型", "严重度", "结论", "命中", "原因", "修改建议"]
    rows = []
    for r in run.results:
        rows.append({
            "规则": r.name,
            "类别": r.category,
            "类型": r.check_type,
            "严重度": _SEV_CN.get(r.severity, r.severity),
            "结论": _verdict(r),
            "命中": r.hit or "-",
            "原因": r.reason,
            "修改建议": r.suggestion or "-",
        })

    # 叙述：总体结论 + 失败项要点
    lines = [
        f"本次共审查 {sr.total_rules} 条规则，自动通过 {sr.passed} 条、不通过 {sr.failed} 条，"
        f"{sr.manual_rules} 条需人工/LLM 复核。",
        f"合规评分 {sr.score} 分（等级：{sr.grade}）。",
    ]
    failed = [r for r in run.results if not r.manual and not r.passed]
    if failed:
        lines.append("不通过项摘要：")
        for r in failed:
            lines.append(f"  · 【{r.name}】（{_SEV_CN.get(r.severity, r.severity)}）{r.reason}；建议：{r.suggestion or '—'}")
    if sr.manual_rules:
        lines.append(f"另有 {sr.manual_rules} 项无法自动判定，已标记为「需人工」，请人工复核或启用 LLM 辅助。")
    narrative = "\n".join(lines)

    return {
        "name": f"智能审查报告 · {source}",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "params": {
            "source": source,
            "rules_total": sr.total_rules,
            "score": sr.score,
            "grade": sr.grade,
        },
        "kpis": kpis,
        "tables": [{
            "title": "逐条审查结果",
            "columns": columns,
            "rows": rows,
            "chart_png": "",
        }],
        "narrative": narrative,
    }


def export_review(
    run: ReviewRun,
    sr: ScoreResult,
    fmt: str = "html",
    path: str = "",
    doc: Optional[ParsedDoc] = None,
) -> str:
    """导出审查报告。fmt ∈ {html, pdf, word}；返回最终文件路径。"""
    from agents.report_agent.exporter import export_pdf, export_word, render_html

    report = build_report_dict(run, sr, doc)
    fmt = (fmt or "html").lower()
    if fmt == "html":
        if not path:
            path = "review_report.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_html(report))
        return path
    if fmt == "pdf":
        if not path:
            path = "review_report.pdf"
        return export_pdf(report, path)
    if fmt == "word":
        if not path:
            path = "review_report.docx"
        return export_word(report, path)
    raise ValueError(f"不支持的导出格式：{fmt}（可选 html/pdf/word）")
