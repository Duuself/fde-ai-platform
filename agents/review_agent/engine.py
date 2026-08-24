"""R5 REVIEW-3 · 规则引擎 —— 按 check_type 对 ParsedDoc 执行单条校验。

expression 约定（与 data/init_db.py 种子、REVIEW-1 对齐）：
- presence      : 关键字，| 分隔多选；兼容旧种子 "clause:关键字" 前缀
- regex         : 合法 Python 正则，全文 search
- required_fields: 逗号分隔的字段 key，必须全部出现在 doc.fields
- consistency   : "field:NAME"（找两个含 NAME 的字段比对）或 "A,B" / "A=B"（显式两字段）
                  信息不足时转 LLM（REVIEW-6 注入 llm_fn）或标记 manual

每条规则产出 RuleResult：passed / reason / suggestion / hit / manual。
manual=True 表示需人工或 LLM 辅助判定，不计入「自动通过/不通过」的硬结论。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from .parser import ParsedDoc

# 严重度权重（REVIEW-5 评分共用，集中在此避免重复定义）
SEVERITY_WEIGHT = {"high": 3, "medium": 2, "low": 1}


@dataclass
class RuleResult:
    rule_id: int
    name: str
    category: str
    check_type: str
    severity: str
    passed: bool
    reason: str
    suggestion: str = ""
    hit: Optional[str] = None   # 命中的文本/字段，便于前端高亮
    manual: bool = False        # 需人工/LLM 辅助判定


def _presence(doc: ParsedDoc, expr: str, rule: Dict, llm_fn: Optional[Callable] = None) -> RuleResult:
    e = (expr or "").strip()
    if e.startswith("clause:"):          # 兼容旧种子
        e = e[len("clause:"):].strip()
    keys = [k.strip() for k in e.split("|") if k.strip()]
    for k in keys:
        if k and k in doc.raw_text:
            return _ok(rule, hit=k, reason=f"文本包含必备内容：{k}")
    return _fail(
        rule,
        reason=f"未找到必备内容：{' / '.join(keys) or '(空表达式)'}",
        suggestion=f"请补充包含 {'/'.join(keys)} 的条款",
    )


def _regex(doc: ParsedDoc, expr: str, rule: Dict, llm_fn: Optional[Callable] = None) -> RuleResult:
    try:
        pat = re.compile(expr or "", re.IGNORECASE)
    except re.error:
        return _fail(
            rule, manual=True,
            reason=f"规则表达式不是合法正则：{expr!r}",
            suggestion="请管理员修正规则表达式",
        )
    m = pat.search(doc.raw_text)
    if m:
        return _ok(rule, hit=m.group(0), reason=f"命中正则规范：{expr}")
    return _fail(
        rule,
        reason=f"未匹配正则规范：{expr}",
        suggestion=f"请检查文档是否符合规范：{expr}",
    )


def _required_fields(doc: ParsedDoc, expr: str, rule: Dict, llm_fn: Optional[Callable] = None) -> RuleResult:
    required = [f.strip() for f in (expr or "").split(",") if f.strip()]
    missing = [f for f in required if f not in doc.fields]
    if not missing:
        return _ok(rule, reason=f"必填字段齐全：{', '.join(required)}")
    return _fail(
        rule,
        reason=f"缺少必填字段：{', '.join(missing)}",
        suggestion=f"请补全字段：{', '.join(missing)}",
    )


def _consistency(doc: ParsedDoc, expr: str, rule: Dict, llm_fn: Optional[Callable] = None) -> RuleResult:
    e = (expr or "").strip()
    a = b = None
    if e.startswith("field:"):
        name = e[len("field:"):].strip()
        matched = [k for k in doc.fields if name in k]
        if len(matched) >= 2:
            a, b = matched[0], matched[1]
    else:
        parts = [p.strip() for p in re.split(r"[,=]", e) if p.strip()]
        if len(parts) >= 2:
            a, b = parts[0], parts[1]

    if a is None or b is None:
        # 信息不足：尝试 LLM 辅助（REVIEW-6），否则标记 manual
        if llm_fn is not None:
            try:
                verdict = llm_fn(
                    f"请判断以下文档中两个表述是否一致，只回答 一致/不一致 并简述：\n"
                    f"规则：{rule['name']}\n文档片段：{doc.raw_text[:800]}"
                )
                consistent = "不一致" not in (verdict or "")
                return RuleResult(
                    **_meta(rule), passed=consistent, manual=False,
                    reason=f"LLM 辅助判定：{verdict}",
                    suggestion="" if consistent else "请核对相关数值",
                )
            except Exception:
                pass
        return _fail(
            rule, manual=True,
            reason=f"无法定位用于一致性比对的字段（表达式 {e!r}）",
            suggestion="请补充相关字段或由人工核对",
        )

    va, vb = doc.fields.get(a), doc.fields.get(b)
    if va is None or vb is None:
        return _fail(
            rule, manual=True,
            reason=f"一致性比对缺失字段：{a}={va}, {b}={vb}",
            suggestion="请补全字段后重审",
        )
    if str(va).strip() == str(vb).strip():
        return _ok(rule, hit=f"{a}={va}, {b}={vb}", reason="字段一致性通过")
    return _fail(
        rule, hit=f"{a}={va}, {b}={vb}",
        reason=f"字段不一致：{a}={va} 与 {b}={vb}",
        suggestion="请核对并修正数值",
    )


def _meta(rule: Dict) -> Dict:
    return {
        "rule_id": rule["rule_id"], "name": rule["name"],
        "category": rule["category"], "check_type": rule["check_type"],
        "severity": rule["severity"],
    }


def _ok(rule: Dict, hit: Optional[str] = None, reason: str = "通过") -> RuleResult:
    return RuleResult(**_meta(rule), passed=True, reason=reason, hit=hit)


def _fail(rule: Dict, hit: Optional[str] = None, reason: str = "不通过",
          suggestion: str = "", manual: bool = False) -> RuleResult:
    return RuleResult(**_meta(rule), passed=False, reason=reason,
                      suggestion=suggestion, hit=hit, manual=manual)


# check_type -> 处理函数
_DISPATCH = {
    "presence": _presence,
    "regex": _regex,
    "required_fields": _required_fields,
    "consistency": _consistency,
}


def check_rule(doc: ParsedDoc, rule: Dict, llm_fn: Optional[Callable] = None) -> RuleResult:
    """对单条规则求值。未知 check_type 一律判 manual（不崩、不漏判）。"""
    handler = _DISPATCH.get(rule["check_type"])
    if handler is None:
        return _fail(
            rule, manual=True,
            reason=f"未知 check_type：{rule['check_type']}",
            suggestion="请检查规则类型是否合法",
        )
    return handler(doc, rule.get("expression", ""), rule, llm_fn)


def check_all(doc: ParsedDoc, rules: List[Dict], llm_fn: Optional[Callable] = None) -> List[RuleResult]:
    """逐条审查（REVIEW-4 的核心）：跑全部规则，返回 RuleResult 列表。"""
    return [check_rule(doc, r, llm_fn) for r in rules]
