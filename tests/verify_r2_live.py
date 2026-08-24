"""R2 端到端联调（真实 bge + 真实 DeepSeek）。

1. 把样例报销制度文档入库（RAG-1/2/3/4/5）
2. 提问并验证带引用回答（RAG-6/7）
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.rag_agent.ingest import ingest_document
from agents.rag_agent.retriever import ask

KB_TYPE = "finance_policy"
SAMPLE = os.path.join(os.path.dirname(__file__), "fixtures", "sample_finance_policy.txt")


def main():
    print("=== 1) 入库样例文档 ===")
    n = ingest_document(SAMPLE, KB_TYPE, title="财务报销与假期制度（样例）")
    print(f"入库切片数：{n}")

    print("\n=== 2) 提问：年假怎么算？ ===")
    r = ask("年假怎么算？", KB_TYPE)
    print("— 回答 —")
    print(r["answer"])
    print("\n— 引用来源 —")
    for s in r["sources"]:
        print(f"  - {s['title']} ({s['source']})")

    print("\n=== 3) 提问：出差交通报销有什么限制？ ===")
    r2 = ask("出差交通报销有什么限制？", KB_TYPE)
    print("— 回答 —")
    print(r2["answer"])

    print("\n=== 4) 越界提问：公司食堂在哪？ ===")
    r3 = ask("公司食堂在哪个楼层？", KB_TYPE)
    print("— 回答 —")
    print(r3["answer"])


if __name__ == "__main__":
    main()
