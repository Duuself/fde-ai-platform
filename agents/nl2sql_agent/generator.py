"""NL2SQL-3 / NL2SQL-4 —— 生成 SQL + 安全校验 + 结果格式化。

链路（NL2SQL-3）：
    build_nl2sql_messages(用户问题, 说明书)   # NL2SQL-2 拼装
        → call_llm(...)                        # CORE-2 调 DeepSeek
        → extract_sql(回复)                    # 从模型文本里抠出 SQL
        → default_source.query(sql)            # CORE-3 只读执行

加固（NL2SQL-4）：
    validate_sql()  —— 在落库前再加一道"业务级"白名单：
                       ① 只允许 SELECT / WITH
                       ② 禁止写/DDL 关键字（INSERT/UPDATE/DROP…）
                       ③ 禁止业务查询去碰辅助配置表（kb_documents 等）
                       ④ 禁止多条语句（防 ';' 拼接注入）
                       它和 datasource 只读拦截、提示词"只能 SELECT"构成三重保险
    format_result() —— 把结构化结果整理成一句中文 + Markdown 表格，直接给人看
    answer()        —— 一站式：问一句 → 返回格式化好的中文答案（给界面/对话调用）
"""
from __future__ import annotations

import re
from typing import Any, Dict, Tuple

from core.llm import call_llm
from core.datasource import default_source

from .schema import SchemaExtractor, AUX_TABLES
from . import build_nl2sql_messages


# ── 危险关键字（写操作 / DDL / 权限类）—— 出现在 SQL 里一律拒绝 ──
FORBIDDEN_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create",
    "truncate", "attach", "detach", "grant", "revoke", "replace",
    "vacuum", "reindex", "pragma", "rollback", "commit", "begin",
    "savepoint", "exec", "execute",
}


def generate_sql(question: str, model: str = "v3") -> str:
    """把自然语言问题转成一条 SQL 字符串（不执行）。"""
    schema_text = SchemaExtractor().to_prompt_text()
    messages = build_nl2sql_messages(question, schema_text)
    raw = call_llm(messages, model=model, temperature=0.0, max_tokens=1500)
    return extract_sql(raw)


def extract_sql(raw: str) -> str:
    """从模型回复里抠出 SQL。

    策略：
    1) 优先匹配 ```sql ... ``` 代码块（模型按提示词规范输出时走这里）
    2) 兜底：抓第一条以 SELECT 开头、到分号或结尾为止的片段
    3) 都抓不到就原样返回（交给 datasource 去报错，不静默吞掉）
    """
    if not raw:
        return ""
    m = re.search(r"```sql\s*(.*?)```", raw, re.IGNORECASE | re.DOTALL)
    if m:
        return m.group(1).strip().rstrip(";").strip()
    m2 = re.search(r"(select[\s\S]*?)(;|\Z)", raw, re.IGNORECASE)
    if m2:
        return m2.group(1).strip().rstrip(";").strip()
    return raw.strip()


def _strip_strings(sql: str) -> str:
    """去掉单引号字符串字面量，避免里面的内容误命中关键字/表名。"""
    return re.sub(r"'[^']*'", "''", sql)


def validate_sql(sql: str) -> Tuple[bool, str]:
    """NL2SQL-4 安全白名单。返回 (是否通过, 不通过时的原因)。

    在 datasource 只读拦截之外，再挡一层"业务级"规则。
    """
    if not sql or not sql.strip():
        return False, "SQL 为空"

    low = _strip_strings(sql.strip()).lower()

    # ① 只允许查询语句开头
    if not low.startswith(("select", "with")):
        return False, "只允许 SELECT / WITH 查询语句"

    # ② 多条语句拦截（防 ';' 拼接注入）
    statements = [x for x in low.split(";") if x.strip()]
    if len(statements) > 1:
        return False, "检测到多条语句，已拒绝"

    # ③ 危险关键字（写操作 / DDL / 权限类）
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(r"\b" + kw + r"\b", low):
            return False, f"包含危险关键字 {kw.upper()}，已拒绝"

    # ④ 禁止业务查询去碰辅助配置/日志表（它们不是业务数据）
    for t in AUX_TABLES:
        if re.search(r"\b" + t + r"\b", low):
            return False, f"表 {t} 是系统配置/日志表，不允许业务查询"

    return True, ""


def ask(question: str, model: str = "v3") -> Dict[str, Any]:
    """端到端：自然语言 → SQL → 校验 → 执行 → 结构化结果。"""
    result: Dict[str, Any] = {
        "question": question,
        "sql": "",
        "columns": [],
        "rows": [],
        "error": None,
    }
    try:
        sql = generate_sql(question, model=model)
        result["sql"] = sql
        ok, reason = validate_sql(sql)   # ← NL2SQL-4 白名单（落库前最后一道）
        if not ok:
            result["error"] = f"[安全校验] {reason}"
            return result
        rows = default_source.query(sql)  # CORE-3 只读拦截在这里再挡一道
        if rows:
            result["columns"] = list(rows[0].keys())
            result["rows"] = rows
    except Exception as e:
        result["error"] = str(e)
    return result


def format_result(result: Dict[str, Any], max_rows: int = 20) -> str:
    """NL2SQL-4 结果格式化：把结构化结果整理成给人看的中文回复。"""
    if result.get("error"):
        return f"❌ {result['error']}"
    rows = result.get("rows", [])
    if not rows:
        return "✅ 查询成功，但没有匹配的数据。"
    cols = result["columns"]
    header = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body = []
    for r in rows[:max_rows]:
        body.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    table = "\n".join([header, sep, *body])
    n = len(rows)
    more = f"\n（共 {n} 行，显示前 {min(n, max_rows)} 行）" if n > max_rows else ""
    return (
        f"为你查到 **{n}** 条结果：\n\n"
        f"{table}{more}\n\n"
        f"🔍 执行的 SQL：\n```sql\n{result['sql']}\n```"
    )


def answer(question: str, model: str = "v3") -> str:
    """一站式：问一句 → 返回格式化好的中文答案（给界面 / 对话直接调用）。"""
    return format_result(ask(question, model=model))
