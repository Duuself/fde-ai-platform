"""DATA-1 · 造模拟业务库
================================
对应 R1 子任务 DATA-1：生成 12 张表（8 核心 + 4 辅助）并灌入模拟数据。

为什么要这个脚本？
- NL2SQL / 报告 / 监控 / 审查 这 5 个应用，全都要"有数据可查"才有意义。
- 我们先用模拟数据跑通（设计文档已定：先模拟后真库），真库只需改 config 里的 DB_PATH。
- 数据生成完全可重复：删掉 business.db 再跑一次，库就重建了。

运行：
    cd E:\\DCcopy\\fde-ai-platform
    C:/Users/27605/.workbuddy/binaries/python/envs/default/Scripts/python.exe data/init_db.py
"""
from __future__ import annotations

import os
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

# ── 路径：放到项目 data/ 目录下，文件名与 core/config.py 的 DB_PATH 一致 ──
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "business.db"

# 用固定种子，保证每次造出来的数据一样（便于你复现和调试 NL2SQL）
random.seed(20260812)


# ============================================================
# 1) 建表（DDL）—— 字段严格对齐 docs/03_设计文档.md 第二章
# ============================================================
def create_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    # ---------- 8 张核心业务表 ----------
    cur.executescript("""
    -- 部门（被员工、财务引用）
    CREATE TABLE IF NOT EXISTS departments (
        dept_id     INTEGER PRIMARY KEY,
        dept_name   TEXT NOT NULL,
        location    TEXT,
        manager_id  INTEGER
    );

    -- 员工（归属部门；负责订单）
    CREATE TABLE IF NOT EXISTS employees (
        emp_id      INTEGER PRIMARY KEY,
        dept_id     INTEGER,
        name        TEXT NOT NULL,
        position    TEXT,
        salary      REAL,
        hire_date   TEXT,
        FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
    );

    -- 客户（下单方；level: VIP / 普通）
    CREATE TABLE IF NOT EXISTS customers (
        cust_id         INTEGER PRIMARY KEY,
        name            TEXT NOT NULL,
        region          TEXT,
        level           TEXT,
        contact_phone   TEXT,
        register_date   TEXT
    );

    -- 产品（被明细、库存引用）
    CREATE TABLE IF NOT EXISTS products (
        prod_id     INTEGER PRIMARY KEY,
        prod_name   TEXT NOT NULL,
        category    TEXT,
        price       REAL,
        cost        REAL,
        create_date TEXT
    );

    -- 订单（客户 + 员工；被明细引用）
    CREATE TABLE IF NOT EXISTS orders (
        order_id    INTEGER PRIMARY KEY,
        cust_id     INTEGER,
        emp_id      INTEGER,
        order_date  TEXT,
        status      TEXT,
        FOREIGN KEY (cust_id) REFERENCES customers(cust_id),
        FOREIGN KEY (emp_id)  REFERENCES employees(emp_id)
    );

    -- 订单明细（核心！把 订单 ↔ 产品 解耦，支撑三表 JOIN）
    CREATE TABLE IF NOT EXISTS order_items (
        item_id     INTEGER PRIMARY KEY,
        order_id    INTEGER,
        prod_id     INTEGER,
        quantity    INTEGER,
        unit_price  REAL,
        FOREIGN KEY (order_id) REFERENCES orders(order_id),
        FOREIGN KEY (prod_id)  REFERENCES products(prod_id)
    );

    -- 库存（产品 ↔ 仓库）
    CREATE TABLE IF NOT EXISTS inventory (
        inv_id      INTEGER PRIMARY KEY,
        prod_id     INTEGER,
        warehouse   TEXT,
        stock_qty   INTEGER,
        update_time TEXT,
        FOREIGN KEY (prod_id) REFERENCES products(prod_id)
    );

    -- 财务月度汇总（部门 + 月份）
    CREATE TABLE IF NOT EXISTS finances (
        fin_id   INTEGER PRIMARY KEY,
        month    TEXT,
        dept_id  INTEGER,
        revenue  REAL,
        cost     REAL,
        profit   REAL,
        FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
    );

    -- ---------- 4 张辅助表（配置 + 日志，不跟业务表做外键） ----------
    -- 知识库书目卡（R2 用：真实文档内容在 ChromaDB，这里只记"库里有什么"）
    CREATE TABLE IF NOT EXISTS kb_documents (
        doc_id        INTEGER PRIMARY KEY,
        title         TEXT,
        kb_type       TEXT,
        file_path     TEXT,
        chunk_count   INTEGER,
        uploaded_at   TEXT
    );

    -- 审查规则模板（R5 用：合规 / 格式 / 完整性）
    CREATE TABLE IF NOT EXISTS audit_rules (
        rule_id     INTEGER PRIMARY KEY,
        name        TEXT,
        category    TEXT,
        check_type  TEXT,
        expression  TEXT,
        severity    TEXT
    );

    -- 监控指标配置（R4 用：怎么算、红线在哪）
    CREATE TABLE IF NOT EXISTS metrics (
        metric_id    INTEGER PRIMARY KEY,
        name         TEXT,
        sql_logic    TEXT,
        threshold    REAL,
        compare_type TEXT,
        freq         TEXT,
        enabled      INTEGER
    );

    -- 告警记录（R4 用：每次触发的日志）
    CREATE TABLE IF NOT EXISTS alert_log (
        alert_id      INTEGER PRIMARY KEY,
        metric_id     INTEGER,
        actual_value  REAL,
        triggered_at  TEXT,
        status        TEXT,
        message       TEXT,
        FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
    );

    -- 指标历史（R4 用：每次求值的快照，供 MON-8 查趋势 / MON-6 画趋势线）
    CREATE TABLE IF NOT EXISTS metric_history (
        history_id   INTEGER PRIMARY KEY,
        metric_id    INTEGER,
        value        REAL,
        ts           TEXT,
        triggered    INTEGER,
        compare_type TEXT,
        threshold    REAL,
        status       TEXT,
        FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
    );
    """)
    conn.commit()


# ============================================================
# 2) 灌数据 —— 手工编排，贴近真实零售/贸易公司
# ============================================================
def seed(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    # ---- 部门 ----
    departments = [
        (1, "销售一部", "华东", 101),
        (2, "销售二部", "华南", 104),
        (3, "市场部",   "华北", 107),
        (4, "运营部",   "华东", 110),
        (5, "财务部",   "总部", 113),
    ]
    cur.executemany("INSERT INTO departments VALUES (?,?,?,?)", departments)

    # ---- 员工（每部门若干） ----
    first = ["张", "李", "王", "刘", "陈", "杨", "黄", "赵", "周", "吴"]
    positions = ["销售专员", "销售经理", "客户经理", "运营专员"]
    employees = []
    emp_id = 1
    for dept_id, _dname, loc, _mgr in departments:
        for _ in range(random.randint(2, 4)):
            name = random.choice(first) + random.choice(["伟", "芳", "强", "敏", "杰", "丽", "涛", "静"])
            pos = random.choice(positions)
            salary = round(random.uniform(6, 18) * 1000, 2)
            hire = date(2020 + random.randint(0, 5), random.randint(1, 12), random.randint(1, 28))
            employees.append((emp_id, dept_id, name, pos, salary, hire.isoformat()))
            emp_id += 1
    cur.executemany("INSERT INTO employees VALUES (?,?,?,?,?,?)", employees)

    # ---- 客户（含 VIP / 普通，多区域） ----
    regions = ["华东", "华南", "华北", "西南", "东北"]
    customers = []
    cust_id = 1
    for _ in range(20):
        name = random.choice(first) + random.choice(["先生", "女士", "公司", "集团"])
        region = random.choice(regions)
        level = random.choice(["VIP", "VIP", "普通", "普通", "普通"])  # VIP 比例 2/5
        phone = "1" + str(random.randint(3, 9)) + "".join(random.choice("0123456789") for _ in range(9))
        reg = date(2021 + random.randint(0, 4), random.randint(1, 12), random.randint(1, 28))
        customers.append((cust_id, name, region, level, phone, reg.isoformat()))
        cust_id += 1
    cur.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?)", customers)

    # ---- 产品（5 大类，含 price / cost） ----
    categories = {
        "手机":      ["星睿 Pro", "星睿 Lite", "极光 X", "极光 Mini", "锋睿 5"],
        "笔记本电脑": ["锐影 14", "锐影 16", "轻羽 Air", "创作者 Book"],
        "平板电脑":   ["墨砚 Pad", "墨砚 Pad Pro"],
        "智能配件":   ["声悦耳机", "智控手表", "快充套装", "磁吸充电宝"],
        "家电":      ["清风空调", "暖阳取暖器", "净界净化器"],
    }
    products = []
    prod_id = 1
    for cat, names in categories.items():
        for nm in names:
            price = round(random.uniform(299, 8999), 2)
            cost = round(price * random.uniform(0.5, 0.75), 2)  # 成本约为售价 50%-75%
            create = date(2023 + random.randint(0, 2), random.randint(1, 12), random.randint(1, 28))
            products.append((prod_id, f"{nm}", cat, price, cost, create.isoformat()))
            prod_id += 1
    cur.executemany("INSERT INTO products VALUES (?,?,?,?,?,?)", products)

    # ---- 订单 + 订单明细（时间跨 2026-05 ~ 2026-08，7 月样本充足） ----
    orders = []
    order_items = []
    item_id = 1
    start = date(2026, 5, 1)
    end = date(2026, 8, 13)
    span = (end - start).days
    for oid in range(1, 221):  # 220 笔订单
        odate = start + timedelta(days=random.randint(0, span))
        cust = random.randint(1, len(customers))
        emp = random.randint(1, len(employees))
        status = random.choice(["已完成", "已完成", "已完成", "已退款", "处理中"])
        orders.append((oid, cust, emp, odate.isoformat(), status))

        # 每笔订单 1~5 个明细行（不同产品）
        n_items = random.randint(1, 5)
        picked = random.sample(products, n_items)
        for prod in picked:
            pid, _nm, _cat, price, _cost, _c = prod
            qty = random.randint(1, 8)
            # 单价以产品标价为基准，轻微浮动（模拟成交价）
            unit = round(price * random.uniform(0.9, 1.05), 2)
            order_items.append((item_id, oid, pid, qty, unit))
            item_id += 1
    cur.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", orders)
    cur.executemany("INSERT INTO order_items VALUES (?,?,?,?,?)", order_items)

    # ---- 库存（每个产品分布在 2~3 个仓库） ----
    warehouses = ["华东仓", "华南仓", "华北仓"]
    inventory = []
    inv_id = 1
    for prod in products:
        pid = prod[0]
        for wh in random.sample(warehouses, random.randint(2, 3)):
            qty = random.randint(0, 500)
            upd = date(2026, 8, random.randint(1, 14)).isoformat()
            inventory.append((inv_id, pid, wh, qty, upd))
            inv_id += 1
    cur.executemany("INSERT INTO inventory VALUES (?,?,?,?,?)", inventory)

    # ---- 财务月度汇总（每部门 2026 上半年 + 7 月） ----
    finances = []
    fin_id = 1
    for month in ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]:
        for dept in departments:
            did = dept[0]
            rev = round(random.uniform(200000, 1500000), 2)
            cost = round(rev * random.uniform(0.55, 0.8), 2)
            profit = round(rev - cost, 2)
            finances.append((fin_id, month, did, rev, cost, profit))
            fin_id += 1
    cur.executemany("INSERT INTO finances VALUES (?,?,?,?,?,?)", finances)

    # ---- 辅助表：知识库书目卡（R2 演示用） ----
    kb = [
        (1, "财务报销制度2026", "制度", "/data/kb/finance_policy.pdf", 42, "2026-08-10"),
        (2, "销售操作手册",     "手册", "/data/kb/sales_manual.docx", 67, "2026-08-11"),
        (3, "产品规格总览",     "规格", "/data/kb/product_spec.xlsx", 31, "2026-08-12"),
    ]
    cur.executemany("INSERT INTO kb_documents VALUES (?,?,?,?,?,?)", kb)

    # ---- 辅助表：审查规则模板（R5 演示用） ----
    rules = [
        (1, "合同必备条款-履约期限", "合规", "presence", "履约期限|交付期限", "high"),
        (2, "金额大小写一致性",       "合规", "consistency", "field:amount", "high"),
        (3, "公文编号格式规范",       "格式", "regex", r"〔\d{4}〕\d+号", "medium"),
        (4, "报销单必填字段",         "完整性", "required_fields", "invoice_no,amount,approver,reason", "medium"),
    ]
    cur.executemany("INSERT INTO audit_rules VALUES (?,?,?,?,?,?)", rules)

    # ---- 辅助表：监控指标配置（R4 演示用） ----
    metrics = [
        (1, "日销售额", "SELECT SUM(quantity*unit_price) FROM order_items oi JOIN orders o ON oi.order_id=o.order_id WHERE o.order_date=DATE('now')", 50000, "gte", "daily", 1),
        (2, "库存周转天数", "SELECT AVG(stock_qty)/(SELECT SUM(quantity) FROM order_items)*30 FROM inventory", 30, "lte", "daily", 1),
        (3, "退款率", "SELECT CAST(SUM(CASE WHEN status='已退款' THEN 1 ELSE 0 END) AS REAL)/COUNT(*) FROM orders", 0.05, "lte", "daily", 1),
    ]
    cur.executemany("INSERT INTO metrics VALUES (?,?,?,?,?,?,?)", metrics)

    # ---- 辅助表：告警记录（先留空，运行时由监控写） ----
    # alert_log 暂不灌数据

    conn.commit()


def main() -> None:
    # 存在就删，保证每次重建都是干净库（模拟数据，可随时重建）
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    create_tables(conn)
    seed(conn)

    # 打印建库摘要，方便你确认"库里有数据"
    cur = conn.cursor()
    tables = ["departments", "employees", "customers", "products",
              "orders", "order_items", "inventory", "finances",
              "kb_documents", "audit_rules", "metrics", "alert_log", "metric_history"]
    print(f"✅ 模拟库已生成：{DB_PATH}\n")
    print(f"{'表名':<16}{'行数':>8}")
    print("-" * 26)
    for t in tables:
        n = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"{t:<16}{n:>8}")

    conn.close()


if __name__ == "__main__":
    main()
