"""R5 智能审查辅助包。

子任务（见 docs/03_设计文档.md 3.4.4）：
  REVIEW-1 规则模板 CRUD  → rule_store.py（audit_rules 表）✅
  REVIEW-2 文件解析       → parser.py ✅
  REVIEW-3 规则引擎       → engine.py ✅
  REVIEW-4 逐条审查       → review.py ✅
  REVIEW-5 汇总评分       → score.py ✅
  REVIEW-6 LLM 辅助审查   → llm_review.py ✅
  REVIEW-7 报告导出       → export_report.py（复用 R3 exporter）✅
  REVIEW-8 前端+验收      → pages/5_review.py ✅
"""
