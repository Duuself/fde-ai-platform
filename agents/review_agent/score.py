"""R5 REVIEW-5 · 汇总评分 —— 严重度加权的整体合规性评分。

评分公式（与执行记录对齐）：
    合规分 = 100 × Σ(自动通过规则的严重度权重) / Σ(全部「自动」规则的严重度权重)

关键约定：
- manual=True 的规则（需人工/LLM 辅助判定）**不计入分母、也不计入分子**——
  它们没有硬结论，既不能拉低分、也不能算通过，单独用 manual_rules 标出来让人工跟进。
- 严重度权重复用 engine.SEVERITY_WEIGHT = {high:3, medium:2, low:1}。
- 边界：
  - 没有规则 → score=100，grade="无规则"（vacuous truth，没有可扣分项）；
  - 规则全为 manual → 分母权重为 0 → score=100，grade="需人工复核"（分数无意义，靠 manual 标记说明）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .engine import SEVERITY_WEIGHT, RuleResult


@dataclass
class ScoreResult:
    score: int          # 0-100
    total_rules: int
    auto_rules: int     # 非 manual（有硬结论）
    manual_rules: int   # 需人工/LLM
    passed: int
    failed: int
    grade: str          # 优秀 / 良好 / 合格 / 需整改 / 需人工复核 / 无规则
    note: str = ""


def _grade(score: int, auto_rules: int, manual_rules: int, total_rules: int) -> str:
    if total_rules == 0:
        return "无规则"
    if auto_rules == 0:
        return "需人工复核"
    if score >= 90:
        return "优秀"
    if score >= 70:
        return "良好"
    if score >= 50:
        return "合格"
    return "需整改"


def score(results: List[RuleResult]) -> ScoreResult:
    """对一份审查结果（RuleResult 列表）算合规分。"""
    auto = [r for r in results if not r.manual]
    manual = [r for r in results if r.manual]
    total_rules = len(results)
    auto_rules = len(auto)
    manual_rules = len(manual)
    passed = sum(1 for r in auto if r.passed)
    failed = sum(1 for r in auto if not r.passed)

    total_w = sum(SEVERITY_WEIGHT.get(r.severity, 1) for r in auto)
    passed_w = sum(SEVERITY_WEIGHT.get(r.severity, 1) for r in auto if r.passed)
    if total_w == 0:
        score = 100  # 无自动规则可扣分（全 manual 或空）
    else:
        score = round(100 * passed_w / total_w)

    grade = _grade(score, auto_rules, manual_rules, total_rules)
    note = ""
    if manual_rules > 0:
        note = f"{manual_rules} 项需人工/LLM 复核，未计入自动评分"
    return ScoreResult(
        score=score,
        total_rules=total_rules,
        auto_rules=auto_rules,
        manual_rules=manual_rules,
        passed=passed,
        failed=failed,
        grade=grade,
        note=note,
    )


def score_run(run) -> ScoreResult:
    """便捷入口：直接对 ReviewRun 评分。"""
    return score(run.results)
