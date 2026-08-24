"""R3 · 趋势与异常分析 测试（REPORT-4，纯函数，不依赖数据库）"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.report_agent.analysis import trend_summary, detect_anomalies


def test_trend_up():
    rows = [{"日期": f"2026-07-{i:02d}", "销售额": 100 + i} for i in range(1, 11)]
    r = trend_summary(rows)
    assert "上升" in r["direction"]
    assert r["pct_change"] > 0


def test_trend_flat():
    rows = [{"日期": f"d{i}", "销售额": 100} for i in range(1, 11)]
    r = trend_summary(rows)
    assert r["direction"] == "→ 持平"


def test_trend_insufficient():
    r = trend_summary([{"销售额": 1}])
    assert r["direction"] == "数据不足"


def test_anomaly_detect():
    rows = [{"日期": f"d{i}", "销售额": 100} for i in range(10)]
    rows[5]["销售额"] = 1000  # 明显离群
    anoms = detect_anomalies(rows)
    assert any(a["date"] == "d5" for a in anoms)


def test_anomaly_none():
    rows = [{"日期": f"d{i}", "销售额": 100} for i in range(10)]
    assert detect_anomalies(rows) == []
