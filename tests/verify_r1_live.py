"""R1 端到端真模型验证 —— 需要 .env 填了 DEEPSEEK_API_KEY 且 LLM_PROVIDER=deepseek。

跑 3 个不同难度的问题，验证：
  1) 三表 JOIN + 聚合（最难，验证提示词里的 few-shot 是否生效）
  2) 单表 + 枚举过滤
  3) 分组聚合

直接运行：python tests/verify_r1_live.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.nl2sql_agent.generator import ask

QUESTIONS = [
    "2026年7月销售额最高的5个产品？",          # 三表 JOIN + 聚合（订单→明细→产品）
    "VIP 客户一共有多少人？",                    # 单表 + 枚举过滤
    "各产品类别的订单总数分别是多少？",          # 分组聚合
]


def main():
    for q in QUESTIONS:
        print("\n" + "=" * 64)
        print("问：", q)
        res = ask(q)
        if res["error"]:
            print("❌ 执行出错：", res["error"])
            continue
        print("✅ 生成 SQL：")
        print("   ", res["sql"])
        if res["rows"]:
            print("   返回列：", res["columns"])
            for r in res["rows"][:8]:
                print("   ", r)
            if len(res["rows"]) > 8:
                print(f"   …共 {len(res['rows'])} 行")
        else:
            print("   （查询成功，但无数据返回）")


if __name__ == "__main__":
    main()
