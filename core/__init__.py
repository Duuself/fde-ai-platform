"""FDE 智能业务平台 — 核心能力层（公共工具箱）。

5 个应用（NL2SQL / 问答 / 报告 / 监控 / 审查）共用这一层，
各自只写独特的 Agent 流程图。换模型 / 换数据源 / 调提示词都只改这里。
"""

from .llm import call_llm, chat
from .datasource import DataSource, default_source
from .prompt import get_prompt, list_templates

__all__ = [
    "call_llm",
    "chat",
    "DataSource",
    "default_source",
    "get_prompt",
    "list_templates",
]
