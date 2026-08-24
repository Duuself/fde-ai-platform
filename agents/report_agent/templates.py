"""REPORT-1 · 报告类型与模板定义

设计要点（对应 Step 3 R3 任务拆解）：
- 把"报告长什么样"全部外置成模板，新增一种报告只加一段配置、不动业务代码
- 和 R4 监控的「指标 sql_logic 外置」是同一个思路：业务规则集中、可调、可审计
- SQL 里的日期变量用 {month_start}/{month_end} 这类占位符，由 build_context 注入
  —— 延续 NL2SQL 的"月份左闭右开"纪律（>= 月初 AND < 次月初），避免漏月末当天

本文件只定义"模板"，真正的取数在 metrics.py，图表在 charts.py，导出在 exporter.py。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List


@dataclass
class ParamSpec:
    """UI 需要的参数说明（前端据此动态渲染输入控件）。"""
    name: str
    label: str
    kind: str = "month_select"   # month_select | date
    default: str = ""
    options: List[str] = field(default_factory=list)


@dataclass
class KPI:
    """单个指标卡：一条返回标量的 SQL。"""
    key: str
    label: str
    sql: str
    fmt: str = "number"          # number | currency | percent


@dataclass
class TableBlock:
    """一个数据表（可选附图）。"""
    key: str
    title: str
    sql: str
    chart: str = ""              # bar | line | pie | ""
    limit: int = 0               # 0 表示不限制行数


@dataclass
class ReportTemplate:
    key: str
    name: str
    description: str
    params: List[ParamSpec]
    kpis: List[KPI]
    tables: List[TableBlock]

    def build_context(self, params: Dict[str, str]) -> Dict[str, str]:
        """把 UI 传入的参数，翻译成 SQL 里用的日期/其它变量。"""
        raise NotImplementedError


# ────────────────────────────────────────────────────────────
# 工具：月份 → 左闭右开区间
# ────────────────────────────────────────────────────────────
def _next_month_first(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    if m == 12:
        y, m = y + 1, 1
    else:
        m += 1
    return f"{y:04d}-{m:02d}-01"


def _add_days(ymd: str, days: int) -> str:
    d = date.fromisoformat(ymd) + timedelta(days=days)
    return d.isoformat()


# 销售额口径（净销售额 = 排除已退款），供多模板复用，统一写死避免各处方言漂移
_SALES_JOIN = (
    "orders o JOIN order_items oi ON o.order_id = oi.order_id"
)
_SALES_EXPR = "oi.quantity * oi.unit_price"


# ────────────────────────────────────────────────────────────
# 模板 1：月度经营月报
# ────────────────────────────────────────────────────────────
class MonthlyReport(ReportTemplate):
    def __init__(self) -> None:
        super().__init__(
            key="monthly",
            name="📅 月度经营月报",
            description="按月汇总净销售额、订单、退款、客单价，并给出 TOP 产品 / 品类 / 区域 / 每日趋势。",
            params=[
                ParamSpec(
                    name="month", label="统计月份", kind="month_select",
                    default="2026-07",
                    options=["2026-05", "2026-06", "2026-07", "2026-08"],
                )
            ],
            kpis=[
                KPI("net_sales", "净销售额",
                    f"SELECT COALESCE(ROUND(SUM({_SALES_EXPR}),2),0) "
                    f"FROM {_SALES_JOIN} "
                    f"WHERE o.order_date >= '{{month_start}}' AND o.order_date < '{{month_end}}' "
                    f"AND o.status <> '已退款'",
                    fmt="currency"),
                KPI("valid_orders", "有效订单数",
                    "SELECT COUNT(*) FROM orders "
                    "WHERE order_date >= '{month_start}' AND order_date < '{month_end}' "
                    "AND status <> '已退款'",
                    fmt="number"),
                KPI("refund_orders", "退款订单数",
                    "SELECT COUNT(*) FROM orders "
                    "WHERE order_date >= '{month_start}' AND order_date < '{month_end}' "
                    "AND status = '已退款'",
                    fmt="number"),
                KPI("avg_order_value", "客单价",
                    "SELECT ROUND("
                    f"(SELECT COALESCE(SUM({_SALES_EXPR}),0) FROM {_SALES_JOIN} "
                    "WHERE o.order_date >= '{month_start}' AND o.order_date < '{month_end}' "
                    "AND o.status <> '已退款')"
                    "/ NULLIF((SELECT COUNT(*) FROM orders "
                    "WHERE order_date >= '{month_start}' AND order_date < '{month_end}' "
                    "AND status <> '已退款'), 0), 2)",
                    fmt="currency"),
                KPI("vip_customers", "VIP 客户数",
                    "SELECT COUNT(*) FROM customers WHERE level = 'VIP'",
                    fmt="number"),
            ],
            tables=[
                TableBlock("top_products", "TOP5 产品（按净销售额）",
                    f"SELECT p.prod_name AS 产品, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} JOIN products p ON oi.prod_id = p.prod_id "
                    f"WHERE o.order_date >= '{{month_start}}' AND o.order_date < '{{month_end}}' "
                    f"AND o.status <> '已退款' "
                    f"GROUP BY p.prod_name ORDER BY 销售额 DESC LIMIT 5",
                    chart="bar", limit=5),
                TableBlock("category_share", "各品类销售额占比",
                    f"SELECT p.category AS 品类, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} JOIN products p ON oi.prod_id = p.prod_id "
                    f"WHERE o.order_date >= '{{month_start}}' AND o.order_date < '{{month_end}}' "
                    f"AND o.status <> '已退款' "
                    f"GROUP BY p.category ORDER BY 销售额 DESC",
                    chart="pie"),
                TableBlock("daily_trend", "每日销售趋势",
                    f"SELECT o.order_date AS 日期, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} "
                    f"WHERE o.order_date >= '{{month_start}}' AND o.order_date < '{{month_end}}' "
                    f"AND o.status <> '已退款' "
                    f"GROUP BY o.order_date ORDER BY o.order_date",
                    chart="line"),
                TableBlock("region_dist", "区域销售分布",
                    f"SELECT c.region AS 区域, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} JOIN customers c ON o.cust_id = c.cust_id "
                    f"WHERE o.order_date >= '{{month_start}}' AND o.order_date < '{{month_end}}' "
                    f"AND o.status <> '已退款' "
                    f"GROUP BY c.region ORDER BY 销售额 DESC",
                    chart="bar"),
            ],
        )

    def build_context(self, params: Dict[str, str]) -> Dict[str, str]:
        ym = params.get("month", "2026-07")
        return {"month_start": ym + "-01", "month_end": _next_month_first(ym)}


# ────────────────────────────────────────────────────────────
# 模板 2：周报（最近 7 天窗口）
# ────────────────────────────────────────────────────────────
class WeeklyReport(ReportTemplate):
    def __init__(self) -> None:
        super().__init__(
            key="weekly",
            name="🗓️ 周经营快报",
            description="按 7 天窗口汇总销售情况，适合周会复盘。",
            params=[
                ParamSpec(name="week_start", label="起始日期", kind="date",
                          default="2026-08-01")
            ],
            kpis=[
                KPI("net_sales", "区间净销售额",
                    f"SELECT COALESCE(ROUND(SUM({_SALES_EXPR}),2),0) FROM {_SALES_JOIN} "
                    f"WHERE o.order_date >= '{{start}}' AND o.order_date < '{{end}}' "
                    f"AND o.status <> '已退款'",
                    fmt="currency"),
                KPI("valid_orders", "有效订单数",
                    "SELECT COUNT(*) FROM orders "
                    "WHERE order_date >= '{start}' AND order_date < '{end}' "
                    "AND status <> '已退款'",
                    fmt="number"),
                KPI("avg_order_value", "客单价",
                    "SELECT ROUND("
                    f"(SELECT COALESCE(SUM({_SALES_EXPR}),0) FROM {_SALES_JOIN} "
                    "WHERE o.order_date >= '{start}' AND o.order_date < '{end}' "
                    "AND o.status <> '已退款')"
                    "/ NULLIF((SELECT COUNT(*) FROM orders "
                    "WHERE order_date >= '{start}' AND o.order_date < '{end}' "
                    "AND status <> '已退款'), 0), 2)",
                    fmt="currency"),
            ],
            tables=[
                TableBlock("daily_trend", "每日销售趋势",
                    f"SELECT o.order_date AS 日期, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} "
                    f"WHERE o.order_date >= '{{start}}' AND o.order_date < '{{end}}' "
                    f"AND o.status <> '已退款' GROUP BY o.order_date ORDER BY o.order_date",
                    chart="line"),
                TableBlock("top_products", "TOP5 产品",
                    f"SELECT p.prod_name AS 产品, ROUND(SUM({_SALES_EXPR}),2) AS 销售额 "
                    f"FROM {_SALES_JOIN} JOIN products p ON oi.prod_id = p.prod_id "
                    f"WHERE o.order_date >= '{{start}}' AND o.order_date < '{{end}}' "
                    f"AND o.status <> '已退款' GROUP BY p.prod_name ORDER BY 销售额 DESC LIMIT 5",
                    chart="bar", limit=5),
            ],
        )

    def build_context(self, params: Dict[str, str]) -> Dict[str, str]:
        start = params.get("week_start", "2026-08-01")
        return {"start": start, "end": _add_days(start, 7)}


# ────────────────────────────────────────────────────────────
# 模板 3：库存预警专项
# ────────────────────────────────────────────────────────────
class InventoryReport(ReportTemplate):
    def __init__(self) -> None:
        super().__init__(
            key="inventory",
            name="📦 库存预警专项",
            description="按产品汇总总库存，标记低库存（<50）与零库存风险，并给出品类库存分布。",
            params=[],
            kpis=[
                KPI("total_stock", "总库存量",
                    "SELECT COALESCE(SUM(stock_qty),0) FROM inventory",
                    fmt="number"),
                KPI("low_stock_skus", "低库存 SKU 数（<50）",
                    "SELECT COUNT(*) FROM ("
                    "SELECT prod_id FROM inventory GROUP BY prod_id "
                    "HAVING SUM(stock_qty) < 50)",
                    fmt="number"),
                KPI("zero_stock_skus", "零库存 SKU 数",
                    "SELECT COUNT(*) FROM ("
                    "SELECT prod_id FROM inventory GROUP BY prod_id "
                    "HAVING SUM(stock_qty) = 0)",
                    fmt="number"),
            ],
            tables=[
                TableBlock("low_stock", "低库存清单（<50，按库存升序）",
                    "SELECT p.prod_name AS 产品, p.category AS 品类, "
                    "SUM(i.stock_qty) AS 总库存 "
                    "FROM inventory i JOIN products p ON i.prod_id = p.prod_id "
                    "GROUP BY i.prod_id HAVING 总库存 < 50 ORDER BY 总库存 ASC",
                    chart="bar"),
                TableBlock("category_stock", "各品类总库存",
                    "SELECT p.category AS 品类, SUM(i.stock_qty) AS 总库存 "
                    "FROM inventory i JOIN products p ON i.prod_id = p.prod_id "
                    "GROUP BY p.category ORDER BY 总库存 DESC",
                    chart="bar"),
            ],
        )

    def build_context(self, params: Dict[str, str]) -> Dict[str, str]:
        return {}


# ── 模板注册表：前端/编排层据此列出可用报告 ──
TEMPLATES: Dict[str, ReportTemplate] = {
    t.key: t for t in [MonthlyReport(), WeeklyReport(), InventoryReport()]
}


def list_templates() -> List[dict]:
    """给前端用的模板清单（不含 SQL 细节）。"""
    return [
        {"key": t.key, "name": t.name, "description": t.description,
         "params": [{"name": p.name, "label": p.label, "kind": p.kind,
                     "default": p.default, "options": p.options}
                    for p in t.params]}
        for t in TEMPLATES.values()
    ]
