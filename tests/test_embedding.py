"""embedding 可插拔抽象单元测试（纯逻辑，不加载大模型、不调 API）。

验证：工厂按配置返回实现、local 维度正确、智谱缺 key 报错、未知 provider 报错。
"""
import pytest

from core import config
from core.embedding import (
    EmbeddingProvider,
    LocalBgeEmbedding,
    ZhipuEmbedding,
    get_embedding_provider,
)


def test_factory_default_local(monkeypatch):
    """默认配置应返回本地 bge 实现，维度 768。"""
    monkeypatch.setattr(config, "EMBEDDING_PROVIDER", "local")
    provider = get_embedding_provider()
    assert isinstance(provider, LocalBgeEmbedding)
    assert provider.name == "local"
    assert provider.dim == 768
    assert isinstance(provider, EmbeddingProvider)


def test_zhipu_without_key_raises(monkeypatch):
    """智谱实现缺 key 时构造即报错，提示去配 ZHIPU_API_KEY。"""
    monkeypatch.setattr(config, "ZHIPU_API_KEY", "")
    with pytest.raises(RuntimeError, match="ZHIPU_API_KEY"):
        ZhipuEmbedding()


def test_unknown_provider_raises(monkeypatch):
    """未知 provider 名称应抛清晰 ValueError。"""
    monkeypatch.setattr(config, "EMBEDDING_PROVIDER", "banana")
    with pytest.raises(ValueError, match="未知 EMBEDDING_PROVIDER"):
        get_embedding_provider()
