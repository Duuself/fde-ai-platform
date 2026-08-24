"""Prompt 模板集中管理。

设计要点（对应 Step 3 Prompt 模板决策）：
- 所有提示词集中放在 prompts/ 目录，便于调优，不散落在业务代码里
- 用 {变量} 占位，调用时传参渲染（Python str.format 语法）
"""
from __future__ import annotations

from pathlib import Path

from .config import PROJECT_ROOT

PROMPT_DIR = PROJECT_ROOT / "prompts"


def get_prompt(name: str, **kwargs) -> str:
    """读取 prompts/<name>.txt 并用 kwargs 渲染占位符。"""
    path = PROMPT_DIR / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"[prompt] 模板不存在：{path}")
    template = path.read_text(encoding="utf-8")
    try:
        return template.format(**kwargs)
    except KeyError as e:
        raise KeyError(f"[prompt] 模板 {name} 缺少占位参数：{e}")


def list_templates() -> List[str]:
    """列出已有哪些提示词模板。"""
    if not PROMPT_DIR.exists():
        return []
    return sorted(p.stem for p in PROMPT_DIR.glob("*.txt"))
