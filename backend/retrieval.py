"""Dense retrieval, Reciprocal Rank Fusion and Cross-Encoder reranking."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from bm25 import BM25
from evidence import EvidenceDocument


class DenseSearch(Protocol):
    def search(self, query: str, documents: list[EvidenceDocument], top_k: int) -> list[tuple[str, float]]: ...


class Reranker(Protocol):
    def score(self, query: str, documents: list[EvidenceDocument]) -> list[float]: ...


class QdrantDenseSearch:
    def __init__(self, model_name="sentence-transformers/all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name)
        self.lock = Lock()

    def search(self, query, documents, top_k):
        if not documents or top_k <= 0:
            return []
        from qdrant_client import QdrantClient, models
        # Encode query and documents independently with the same Bi-Encoder.
        with self.lock:
            vectors = self.model.encode([d.text for d in documents], normalize_embeddings=True, convert_to_numpy=True)
            query_vector = self.model.encode([query], normalize_embeddings=True, convert_to_numpy=True)[0]
        # Fresh isolated index for the current incident. No stale or cross-incident logs.
        # Local in-memory mode is a learning/MVP choice, not a scalable persistent store.
        client = QdrantClient(":memory:")
        try:
            client.create_collection(collection_name="evidence", vectors_config=models.VectorParams(size=len(query_vector), distance=models.Distance.COSINE))
            points = [models.PointStruct(id=str(uuid5(NAMESPACE_URL, d.id)), vector=v.tolist(), payload={"evidence_id": d.id}) for d, v in zip(documents, vectors)]
            client.upsert(collection_name="evidence", points=points, wait=True)
            hits = client.query_points(collection_name="evidence", query=query_vector.tolist(), limit=min(top_k, len(documents)), with_payload=True).points
            return [(hit.payload["evidence_id"], float(hit.score)) for hit in hits]
        finally:
            client.close()


class CrossEncoderReranker:
    def __init__(self, model_name="cross-encoder/ms-marco-MiniLM-L6-v2"):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(model_name)
        self.lock = Lock()

    def score(self, query, documents):
        if not documents:
            return []
        # Unlike the Bi-Encoder, the model jointly processes each text pair.
        pairs = [(query, d.text) for d in documents]
        with self.lock:
            return [float(score) for score in self.model.predict(pairs)]


def reciprocal_rank_fusion(rankings: list[list[str]], k=60) -> dict[str, float]:
    if k < 0:
        raise ValueError("k must be nonnegative")
    scores = defaultdict(float)
    for ranking in rankings:
        # Duplicate IDs cannot collect extra votes within one ranking.
        for rank, doc_id in enumerate(dict.fromkeys(ranking), start=1):
            scores[doc_id] += 1 / (k + rank)
    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))


@dataclass(frozen=True)
class SearchHit:
    document: EvidenceDocument
    bm25_score: float | None
    vector_score: float | None
    rrf_score: float
    rerank_score: float | None


class HybridRetriever:
    def __init__(self, dense: DenseSearch, reranker: Reranker):
        self.dense = dense
        self.reranker = reranker

    def search(self, query: str, documents: list[EvidenceDocument], top_k=5,
               candidate_k=20, rerank=True) -> list[SearchHit]:
        if not query.strip():
            raise ValueError("query cannot be blank")
        if not 1 <= top_k <= candidate_k:
            raise ValueError("require 1 <= top_k <= candidate_k")
        if not documents:
            return []
        by_id = {d.id: d for d in documents}
        if len(by_id) != len(documents):
            raise ValueError("evidence IDs must be unique")
        # 1. Retrieve independently; original scores are kept for debugging only.
        sparse = dict(BM25(documents).search(query, candidate_k))
        dense = dict(self.dense.search(query, documents, candidate_k))
        # 2. Fuse ranks rather than adding incomparable scores.
        fused = reciprocal_rank_fusion([list(sparse), list(dense)])
        # 3. Retain the best candidate_k fused candidates for expensive reranking.
        ids = list(fused)[:candidate_k]
        rerank_scores = {}
        if rerank and ids:
            values = self.reranker.score(query, [by_id[i] for i in ids])
            if len(values) != len(ids):
                raise ValueError("reranker returned an unexpected number of scores")
            rerank_scores = dict(zip(ids, values))
            ids.sort(key=lambda i: (-rerank_scores[i], -fused[i], i))
        # 4. Return evidence and every stage's score, not a root-cause verdict.
        return [SearchHit(by_id[i], sparse.get(i), dense.get(i), fused[i], rerank_scores.get(i)) for i in ids[:top_k]]


@lru_cache(maxsize=1)
def _load_retriever() -> HybridRetriever:
    # Loaded on the first search, not on Day 1 application startup.
    return HybridRetriever(QdrantDenseSearch(), CrossEncoderReranker())


_load_lock = Lock()


def get_retriever() -> HybridRetriever:
    # Avoid duplicate model initialization from simultaneous first requests.
    with _load_lock:
        return _load_retriever()
