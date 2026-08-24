"""NL2SQL-3 / NL2SQL-4 单元测试 —— 只测纯函数，不烧 API（mock 模式也能跑）。"""
from agents.nl2sql_agent.generator import (
    extract_sql,
    validate_sql,
    format_result,
)


# ── extract_sql（NL2SQL-3）──
def test_extract_sql_from_code_block():
    raw = "好的，SQL 如下：\n```sql\nSELECT * FROM orders\n```\n请注意。"
    assert extract_sql(raw) == "SELECT * FROM orders"


def test_extract_sql_strips_trailing_semicolon():
    raw = "```sql\nSELECT id FROM customers;\n```"
    assert not extract_sql(raw).endswith(";")


def test_extract_sql_fallback_to_select():
    raw = "根据需求，使用：SELECT id FROM customers; 这条语句即可。"
    assert extract_sql(raw).startswith("SELECT id FROM customers")


def test_extract_sql_empty():
    assert extract_sql("") == ""


# ── validate_sql（NL2SQL-4 白名单）──
def test_validate_sql_select_ok():
    assert validate_sql("SELECT * FROM customers") == (True, "")


def test_validate_sql_drop_rejected():
    # DROP 开头既不是 SELECT 也不是 WITH，直接被 ① 拦下
    ok, reason = validate_sql("DROP TABLE customers")
    assert ok is False and "SELECT" in reason


def test_validate_sql_aux_table_rejected():
    # 业务查询去碰辅助配置表 kb_documents，被 ④ 拦下
    ok, reason = validate_sql("SELECT * FROM kb_documents")
    assert ok is False and "kb_documents" in reason


def test_validate_sql_multiple_statements_rejected():
    # ';' 拼接注入，被 ② 拦下
    ok, reason = validate_sql("SELECT 1; DROP TABLE customers")
    assert ok is False and "多条语句" in reason


def test_validate_sql_string_literal_not_flagged():
    # 字符串字面量里的 "update" 不应误伤（验证 _strip_strings）
    ok, _ = validate_sql("SELECT * FROM products WHERE prod_name = 'update me'")
    assert ok is True


def test_validate_sql_empty():
    assert validate_sql("") == (False, "SQL 为空")


# ── format_result（NL2SQL-4 结果格式化）──
def test_format_result_with_rows():
    res = {
        "question": "q", "sql": "SELECT 1",
        "columns": ["a", "b"], "rows": [{"a": 1, "b": 2}],
        "error": None,
    }
    out = format_result(res)
    assert "1" in out and "2" in out and "```sql" in out


def test_format_result_error():
    res = {"error": "boom", "rows": [], "columns": [], "sql": ""}
    assert "❌" in format_result(res)


def test_format_result_no_rows():
    res = {"error": None, "rows": [], "columns": [], "sql": "SELECT 1"}
    assert "没有匹配" in format_result(res)
