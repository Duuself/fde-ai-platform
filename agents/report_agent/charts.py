"""REPORT-6 · 图表生成（matplotlib → base64 PNG）

设计要点（对应 Step 3 R3 任务拆解）：
- 三种图：bar（柱）/ line（折线）/ pie（饼），覆盖报告里 90% 的可视化需求
- 输出 base64 字符串，前端 <img> 直接渲染，PDF/Word 导出也能内嵌，零临时文件
- 中文显示：优先用系统 CJK 字体（SimHei / Microsoft YaHei），没有就降级（可能方块）
"""
from __future__ import annotations

import base64
import io
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")  # 无界面环境必须
import matplotlib.pyplot as plt

# 尽量让中文不乱码；顺序靠前的优先
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "PingFang SC", "Arial"]
plt.rcParams["axes.unicode_minus"] = False  # 负号正常显示


def _fig_to_base64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=110)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _xy(rows: List[Dict[str, Any]], x_col: str, y_col: str):
    xs, ys = [], []
    for r in rows:
        x = r.get(x_col)
        y = r.get(y_col)
        if x is None or y is None:
            continue
        try:
            ys.append(float(y))
            xs.append(str(x))
        except (TypeError, ValueError):
            continue
    return xs, ys


def make_bar(rows: List[Dict[str, Any]], x_col: str, y_col: str,
             title: str = "") -> str:
    xs, ys = _xy(rows, x_col, y_col)
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.bar(xs, ys, color="#4C78A8")
    ax.set_title(title)
    ax.set_ylabel(y_col)
    plt.xticks(rotation=30, ha="right")
    fig.tight_layout()
    return _fig_to_base64(fig)


def make_line(rows: List[Dict[str, Any]], x_col: str, y_col: str,
              title: str = "") -> str:
    xs, ys = _xy(rows, x_col, y_col)
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.plot(xs, ys, marker="o", color="#F58518", linewidth=1.8)
    ax.set_title(title)
    ax.set_ylabel(y_col)
    plt.xticks(rotation=45, ha="right")
    fig.tight_layout()
    return _fig_to_base64(fig)


def make_pie(rows: List[Dict[str, Any]], x_col: str, y_col: str,
             title: str = "") -> str:
    xs, ys = _xy(rows, x_col, y_col)
    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    ax.pie(ys, labels=xs, autopct="%1.1f%%", startangle=90)
    ax.set_title(title)
    ax.axis("equal")
    fig.tight_layout()
    return _fig_to_base64(fig)


def render_chart(chart_type: str, rows: List[Dict[str, Any]],
                 x_col: str, y_col: str, title: str = "") -> str:
    """按 chart 类型分派；不支持的类型返回空串（上层跳过即可）。"""
    if not chart_type:
        return ""
    if chart_type == "bar":
        return make_bar(rows, x_col, y_col, title)
    if chart_type == "line":
        return make_line(rows, x_col, y_col, title)
    if chart_type == "pie":
        return make_pie(rows, x_col, y_col, title)
    return ""
