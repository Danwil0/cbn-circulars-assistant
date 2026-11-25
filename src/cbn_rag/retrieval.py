"""Hybrid retrieval: run dense and BM25 search, then fuse the two rankings."""

import logging
from typing import Literal

from .embeddings import DailyQuotaExceeded, Embedder
from .indexes import ChunkStore, DenseIndex, SparseIndex
from .models import ScoredChunk

log = logging.getLogger(__name__)

Mode = Literal["hybrid", "dense", "sparse"]
Fusion = Literal["rrf", "weighted"]


def rrf_fuse(
    rankings: dict[str, list[str]], weights: dict[str, float], k: int = 60
) -> list[tuple[str, float]]:
    """Weighted Reciprocal Rank Fusion: score(d) = sum over retrievers of w / (k + rank).

    Only ranks are used, so BM25 scores (unbounded) and cosine similarities (0..1)
    never have to be put on the same scale.
    """
    scores: dict[str, float] = {}
    for name, ids in rankings.items():
        for rank, cid in enumerate(ids, start=1):
            scores[cid] = scores.get(cid, 0.0) + weights.get(name, 1.0) / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


def weighted_fuse(
    results: dict[str, list[tuple[str, float]]], weights: dict[str, float]
) -> list[tuple[str, float]]:
    """Min-max normalise each retriever's scores to 0..1, then take a weighted sum."""
    total = sum(weights.get(name, 1.0) for name in results) or 1.0
    scores: dict[str, float] = {}
    for name, hits in results.items():
        if not hits:
            continue
        values = [s for _, s in hits]
        lo, hi = min(values), max(values)
        span = hi - lo
        for cid, s in hits:
            norm = (s - lo) / span if span else 1.0
            scores[cid] = scores.get(cid, 0.0) + weights.get(name, 1.0) * norm / total
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


class HybridRetriever:
    def __init__(
        self,
        store: ChunkStore,
        dense: DenseIndex,
        sparse: SparseIndex,
        embedder: Embedder,
        candidate_k: int = 20,
        fusion: Fusion = "rrf",
        rrf_k: int = 60,
        dense_weight: float = 1.0,
        sparse_weight: float = 1.0,
    ):
        self.store = store
        self.dense = dense
        self.sparse = sparse
        self.embedder = embedder
        self.candidate_k = candidate_k
        self.fusion = fusion
        self.rrf_k = rrf_k
        self.weights = {"dense": dense_weight, "sparse": sparse_weight}

    def search(self, query: str, top_k: int = 6, mode: Mode = "hybrid") -> list[ScoredChunk]:
        results: dict[str, list[tuple[str, float]]] = {}
        if mode in ("hybrid", "dense"):
            try:
                results["dense"] = self.dense.search(self.embedder.embed_query(query), self.candidate_k)
            except DailyQuotaExceeded:
                if mode == "dense":
                    raise
                # Better a keyword-only answer than none: BM25 needs no API call.
                log.warning("Embedding quota used up for today; searching by keywords only")
        if mode in ("hybrid", "sparse"):
            results["sparse"] = self.sparse.search(query, self.candidate_k)

        if mode == "hybrid":
            if self.fusion == "rrf":
                rankings = {name: [cid for cid, _ in hits] for name, hits in results.items()}
                fused = rrf_fuse(rankings, self.weights, self.rrf_k)
            else:
                fused = weighted_fuse(results, self.weights)
        else:
            fused = results[mode]

        ranks = {
            name: {cid: rank for rank, (cid, _) in enumerate(hits, start=1)}
            for name, hits in results.items()
        }
        out = []
        for cid, score in fused:
            chunk = self.store.by_id.get(cid)
            if chunk is None:  # vector left over from a chunk no longer in the store
                continue
            chunk_ranks = {name: r[cid] for name, r in ranks.items() if cid in r}
            out.append(ScoredChunk(chunk=chunk, score=score, ranks=chunk_ranks))
            if len(out) == top_k:
                break
        return out
