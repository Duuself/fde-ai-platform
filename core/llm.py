"""统一 LLM 调用层 —— 5 个应用共用的大脑入口。

设计要点（对应 Step 3 完整公共层决策）：
- 换模型 / 换供应商只改这里，全局生效
- 同时支持 DeepSeek V3（日常）与 R1（强推理，报告/审查用）
- 无 API Key 时自动降级为 mock 模式，方便学习 / 演示不烧钱
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional

from openai import OpenAI

from .config import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    LLM_PROVIDER,
)

# 模型别名：业务代码只说 "v3" / "r1"，具体模型名集中映射
MODEL_ALIASES = {
    "v3": "deepseek-chat",      # 日常对话 / 生成，便宜
    "r1": "deepseek-reasoner",  # 强推理，报告 / 审查用
}

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    """懒加载并复用同一个 OpenAI 客户端（DeepSeek 是 OpenAI 兼容接口）。"""
    global _client
    if _client is None:
        _client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
    return _client


def _resolve_model(model: str) -> str:
    """把 "v3"/"r1" 别名解析成真实模型名；传原始名则原样返回。"""
    return MODEL_ALIASES.get(model, model)


def call_llm(
    messages: List[Dict[str, str]],
    model: str = "v3",
    temperature: float = 0.0,
    max_tokens: int = 1500,
    retries: int = 3,
) -> str:
    """调一次大模型，返回纯文本回复。

    messages: [{"role": "system"/"user"/"assistant", "content": "..."}]
    model: "v3" / "r1" / 或原始模型名
    """
    # ---- mock 模式：无 key 或显式指定，返回占位文本，便于无成本跑通流程 ----
    if LLM_PROVIDER == "mock" or not DEEPSEEK_API_KEY:
        return _mock_reply(messages, model)

    real_model = _resolve_model(model)
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            resp = _get_client().chat.completions.create(
                model=real_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:  # 网络抖动 / 限流等，简单退避重试
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"[llm] 调用失败（已重试 {retries} 次）: {last_err}")


def chat(
    prompt: str,
    system: Optional[str] = None,
    model: str = "v3",
    **kwargs,
) -> str:
    """一行式便捷调用：直接丢一句用户问题进去，返回回答文本。"""
    messages: List[Dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    return call_llm(messages, model=model, **kwargs)


def _mock_reply(messages: List[Dict[str, str]], model: str) -> str:
    """无 API Key 时的占位回复，让整套流程能先跑起来看效果。"""
    user_msg = next(
        (m["content"] for m in reversed(messages) if m["role"] == "user"), ""
    )
    return (
        f"[MOCK-{model}] 已收到输入：{user_msg[:50]}…\n"
        "（当前为 mock 模式：未配置 DEEPSEEK_API_KEY。\n"
        "在 .env 填入 Key 后将调用真实 DeepSeek 模型。）"
    )
