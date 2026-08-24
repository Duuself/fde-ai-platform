"""R5 REVIEW-6 · LLM 辅助审查 —— 复杂/歧义项交给 DeepSeek 判定。

两层用法（都不依赖真实 Key，mock 模式自动降级）：
1. review_document_with_llm：把 llm_fn 注入 engine.check_all，
   consistency 规则信息不足时直接调 LLM（见 engine._consistency）。
2. assist_manual：审查跑完后，对仍标记为 manual（需人工）的项，
   把文档全文 + 规则交给 LLM 求一个 通过/不通过 的硬结论，把 manual 升级为 passed/failed。

鲁棒性：LLM 调用一律 try/except 包住，任何失败（限流/网络/解析不出）都**保留 manual 原状**，
绝不抛异常拖垮审查主流程——和 R4 MON-7 归因、R3 叙述同一条纪律。
"""
from __future__ import annotations

import dataclasses
from typing import Callable, List, Optional

from .engine import RuleResult
from .parser import ParsedDoc
from .review import ReviewRun, review_document


def make_llm_fn(model: str = "r1") -> Callable[[str], str]:
    """构造传给 engine 的 llm_fn：一句话 prompt → DeepSeek 回复文本。"""
    from core.llm import chat

    def fn(prompt: str) -> str:
        return chat(prompt, model=model)

    return fn


def review_document_with_llm(
    doc: ParsedDoc,
    rules: List[dict],
    model: str = "r1",
) -> ReviewRun:
    """带 LLM 的逐条审查：consistency 信息不足时自动调 LLM。"""
    return review_document(doc, rules, llm_fn=make_llm_fn(model))


def _ask_resolution(llm_fn: Callable[[str], str], doc: ParsedDoc, rule: dict) -> Optional[bool]:
    """问 LLM：这份文档是否满足该规则？返回 True/False/None（None=解析不出，保留 manual）。"""
    prompt = (
        "你是合同/公文审查助手。请判断以下文档是否满足规则要求。\n"
        f"规则名：{rule.get('name')}\n"
        f"规则类别：{rule.get('category')}\n"
        f"规则说明：{rule.get('reason') or rule.get('expression')}\n\n"
        f"文档全文：\n{doc.raw_text[:1500]}\n\n"
        "只回答一行：通过 或 不通过，并简要说明理由。"
    )
    try:
        reply = (llm_fn(prompt) or "").strip()
    except Exception:
        return None
    if "不通过" in reply:
        return False
    if "通过" in reply:
        return True
    return None


def assist_manual(
    doc: ParsedDoc,
    run: ReviewRun,
    llm_fn: Optional[Callable[[str], str]] = None,
    model: str = "r1",
) -> ReviewRun:
    """对 run 中仍为 manual 的项，用 LLM 求硬结论并升级；无法判定则保留 manual。"""
    if llm_fn is None:
        llm_fn = make_llm_fn(model)

    new_results: List[RuleResult] = []
    for r in run.results:
        if r.manual:
            verdict = _ask_resolution(llm_fn, doc, r.__dict__)
            if verdict is not None:
                r = dataclasses.replace(
                    r, passed=verdict, manual=False,
                    reason=f"LLM 辅助判定：{'通过' if verdict else '不通过'}",
                    suggestion="" if verdict else "请复核相关条款",
                )
        new_results.append(r)

    # 重新聚合计数
    passed = sum(1 for r in new_results if not r.manual and r.passed)
    failed = sum(1 for r in new_results if not r.manual and not r.passed)
    manual = sum(1 for r in new_results if r.manual)
    return ReviewRun(
        source_name=run.source_name,
        warnings=list(run.warnings),
        results=new_results,
        rules_total=len(new_results),
        passed=passed,
        failed=failed,
        manual=manual,
    )
