"""R5 REVIEW-4 · 逐条审查编排 —— 把 REVIEW-2（解析）/ REVIEW-3（引擎）串成一次完整审查。

设计理由：
- review.py 是「编排层」，本身不写审查逻辑，只负责：
  ① 加载规则集（来自 rule_store 或外部传入）；
  ② 调 engine.check_all 跑完所有规则；
  ③ 聚合统计（通过/不通过/需人工 三态计数 + 分类汇总），给前端和评分直接读。
- 单文档的审查结果用 ReviewRun 承载，和 RuleResult（单条）分离：
  前端要的就是「这份文档审了 N 条、过了几条、哪几条要人看」，ReviewRun 直接给。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .engine import RuleResult, check_all
from .parser import ParsedDoc
from .rule_store import list_rules


@dataclass
class ReviewRun:
    """一次完整审查的结果聚合。"""

    source_name: str = ""
    warnings: List[str] = field(default_factory=list)
    results: List[RuleResult] = field(default_factory=list)
    # 汇总（供前端/评分直接读）
    rules_total: int = 0
    passed: int = 0       # 自动通过（非 manual 且 passed）
    failed: int = 0       # 自动不通过（非 manual 且 not passed）
    manual: int = 0       # 需人工/LLM 辅助

    def by_category(self) -> Dict[str, Dict[str, int]]:
        """按 category 拆分统计：{ 合规: {total,passed,failed,manual}, ... }。"""
        cats: Dict[str, Dict[str, int]] = {}
        for r in self.results:
            c = cats.setdefault(r.category, {"total": 0, "passed": 0, "failed": 0, "manual": 0})
            c["total"] += 1
            if r.manual:
                c["manual"] += 1
            elif r.passed:
                c["passed"] += 1
            else:
                c["failed"] += 1
        return cats


def review_document(
    doc: ParsedDoc,
    rules: List[Dict],
    llm_fn: Optional[Callable] = None,
) -> ReviewRun:
    """对一份已解析文档跑全量规则，返回聚合结果。

    llm_fn 透传给 engine.check_all（REVIEW-6 的 LLM 辅助就在此注入）。
    """
    results = check_all(doc, rules, llm_fn)
    passed = sum(1 for r in results if not r.manual and r.passed)
    failed = sum(1 for r in results if not r.manual and not r.passed)
    manual = sum(1 for r in results if r.manual)
    return ReviewRun(
        source_name=doc.source_name,
        warnings=list(doc.warnings),
        results=results,
        rules_total=len(results),
        passed=passed,
        failed=failed,
        manual=manual,
    )


def review_file(
    file_bytes: bytes,
    filename: str,
    db_path: str | None = None,
    llm_fn: Optional[Callable] = None,
) -> ReviewRun:
    """端到端：上传文件 → 解析 → 取规则集 → 逐条审查。"""
    from .parser import parse_document

    doc = parse_document(file_bytes, filename)
    rules = list_rules(db_path)
    return review_document(doc, rules, llm_fn)
