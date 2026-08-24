"""NL2SQL Agent —— 自然语言转 SQL 查询。

子任务分工：
- NL2SQL-1（schema.py）        ：把库结构整理成给模型的“说明书”
- NL2SQL-2（本文件 + prompts/nl2sql_system.txt）：拼装“用户问题 + 说明书”的完整提示词
- NL2SQL-3（generator.py）     ：把提示词丢给 LLM 真正生成 SQL 并执行

本文件只负责“拼提示词”，不调模型——调模型是 NL2SQL-3（generator.py）的事。
这样拆开，提示词怎么改、模型怎么换，互不干扰。
"""
from __future__ import annotations

from core.prompt import get_prompt

# 提示词模板名（对应 prompts/nl2sql_system.txt，由 core/prompt.py 统一加载）
SYSTEM_PROMPT_NAME = "nl2sql_system"


def build_nl2sql_messages(question: str, schema_text: str) -> list[dict]:
    """拼装发给 LLM 的消息列表。

    question:     用户的中文自然语言问题
    schema_text:  来自 SchemaExtractor.to_prompt_text() 的库结构说明书

    返回：[system(提示词+说明书), user(用户问题)]，直接喂给 core/llm.py 的 call_llm。
    """
    system = get_prompt(SYSTEM_PROMPT_NAME, schema=schema_text)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
