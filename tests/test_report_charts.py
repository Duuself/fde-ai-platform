"""R3 · 图表生成 测试（REPORT-6，验证 base64 非空且可解码）"""
from __future__ import annotations

import sys
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.report_agent.charts import render_chart, make_bar, make_line, make_pie


def test_bar():
    rows = [{"产品": "A", "销售额": 100}, {"产品": "B", "销售额": 200}]
    b64 = render_chart("bar", rows, "产品", "销售额", "测试")
    assert b64
    base64.b64decode(b64)  # 能解码即有效 PNG


def test_line():
    rows = [{"日期": "2026-07-01", "销售额": 100}, {"日期": "2026-07-02", "销售额": 150}]
    b64 = render_chart("line", rows, "日期", "销售额")
    assert b64 and base64.b64decode(b64)


def test_pie():
    rows = [{"品类": "手机", "销售额": 300}, {"品类": "平板", "销售额": 100}]
    b64 = render_chart("pie", rows, "品类", "销售额")
    assert b64 and base64.b64decode(b64)


def test_no_chart_returns_empty():
    assert render_chart("", [], "x", "y") == ""
    assert render_chart("unknown", [], "x", "y") == ""
