"""REPORT-7 · 报告导出（HTML / PDF / Word）

设计要点（对应 Step 3 R3 任务拆解）：
- HTML：纯字符串拼装，图表用 base64 <img> 内嵌，零依赖、最稳
- PDF：reportlab 画 KPI + 表格 + 内嵌图表
- Word：python-docx 同理
- 三种导出共享同一份 report 数据结构（由 __init__.build_report 产出），互不影响
"""
from __future__ import annotations

import base64
from typing import Any, Dict


def _img_tag(b64: str) -> str:
    if not b64:
        return ""
    return f'<img src="data:image/png;base64,{b64}" style="max-width:560px;"/>'


def _tables_html(report: Dict[str, Any]) -> str:
    parts = []
    for t in report.get("tables", []):
        rows = t.get("rows", [])
        cols = t.get("columns", [])
        parts.append(f"<h3>{t['title']}</h3>")
        if t.get("chart"):
            parts.append(_img_tag(t.get("chart_png", "")))
        if not rows:
            parts.append("<p>（无数据）</p>")
            continue
        parts.append("<table border='1' cellspacing='0' cellpadding='4'>")
        parts.append("<tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr>")
        for r in rows:
            parts.append("<tr>" + "".join(f"<td>{r.get(c, '')}</td>" for c in cols) + "</tr>")
        parts.append("</table>")
    return "\n".join(parts)


def render_html(report: Dict[str, Any]) -> str:
    """导出为自包含 HTML（图表内嵌 base64，可直接双击打开 / 微信发送）。"""
    kpis = "".join(
        f"<div style='display:inline-block;min-width:140px;margin:8px;padding:12px;"
        f"border:1px solid #ddd;border-radius:8px;'>"
        f"<div style='color:#888;font-size:12px;'>{k['label']}</div>"
        f"<div style='font-size:20px;font-weight:bold;'>{k['display']}</div></div>"
        for k in report.get("kpis", [])
    )
    narrative = report.get("narrative") or "（未生成叙述）"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{report.get('name','业务报告')}</title></head>
<body style="font-family:'Microsoft YaHei',sans-serif;max-width:900px;margin:auto;padding:24px;">
<h1>{report.get('name','业务报告')}</h1>
<p style="color:#888;">生成时间：{report.get('generated_at','')} ｜ 参数：{report.get('params',{})}</p>
<h2>核心指标</h2>
<div>{kpis}</div>
<h2>数据明细</h2>
{_tables_html(report)}
<h2>经营分析</h2>
<p>{narrative}</p>
</body></html>"""


def export_pdf(report: Dict[str, Any], path: str) -> str:
    """导出为 PDF（reportlab）。返回文件路径。"""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image,
    )
    from reportlab.lib import colors

    doc = SimpleDocTemplate(path, pagesize=A4)
    styles = getSampleStyleSheet()
    cn = ParagraphStyle("cn", parent=styles["Normal"], fontName="Helvetica")
    story = []
    story.append(Paragraph(report.get("name", "业务报告"), styles["Title"]))
    story.append(Paragraph(
        f"生成时间：{report.get('generated_at','')} ｜ 参数：{report.get('params',{})}",
        styles["Normal"]))
    story.append(Spacer(1, 12))

    kpi_rows = [[k["label"], k["display"]] for k in report.get("kpis", [])]
    if kpi_rows:
        t = Table(kpi_rows, colWidths=[220, 160])
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (0, -1), colors.lightgrey),
        ]))
        story.append(t)
        story.append(Spacer(1, 12))

    for tb in report.get("tables", []):
        story.append(Paragraph(tb["title"], styles["Heading3"]))
        png = tb.get("chart_png")
        if png:
            img_data = base64.b64decode(png)
            import io
            story.append(Image(io.BytesIO(img_data), width=460, height=250))
        rows = tb.get("rows", [])
        cols = tb.get("columns", [])
        if rows:
            data = [cols] + [[r.get(c, "") for c in cols] for r in rows]
            tbl = Table(data, repeatRows=1)
            tbl.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ]))
            story.append(tbl)
        story.append(Spacer(1, 10))

    narrative = report.get("narrative") or "（未生成叙述）"
    story.append(Paragraph("经营分析", styles["Heading2"]))
    story.append(Paragraph(narrative, cn))

    doc.build(story)
    return path


def export_word(report: Dict[str, Any], path: str) -> str:
    """导出为 Word（python-docx）。返回文件路径。"""
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.add_heading(report.get("name", "业务报告"), level=0)
    doc.add_paragraph(
        f"生成时间：{report.get('generated_at','')} ｜ 参数：{report.get('params',{})}")

    doc.add_heading("核心指标", level=1)
    for k in report.get("kpis", []):
        doc.add_paragraph(f"{k['label']}：{k['display']}")

    for tb in report.get("tables", []):
        doc.add_heading(tb["title"], level=1)
        png = tb.get("chart_png")
        if png:
            import io
            doc.add_picture(io.BytesIO(base64.b64decode(png)), width=Pt(380))
        rows = tb.get("rows", [])
        cols = tb.get("columns", [])
        if rows:
            table = doc.add_table(rows=1, cols=len(cols))
            table.style = "Light Grid Accent 1"
            hdr = table.rows[0].cells
            for i, c in enumerate(cols):
                hdr[i].text = str(c)
            for r in rows:
                cells = table.add_row().cells
                for i, c in enumerate(cols):
                    cells[i].text = str(r.get(c, ""))

    doc.add_heading("经营分析", level=1)
    doc.add_paragraph(report.get("narrative") or "（未生成叙述）")

    doc.save(path)
    return path
