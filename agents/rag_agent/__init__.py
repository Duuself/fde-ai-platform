# R2 · 智能问答 RAG Agent 包
# 模块划分：
#   parser.py    RAG-2 文档解析（PDF/Word/纯文本 → 纯文本）
#   chunker.py   RAG-3 切片（chunk_size + overlap）
#   kb_store.py  RAG-1 文档上传元数据登记（kb_documents 目录卡）
#   ingest.py    RAG-1 落盘 + RAG-4 向量化 + RAG-5 入库（一条龙）
#   retriever.py RAG-6 检索 + RAG-7 生成回答（带引用 [n]）
