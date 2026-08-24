"""R3 · 指标抽取 + 格式化 测试（REPORT-2/3 + 工具）"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.report_agent.metrics import extract_by_key, format_value
from agents.report_agent.templates import list_templates


def test_format_value():
    assert format_value(1234.5, "currency") == "¥1,234.50"
    assert format_value(1000, "number") == "1,000"
    assert format_value(12.345, "percent") == "12.3%"
    assert format_value(None, "number") == "—"


def test_monthly_extract_has_data():
    rep = extract_by_key("monthly", {"month": "2026-07"})
    # KPI 应有 5 个且都有值
    assert len(rep["kpis"]) == 5
    for k in rep["kpis"]:
        assert k["value"] is not None
        assert k["display"] != "—"
    # 表格应有 4 个，且 TOP 产品 / 趋势表应有行
    assert len(rep["tables"]) == 4
    top = next(t for t in rep["tables"] if t["key"] == "top_products")
    assert len(top["rows"]) > 0
    trend = next(t for t in rep["tables"] if t["key"] == "daily_trend")
    assert len(trend["rows"]) > 0
    # 月份左闭右开：context 应为 2026-07-01 ~ 2026-08-01
    assert rep["context"]["month_start"] == "2026-07-01"
    assert rep["context"]["month_end"] == "2026-08-01"


def test_inventory_extract():
    rep = extract_by_key("inventory", {})
    assert len(rep["kpis"]) == 3
    low = next(t for t in rep["tables"] if t["key"] == "low_stock")
    assert "rows" in low


def test_list_templates_shape():
    ts = list_templates()
    keys = {t["key"] for t in ts}
    assert {"monthly", "weekly", "inventory"} <= keys
    # 月报应带 month 参数
    monthly = next(t for t in ts if t["key"] == "monthly")
    assert any(p["name"] == "month" for p in monthly["params"])
