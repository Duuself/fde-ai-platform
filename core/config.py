"""全局配置 —— 所有"易变的环境参数"集中在这里读取。

设计要点（对应 Step 3「配置驱动」架构思想）：
- API Key、数据库路径、供应商开关都从环境变量 / .env 读，不写死在代码里
- 切换真库、切换模型供应商，只改 .env，不动业务代码
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# 加载项目根目录下的 .env（如果存在）
load_dotenv()

# 项目根目录（core/ 的上一级）
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 数据目录与默认业务库路径
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = os.getenv("DB_PATH", str(DATA_DIR / "business.db"))

# DeepSeek 配置（OpenAI 兼容接口）
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

# LLM 供应商开关：deepseek（真实）| mock（无 key 调试，零成本）
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()

# Embedding 供应商开关：local（本地 bge-base-zh，零成本，默认）| zhipu（智谱 embedding-3 API）
# 切换 embedding 只改这一行 + 填对应 key，RAG 业务代码零改动
# 注意：不同模型维度/向量空间不可比，切换后必须清空 data/chroma_db 重建索引
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "local").lower()

# 智谱 key（EMBEDDING_PROVIDER=zhipu 时需要；DeepSeek 不提供 embedding，是另一家）
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
