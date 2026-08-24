"""CORE-4 配套：可插拔 Embedding Provider 抽象。

设计目标（对应「配置驱动 + 完整公共层」架构思想）：
- RAG 上层只依赖统一的 `EmbeddingProvider` 接口，不关心底层是本地 bge 还是远程智谱
- 切换 embedding 只改 `config.EMBEDDING_PROVIDER`（或 .env 一行），业务代码零改动
- 真正的硬影响（见设计文档/对话）：不同模型维度不同、向量空间不可比，
  切换后必须清空 data/chroma_db 重建索引——这点在 VectorStore 初始化时强制校验

两种实现：
- LocalBgeEmbedding ：本地 BAAI/bge-base-zh，零成本、中文优化、离线可用（默认）
- ZhipuEmbedding     ：智谱 embedding-3 API，轻量、国内直连、需 ZHIPU_API_KEY
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod

from core import config

# bge 系列检索端（query）必须加的指令前缀；文档端不加。
# 这是 bge 独有坑，智谱不需要，故只 local 实现用，集中放这里管理。
BGE_QUERY_PREFIX = "为这个句子生成表示以用于检索："


class EmbeddingProvider(ABC):
    """统一接口：把文本批量转成向量。

    所有实现必须保证：
    - `name` / `dim`：标识与输出向量维度（ChromaDB collection 维度据此固定）
    - `embed(texts, is_query)`：批量转向量，query 与 document 落在同一语义空间
    """

    name: str = "base"
    dim: int = 0

    @abstractmethod
    def embed(self, texts, is_query: bool = False) -> list:
        """输入 list[str]，返回 list[list[float]]。"""
        ...

    def __repr__(self) -> str:  # pragma: no cover - 调试友好
        return f"<EmbeddingProvider {self.name} dim={self.dim}>"


class LocalBgeEmbedding(EmbeddingProvider):
    """本地 bge-base-zh（SentenceTransformer）。

    - 零成本、中文优化、完全离线（适合涉密内部文档）
    - bge 独有坑：检索端（query）必须加指令前缀，文档端不加
    - 维度：768，归一化到单位向量配合 cosine 空间
    """

    name = "local"
    dim = 768

    def __init__(self):
        self._model = None

    def _get_model(self):
        if self._model is None:
            # 国内镜像加速首次下载（约 400MB）
            os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer("BAAI/bge-base-zh")
        return self._model

    def embed(self, texts, is_query: bool = False) -> list:
        model = self._get_model()
        if is_query:
            texts = [BGE_QUERY_PREFIX + t for t in texts]
        vecs = model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        )
        return vecs.tolist()


class ZhipuEmbedding(EmbeddingProvider):
    """智谱 embedding-3 远程 API。

    - 维度：2048（以官方为准）
    - 无需 query 前缀（bge 前缀对它无益甚至有害，故不加）
    - 需 ZHIPU_API_KEY；按 token 计费，有免费额度；国内直连、轻量
    """

    name = "zhipu"
    dim = 2048  # 官方 embedding-3 输出维度
    API_URL = "https://open.bigmodel.cn/api/paas/v4/embeddings"
    MODEL = "embedding-3"

    def __init__(self):
        if not config.ZHIPU_API_KEY:
            raise RuntimeError(
                "使用智谱 embedding 需配置 ZHIPU_API_KEY（在 .env 中填写）。"
            )

    def embed(self, texts, is_query: bool = False) -> list:
        import requests

        headers = {
            "Authorization": f"Bearer {config.ZHIPU_API_KEY}",
            "Content-Type": "application/json",
        }
        out: list = []
        batch = 32  # 分批，避免单次请求过大 / 触发限速
        for i in range(0, len(texts), batch):
            chunk = texts[i : i + batch]
            resp = requests.post(
                self.API_URL,
                headers=headers,
                json={"model": self.MODEL, "input": chunk},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            data.sort(key=lambda x: x["index"])  # 按返回顺序还原
            out.extend(d["embedding"] for d in data)
        return out


_PROVIDERS = {
    "local": LocalBgeEmbedding,
    "zhipu": ZhipuEmbedding,
}

# 单例缓存：避免重复加载本地模型 / 重复建客户端
_cache: dict = {}


def get_embedding_provider() -> EmbeddingProvider:
    """按 config.EMBEDDING_PROVIDER 返回对应实现（进程内单例）。"""
    key = config.EMBEDDING_PROVIDER.lower()
    if key not in _PROVIDERS:
        raise ValueError(
            f"未知 EMBEDDING_PROVIDER={key!r}，可选：{list(_PROVIDERS)}"
        )
    if key not in _cache:
        _cache[key] = _PROVIDERS[key]()
    return _cache[key]
