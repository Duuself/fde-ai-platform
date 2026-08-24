"""NL2SQL-1 · Schema 提取（数据库结构说明书）
=========================================
对应 R1 子任务 NL2SQL-1：把 business.db 的表结构整理成「给大模型的说明书」。

这是 NL2SQL-2 写提示词的前提——模型必须先「看懂」库里有什么表、每个字段什么含义、
表之间怎么关联，才能把用户的大白话正确翻译成 SQL。

为什么需要「业务字典」（SCHEMA_SEMANTICS）？
- 数据库里只有冷冰冰的英文字段名：status、level、category……
- 模型不知道 status 取值是「已完成 / 已退款 / 处理中」，也不知道 category 有哪几类
- 我们手写一份中文语义注释 + 枚举值，叠加在真实表结构之上，模型才懂业务

注意：SCHEMA_SEMANTICS 的字段名必须与 data/init_db.py 的建表 DDL 完全一致；
      若以后改表结构，此处的中文注释需同步更新。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 让子模块脚本也能直接运行：把项目根目录加入搜索路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.datasource import DataSource

# ──────────────────────────────────────────────
# 业务语义字典（手写，给模型看的中文注释）
# ──────────────────────────────────────────────
SCHEMA_SEMANTICS = {
    "departments": {
        "label": "部门表",
        "desc": "公司内部的部门信息，如销售一部、市场部等。",
        "columns": {
            "dept_id":    {"label": "部门编号", "pk": True},
            "dept_name":  {"label": "部门名称"},
            "location":   {"label": "所在区域", "enum": "华东 / 华南 / 华北 / 总部"},
            "manager_id": {"label": "部门经理的员工编号", "fk": "employees.emp_id"},
        },
    },
    "employees": {
        "label": "员工表",
        "desc": "公司员工信息，每位员工归属一个部门，可负责多个订单。",
        "columns": {
            "emp_id":     {"label": "员工编号", "pk": True},
            "dept_id":    {"label": "所属部门编号", "fk": "departments.dept_id"},
            "name":       {"label": "姓名"},
            "position":   {"label": "岗位", "enum": "销售专员 / 销售经理 / 客户经理 / 运营专员"},
            "salary":     {"label": "月薪（元）"},
            "hire_date":  {"label": "入职日期（YYYY-MM-DD）"},
        },
    },
    "customers": {
        "label": "客户表",
        "desc": "下单客户信息，分 VIP 与普通两个等级。",
        "columns": {
            "cust_id":        {"label": "客户编号", "pk": True},
            "name":          {"label": "客户名称"},
            "region":        {"label": "所在区域", "enum": "华东 / 华南 / 华北 / 西南 / 东北"},
            "level":         {"label": "客户等级", "enum": "VIP / 普通"},
            "contact_phone": {"label": "联系电话"},
            "register_date": {"label": "注册日期（YYYY-MM-DD）"},
        },
    },
    "products": {
        "label": "产品表",
        "desc": "在售产品信息，含分类、售价、成本。",
        "columns": {
            "prod_id":     {"label": "产品编号", "pk": True},
            "prod_name":   {"label": "产品名称"},
            "category":    {"label": "产品分类", "enum": "手机 / 笔记本电脑 / 平板电脑 / 智能配件 / 家电"},
            "price":       {"label": "销售价格（元）"},
            "cost":        {"label": "成本（元）"},
            "create_date": {"label": "上架日期（YYYY-MM-DD）"},
        },
    },
    "orders": {
        "label": "订单表",
        "desc": "客户下的订单，关联客户与负责员工，含下单日期与状态。",
        "columns": {
            "order_id":   {"label": "订单编号", "pk": True},
            "cust_id":    {"label": "客户编号", "fk": "customers.cust_id"},
            "emp_id":     {"label": "负责员工编号", "fk": "employees.emp_id"},
            "order_date": {"label": "下单日期（YYYY-MM-DD）"},
            "status":     {"label": "订单状态", "enum": "已完成 / 已退款 / 处理中"},
        },
    },
    "order_items": {
        "label": "订单明细表",
        "desc": "订单里的具体商品行，把「订单」与「产品」解耦；行金额 = quantity * unit_price。",
        "columns": {
            "item_id":    {"label": "明细编号", "pk": True},
            "order_id":   {"label": "订单编号", "fk": "orders.order_id"},
            "prod_id":    {"label": "产品编号", "fk": "products.prod_id"},
            "quantity":   {"label": "购买数量"},
            "unit_price": {"label": "成交单价（元）"},
        },
    },
    "inventory": {
        "label": "库存表",
        "desc": "各产品在各仓库的库存数量。",
        "columns": {
            "inv_id":      {"label": "库存记录编号", "pk": True},
            "prod_id":     {"label": "产品编号", "fk": "products.prod_id"},
            "warehouse":   {"label": "仓库", "enum": "华东仓 / 华南仓 / 华北仓"},
            "stock_qty":   {"label": "库存数量"},
            "update_time": {"label": "更新日期（YYYY-MM-DD）"},
        },
    },
    "finances": {
        "label": "财务月度汇总表",
        "desc": "按部门和月份汇总的营收、成本、利润。",
        "columns": {
            "fin_id":  {"label": "记录编号", "pk": True},
            "month":   {"label": "月份（如 2026-07）"},
            "dept_id": {"label": "部门编号", "fk": "departments.dept_id"},
            "revenue": {"label": "营收（元）"},
            "cost":    {"label": "成本（元）"},
            "profit":  {"label": "利润（元）"},
        },
    },
}

# 辅助表（配置 / 日志）—— 列出但不供业务分析查询
AUX_TABLES = {
    "kb_documents": "知识库书目卡（R2 智能问答用，真实文档内容存于 ChromaDB）",
    "audit_rules":  "审查规则模板（R5 智能审查用）",
    "metrics":      "监控指标配置（R4 智能监控用）",
    "alert_log":    "告警记录（R4 智能监控写入的运行日志）",
}


class SchemaExtractor:
    """读取数据库真实结构，叠加业务语义，生成给大模型的说明书。"""

    def __init__(self, datasource: DataSource | None = None) -> None:
        self.ds = datasource or DataSource()

    # ---- 动态读取真实表结构 ----
    def _list_tables(self) -> list[str]:
        rows = self.ds.query(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        return [r["name"] for r in rows]

    def _columns(self, table: str) -> list[dict]:
        # PRAGMA table_info 返回 cid / name / type / notnull / dflt_value / pk
        return self.ds.query(f"PRAGMA table_info({table})")

    def _foreign_keys(self, table: str) -> list[dict]:
        # 返回 id / seq / table / from / to / on_update / on_delete / match
        return self.ds.query(f"PRAGMA foreign_key_list({table})")

    # ---- 生成给 LLM 的文本说明书 ----
    def to_prompt_text(self) -> str:
        lines: list[str] = []
        lines.append("# 数据库结构说明（business.db）")
        lines.append("")
        lines.append("## 一、可查询的业务数据表")
        lines.append("")

        real_tables = set(self._list_tables())
        for table, meta in SCHEMA_SEMANTICS.items():
            if table not in real_tables:
                continue
            lines.append(f"### {table}（{meta['label']}）")
            lines.append(f"描述：{meta['desc']}")
            lines.append("字段：")
            cols = {c["name"]: c for c in self._columns(table)}
            for col_name, col_meta in meta["columns"].items():
                col = cols.get(col_name, {})
                col_type = col.get("type", "")
                flag = " 主键" if col_meta.get("pk") else ""
                if "enum" in col_meta:
                    note = f"（枚举值：{col_meta['enum']}）"
                elif "fk" in col_meta:
                    note = f"（关联 {col_meta['fk']}）"
                else:
                    note = ""
                lines.append(f"- {col_name} {col_type}{flag} — {col_meta['label']}{note}")
            lines.append("")

        # 外键关系（动态读取，保证与库实际结构一致）
        lines.append("## 二、表之间的关联关系（外键，可用于 JOIN）")
        lines.append("")
        for table in SCHEMA_SEMANTICS:
            if table not in real_tables:
                continue
            for fk in self._foreign_keys(table):
                # fk['table'] 被引用表，fk['from'] 本表列，fk['to'] 引用表列
                lines.append(f"- {table}.{fk['from']} → {fk['table']}.{fk['to']}")
        lines.append("")

        # 辅助表提示
        lines.append("## 三、系统配置 / 日志表（不要用于业务数据分析查询）")
        lines.append("")
        for t, desc in AUX_TABLES.items():
            lines.append(f"- {t}：{desc}")
        lines.append("")
        return "\n".join(lines)

    # ---- 生成 JSON（便于调试 / 程序消费） ----
    def to_json(self) -> dict:
        result: dict = {"tables": [], "foreign_keys": [], "aux_tables": AUX_TABLES}
        real_tables = set(self._list_tables())
        for table, meta in SCHEMA_SEMANTICS.items():
            if table not in real_tables:
                continue
            cols = []
            for col_name, col_meta in meta["columns"].items():
                col = next((c for c in self._columns(table) if c["name"] == col_name), {})
                cols.append({
                    "name": col_name,
                    "type": col.get("type", ""),
                    "label": col_meta["label"],
                    "pk": col_meta.get("pk", False),
                    "enum": col_meta.get("enum"),
                    "fk": col_meta.get("fk"),
                })
            result["tables"].append({
                "name": table,
                "label": meta["label"],
                "desc": meta["desc"],
                "columns": cols,
            })
            for fk in self._foreign_keys(table):
                result["foreign_keys"].append({
                    "table": table,
                    "column": fk["from"],
                    "ref_table": fk["table"],
                    "ref_column": fk["to"],
                })
        return result


def main() -> None:
    extractor = SchemaExtractor()
    print(extractor.to_prompt_text())
    j = extractor.to_json()
    print("\n" + "=" * 52)
    print(f"共提取 {len(j['tables'])} 张业务表，{len(j['foreign_keys'])} 条外键关联 ✅")


if __name__ == "__main__":
    main()
