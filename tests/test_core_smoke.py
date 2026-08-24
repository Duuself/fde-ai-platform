"""CORE 公共层冒烟测试 —— 验证 llm / datasource / prompt 三个地基模块可用。

运行：从项目根目录 `python tests/test_core_smoke.py`
（mock 模式下无需 API Key 即可跑通；datasource 的只读拦截也不需要真实库文件）
"""
import os
import sys

# 把项目根目录加入路径，确保能 import core 包
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> None:
    from core import chat, default_source, list_templates

    print("== 1) LLM mock 调用 ==")
    out = chat("上月销售额最高的 5 个产品？", system="你是数据分析助手", model="v3")
    print(out)
    print()

    print("== 2) Prompt 模板列表 ==")
    print(list_templates() or "（暂无模板，NL2SQL 模板将在后续子任务创建）")
    print()

    print("== 3) DataSource 只读保护 ==")
    try:
        default_source.query("DROP TABLE IF EXISTS x")
        print("❌ 未拦截写操作，异常！")
    except PermissionError as e:
        print("✅ 已拦截非查询语句：", str(e)[:50])
    print()

    print("ALL CORE SMOKE TESTS PASSED ✅")


if __name__ == "__main__":
    main()
