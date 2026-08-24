"""CORE-4 向量库封装单元测试。

注意：本测试会真实加载本地 bge-base-zh 模型（首次约 400MB 下载），
因此也是「验证 embedding 真能跑通」的集成测试，不只是纯逻辑。
不依赖 LLM Key，独立可跑。
"""
from core.vectorstore import VectorStore


def test_add_and_search():
    """写入 3 个片段，检索最相似片段应命中『年假』那条。"""
    vs = VectorStore("test_unit")
    vs.reset_collection()
    chunks = [
        "员工年假按规定每年可休5天，满10年工龄可休10天，需提前一周申请。",
        "差旅报销需提交发票原件，并在系统内走部门经理审批流程。",
        "销售提成按季度结算，比例为当季销售额的3%，次月发放。",
    ]
    ids = [f"doc_{i}" for i in range(len(chunks))]
    metas = [
        {"source": "hr_policy.pdf", "chunk_index": i, "kb_type": "hr"}
        for i in range(len(chunks))
    ]
    n = vs.add_documents(chunks, metas, ids)
    assert n == 3

    hits = vs.search("年假最多可以休几天？", top_k=1)
    assert len(hits) == 1
    assert "年假" in hits[0][0]
    assert hits[0][2] < 1.0  # 余弦距离应明显小于 1（确实相似）

    vs.reset_collection()


def test_delete_by_source():
    """按 source 删除某文档的全部片段。"""
    vs = VectorStore("test_unit2")
    vs.reset_collection()
    vs.add_documents(
        ["内容A", "内容B"],
        [{"source": "a.txt"}, {"source": "b.txt"}],
        ["id1", "id2"],
    )
    assert vs.count() == 2
    vs.delete_by_source("a.txt")
    assert vs.count() == 1
    vs.reset_collection()
