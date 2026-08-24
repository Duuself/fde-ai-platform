"""NL2SQL-2 提示词模板验收。

验收点（设计文档 3.3 第 6 行）：手工喂样例能产出正确 SQL。
- 本测试验证“提示词拼装”这一步正确（模板加载、schema 注入、规则齐全）。
- “模型是否真能产出正确 SQL”需真实 API Key，在 NL2SQL-3 接真模型后验证；
  当前 mock 模式只保证流程跑通、不发真实请求。
"""
from __future__ import annotations

from agents.nl2sql_agent.schema import SchemaExtractor
from agents.nl2sql_agent import build_nl2sql_messages


def _render(question: str) -> list[dict]:
    schema_text = SchemaExtractor().to_prompt_text()
    return build_nl2sql_messages(question, schema_text)


def test_messages_shape():
    msgs = _render("VIP 客户有哪些？")
    assert len(msgs) == 2
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"


def test_schema_injected():
    system = _render("随便问点什么")[0]["content"]
    # schema 说明书已注入，关键表都在
    assert "orders" in system and "customers" in system and "order_items" in system
    # 外键/关联提示也在
    assert "JOIN" in system or "关联" in system


def test_rules_present():
    system = _render("")[0]["content"]
    # 核心安全/质量规则
    assert "绝对禁止" in system
    assert "SELECT" in system
    # 三表 JOIN 这条“教学关键示例”必须在
    assert "JOIN order_items" in system
    assert "SUM(oi.quantity * oi.unit_price)" in system


def test_user_question_routed():
    q = "2026年7月销售额最高的5个产品？"
    msgs = _render(q)
    assert msgs[1]["content"] == q


def test_rendered_prompt_preview(capsys):
    """打印一次渲染结果，方便人工检查会发给模型什么（学习用）。"""
    msgs = _render("2026年7月销售额最高的5个产品？")
    out = capsys.readouterr().out  # 占位，真正打印在下方
    system = msgs[0]["content"]
    print("\n===== 将发给 LLM 的 system 提示词（开头 700 字）=====")
    print(system[:700])
    print("...（完整内容见 prompts/nl2sql_system.txt）")
    assert system.startswith("你是一位资深数据分析师")
