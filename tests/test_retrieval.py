import pytest

from cbn_rag.indexes import DenseIndex, IndexMismatch
from cbn_rag.retrieval import rrf_fuse, weighted_fuse


def test_rrf_rewards_agreement_between_retrievers():
    fused = rrf_fuse({"dense": ["a", "b", "c"], "sparse": ["c", "a", "d"]}, {}, k=60)
    ids = [cid for cid, _ in fused]
    assert ids[:2] == ["a", "c"]  # both retrievers found them
    assert dict(fused)["a"] == pytest.approx(1 / 61 + 1 / 62)


def test_rrf_weights_shift_the_balance():
    fused = rrf_fuse({"dense": ["a"], "sparse": ["b"]}, {"dense": 1.0, "sparse": 2.0}, k=60)
    assert fused[0][0] == "b"


def test_weighted_fusion_normalises_each_retriever():
    fused = weighted_fuse(
        {"dense": [("a", 0.9), ("b", 0.5)], "sparse": [("b", 40.0), ("c", 10.0)]},
        {"dense": 1.0, "sparse": 1.0},
    )
    scores = dict(fused)
    assert scores["b"] == pytest.approx(0.5)  # 0 from dense, 1 from sparse, averaged
    assert scores["a"] == pytest.approx(0.5)
    assert scores["c"] == pytest.approx(0.0)


def test_sparse_search_finds_exact_reference_number(pipeline):
    hits = pipeline.search("TED/FEM/FPC/GEN/01/012", mode="sparse")
    assert hits and hits[0].chunk.source == "fx_reporting.txt"


def test_hybrid_search_records_both_ranks(pipeline):
    hits = pipeline.search("weekly cash withdrawal limit for individuals", mode="hybrid")
    top = hits[0]
    assert top.chunk.source == "cash_withdrawal_2022.txt"
    assert set(top.ranks) == {"dense", "sparse"}


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid"])
def test_every_mode_returns_at_most_top_k(pipeline, mode):
    assert 0 < len(pipeline.search("minimum capital for banks", top_k=2, mode=mode)) <= 2


def test_reingest_only_embeds_changed_chunks(pipeline, settings):
    first_calls = pipeline.embedder.calls
    report = pipeline.ingest()
    assert report.embedded == 0 and report.removed == 0
    assert pipeline.embedder.calls == first_calls

    (settings.raw_dir / "fx_reporting.txt").unlink()
    report = pipeline.ingest()
    assert report.embedded == 0 and report.removed > 0
    assert all(h.chunk.source != "fx_reporting.txt" for h in pipeline.search("foreign exchange", mode="dense"))


def test_index_built_with_another_embedder_is_refused(pipeline, settings):
    with pytest.raises(IndexMismatch):
        DenseIndex(settings.chroma_dir, settings.collection, "other-model@768")
