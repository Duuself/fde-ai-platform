"""真模型冒烟（REVIEW 收尾可选项）—— 用 .env 里已配的 DeepSeek Key 真实跑两条 LLM 链路。

覆盖：
  1) REVIEW-6 LLM 分支：assist_manual 把 manual（需人工）项升级为通过/不通过
  2) REVIEW-6 一致性规则：review_document_with_llm 经真实 DeepSeek 解析一致性
  3) R4 MON-7 归因：analyze 对超标指标真实调 DeepSeek 生成归因文本

纪律：每条真实调用都 try/except 兜底，任一条失败不影响其他条；最后打印 OK/FAIL 结论。
（LLM_PROVIDER=mock 时这些分支会走 mock，本脚本主要价值是在 deepseek 模式下验证真实链路。）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import config
from core.llm import chat
from core.datasource import default_source
from agents.review_agent.parser import parse_document
from agents.review_agent.review import ReviewRun, review_document
from agents.review_agent.engine import RuleResult
from agents.review_agent.llm_review import review_document_with_llm, assist_manual
from agents.monitor_agent.attribution import analyze


def banner(t: str) -> None:
    print("\n" + "=" * 64 + "\n" + t + "\n" + "=" * 64)


def main() -> dict:
    print(f"LLM_PROVIDER={config.LLM_PROVIDER!r} | DEEPSEEK_API_KEY 已配置: {bool(config.DEEPSEEK_API_KEY)}")
    results: dict = {}

    # ---------- 1) assist_manual：把 manual 升级 ----------
    banner("1) 审查 LLM 分支 · assist_manual 真实调 DeepSeek")
    try:
        doc = parse_document(
            "合同编号：X\n甲方：A\n乙方：B\n金额：壹佰万元整\n".encode("utf-8"), "demo.txt"
        )
        manual_run = ReviewRun(
            source_name=doc.source_name,
            warnings=list(doc.warnings),
            results=[
                RuleResult(
                    rule_id=999, name="金额一致性(人工)", category="完整性",
                    check_type="consistency", severity="high",
                    passed=False, reason="信息不足，需人工/LLM 判定", manual=True,
                )
            ],
            rules_total=1, passed=0, failed=0, manual=1,
        )
        up = assist_manual(doc, manual_run, llm_fn=chat)
        r0 = up.results[0]
        print(f"  手动项升级后：passed={r0.passed} manual={r0.manual}")
        print(f"  reason={r0.reason}")
        results["review_llm_assist"] = (r0.manual is False)
    except Exception as e:
        print(f"  [FAIL] {type(e).__name__}: {e}")
        results["review_llm_assist"] = False

    # ---------- 2) 一致性规则经真实 LLM 解析 ----------
    banner("2) 一致性规则 · review_document_with_llm 经真实 DeepSeek 解析")
    try:
        doc2 = parse_document(
            "本合同约定：付款金额（大写）壹佰万元整，与附件金额一致。\n".encode("utf-8"),
            "demo2.txt",
        )
        cons_rule = {
            "rule_id": 1, "name": "金额核对", "category": "完整性",
            "check_type": "consistency", "severity": "medium",
            "expression": "field:金额",
        }
        run2 = review_document_with_llm(doc2, [cons_rule], model="r1")
        rr = run2.results[0]
        print(f"  一致性结果：passed={rr.passed} manual={rr.manual}")
        print(f"  reason={rr.reason}")
        results["review_llm_consistency"] = True
    except Exception as e:
        print(f"  [FAIL] {type(e).__name__}: {e}")
        results["review_llm_consistency"] = False

    # ---------- 3) 监控归因：analyze 真实调 DeepSeek ----------
    banner("3) 监控归因 · analyze 真实调 DeepSeek（指标#3 退款率，真库）")
    try:
        out = analyze(3, db_path="data/business.db", source=default_source, model="v3")
        print(f"  status={out['status']} analyzed={out['analyzed']}")
        print(f"  归因文本：{out['text'][:240]}")
        results["attribution"] = bool(out.get("analyzed")) and bool(out.get("text"))
    except Exception as e:
        print(f"  [FAIL] {type(e).__name__}: {e}")
        results["attribution"] = False

    banner("冒烟结论")
    for k, v in results.items():
        print(f"  {k}: {'OK' if v else 'FAIL'}")
    return results


if __name__ == "__main__":
    main()
