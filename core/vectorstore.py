"""CORE-4 向量库封装 —— R2 智能问答 RAG 的地基。

对应设计文档 3.4.1「CORE-4 向量库封装」：
- 封装 ChromaDB 持久化连接（按知识库 `kb_type` 分 collection 隔离）
- embedding **可插拔**：实际由 `core/embedding.py` 的 Provider 提供
  （本地 bge-base-zh 或 智谱 embedding-3，由 config.EMBEDDING_PROVIDER 切换）
- 提供 add_documents / search / delete_by_source / count / reset_collection

几个关键设计（都是 RAG 落地常见的坑，记下来给你看）：
1. **延迟 import**：chromadb / sentence_transformers 体积大，没装齐时 import 整个包会崩。
   这里用到才 import，保证 core 包本身轻量、不拖累 R1 等其他应用。
2. **embedding 收口于 Provider**：bge 的 query 前缀坑、智谱的 API 调用都封在
   `core/embedding.py`，本文件只认统一接口，换模型不动这里（配置驱动）。
3. **切换模型必须重建索引**：不同 embedding 维度不同、向量空间不可比。我们在
   collection 元数据里记下建库时的 provider+dim，初始化时校验，不匹配直接给清晰报错，
   避免 ChromaDB 抛出的 cryptic 维度错误。
4. **余弦相似度**：collection 用 cosine 空间，距离越小越相似（search 返回的 score 是距离）。
"""
from __future__ import annotations

from pathlib import Path

from core.config import DATA_DIR
from core.embedding import get_embedding_provider

# 向量库持久化目录（挂在 config 的数据目录下，已被 .gitignore 排除）
CHROMA_DIR = DATA_DIR / "chroma_db"


class VectorStore:
    """一个 VectorStore 实例对应一个知识库（collection）。

    用法：
        vs = VectorStore("hr_policy")          # 按知识库名隔离
        vs.add_documents(chunks, metadatas, ids)
        hits = vs.search("年假怎么算？", top_k=3)
    """

    def __init__(self, collection_name: str = "default"):
        self.collection_name = collection_name
        self._client = None
        self._collection = None
        self._provider = None

    # ---------- 延迟加载（用到才 import / 建连接） ----------
    def _get_client(self):
        if self._client is None:
            import chromadb

            CHROMA_DIR.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        return self._client

    def _get_provider(self):
        if self._provider is None:
            self._provider = get_embedding_provider()
        return self._provider

    def _get_collection(self):
        """取 collection，并校验 embedding 维度/provider 一致性。"""
        if self._collection is None:
            client = self._get_client()
            provider = self._get_provider()
            existing = {c.name for c in client.list_collections()}
            if self.collection_name in existing:
                collection = client.get_collection(name=self.collection_name)
                meta = collection.metadata or {}
                stored_provider = meta.get("embedding_provider")
                stored_dim = meta.get("embedding_dim")
                if stored_provider not in (None, provider.name) or \
                   stored_dim not in (None, provider.dim):
                    raise RuntimeError(
                        f"知识库 '{self.collection_name}' 已用 embedding "
                        f"{stored_provider}@{stored_dim}维 建立，"
                        f"现配置为 {provider.name}@{provider.dim}维。"
                        f"向量空间不可比——请清空 data/chroma_db 后重建索引。"
                    )
            else:
                collection = client.create_collection(
                    name=self.collection_name,
                    metadata={
                        "hnsw:space": "cosine",
                        "embedding_provider": provider.name,
                        "embedding_dim": provider.dim,
                    },
                )
            self._collection = collection
        return self._collection

    # ---------- 对外 API ----------
    def add_documents(self, documents, metadatas=None, ids=None):
        """写入文档片段。

        :param documents: list[str] 切片后的文本块
        :param metadatas: list[dict] 每个块的元数据（source/title/kb_type/chunk_index…）
        :param ids: list[str] 唯一 id；缺省自动生成
        :return: 写入条数
        """
        if ids is None:
            ids = [f"{self.collection_name}_{i}" for i in range(len(documents))]
        embeddings = self._get_provider().embed(documents, is_query=False)
        self._get_collection().add(
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
            ids=ids,
        )
        return len(documents)

    def search(self, query: str, top_k: int = 5):
        """语义检索，返回最相似的 top_k 个片段。

        :return: list[(document, metadata, distance)]，按距离升序（最相似在前）
        """
        q_emb = self._get_provider().embed([query], is_query=True)
        res = self._get_collection().query(
            query_embeddings=q_emb,
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )
        docs = res["documents"][0]
        metas = res["metadatas"][0]
        dists = res["distances"][0]
        return list(zip(docs, metas, dists))

    def delete_by_source(self, source: str):
        """删除某个文档来源的全部片段（重新上传/更新时用）。"""
        self._get_collection().delete(where={"source": source})

    def count(self) -> int:
        return self._get_collection().count()

    def reset_collection(self):
        """清空该 collection（测试 / 重建知识库用）。"""
        try:
            self._get_client().delete_collection(name=self.collection_name)
        except Exception:
            pass
        self._collection = None
