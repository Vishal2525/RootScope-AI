"""Dense retrieval, RRF, Cross-Encoder and Day 5 observability."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from bm25 import BM25
from evidence import EvidenceDocument

# DAY 5 - Observability
from day5_observability import span


# =============================================
# 1. INTERFACES
# =============================================

class DenseSearch(Protocol):

    def search(
        self,
        query: str,
        documents: list[EvidenceDocument],
        top_k: int
    ) -> list[tuple[str, float]]:

        ...


class Reranker(Protocol):

    def score(
        self,
        query: str,
        documents: list[EvidenceDocument]
    ) -> list[float]:

        ...


# =============================================
# 2. DENSE RETRIEVAL WITH QDRANT
# =============================================

class QdrantDenseSearch:

    def __init__(
        self,
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    ):

        # DAY 5: Measure cold-start model loading.
        with span("embedding_model_loading"):

            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(model_name)

        self.lock = Lock()


    def search(self, query, documents, top_k):

        if not documents or top_k <= 0:
            return []

        with span("dense_search"):

            from qdrant_client import QdrantClient, models

            # STEP 1: Convert documents and query into vectors.
            with span("embedding_generation"):

                with self.lock:

                    # Measure document embedding latency.
                    with span("document_embeddings"):

                        vectors = self.model.encode(
                            [d.text for d in documents],
                            normalize_embeddings=True,
                            convert_to_numpy=True
                        )

                    # Measure query embedding latency.
                    with span("query_embedding"):

                        query_vector = self.model.encode(
                            [query],
                            normalize_embeddings=True,
                            convert_to_numpy=True
                        )[0]

            # STEP 2: Create a new isolated Qdrant index.
            with span("qdrant_client_initialization"):

                client = QdrantClient(":memory:")

            try:

                with span("qdrant_collection_creation"):

                    client.create_collection(
                        collection_name="evidence",
                        vectors_config=models.VectorParams(

                            size=len(query_vector),

                            distance=models.Distance.COSINE
                        )
                    )

                # STEP 3: Prepare vector points.
                with span("qdrant_point_preparation"):

                    points = [
                        models.PointStruct(

                            id=str(uuid5(NAMESPACE_URL, d.id)),

                            vector=v.tolist(),

                            payload={
                                "evidence_id": d.id
                            }

                        )

                        for d, v in zip(documents, vectors)
                    ]

                # STEP 4: Store vectors in Qdrant.
                with span("qdrant_upsert"):

                    client.upsert(
                        collection_name="evidence",
                        points=points,
                        wait=True
                    )

                # STEP 5: Similarity search.
                with span("qdrant_vector_search"):

                    hits = client.query_points(

                        collection_name="evidence",

                        query=query_vector.tolist(),

                        limit=min(top_k, len(documents)),

                        with_payload=True

                    ).points

                    return [
                        (
                            hit.payload["evidence_id"],
                            float(hit.score)
                        )

                        for hit in hits
                    ]

            finally:

                with span("qdrant_client_close"):

                    client.close()


# =============================================
# 3. CROSS-ENCODER RERANKER
# =============================================

class CrossEncoderReranker:

    def __init__(
        self,
        model_name="cross-encoder/ms-marco-MiniLM-L6-v2"
    ):

        # DAY 5: Measure reranker model loading.
        with span("cross_encoder_model_loading"):

            from sentence_transformers import CrossEncoder

            self.model = CrossEncoder(model_name)

        self.lock = Lock()


    def score(self, query, documents):

        if not documents:
            return []

        with span("cross_encoder_scoring"):

            # Construct query-document pairs.
            pairs = [
                (query, d.text)
                for d in documents
            ]

            with self.lock:

                with span("cross_encoder_prediction"):

                    return [
                        float(score)

                        for score in self.model.predict(pairs)
                    ]


# =============================================
# 4. RECIPROCAL RANK FUSION
# =============================================

def reciprocal_rank_fusion(
    rankings: list[list[str]],
    k=60
) -> dict[str, float]:

    if k < 0:

        raise ValueError("k must be nonnegative")

    with span("reciprocal_rank_fusion"):

        scores = defaultdict(float)

        for ranking in rankings:

            # Duplicate IDs cannot receive extra votes
            # within the same ranking.

            for rank, doc_id in enumerate(
                dict.fromkeys(ranking),
                start=1
            ):

                scores[doc_id] += 1 / (k + rank)

        return dict(
            sorted(
                scores.items(),
                key=lambda item: (-item[1], item[0])
            )
        )


# =============================================
# 5. SEARCH RESULT MODEL
# =============================================

@dataclass(frozen=True)
class SearchHit:

    document: EvidenceDocument

    bm25_score: float | None

    vector_score: float | None

    rrf_score: float

    rerank_score: float | None


# =============================================
# 6. HYBRID RETRIEVER
# =============================================

class HybridRetriever:

    def __init__(
        self,
        dense: DenseSearch,
        reranker: Reranker
    ):

        self.dense = dense
        self.reranker = reranker


    def search(
        self,
        query: str,
        documents: list[EvidenceDocument],
        top_k=5,
        candidate_k=20,
        rerank=True
    ) -> list[SearchHit]:

        # DAY 5: Parent span for the retrieval pipeline.
        with span("hybrid_retriever_search"):

            # STEP 1: Validate input.
            with span("retrieval_input_validation"):

                if not query.strip():

                    raise ValueError(
                        "query cannot be blank"
                    )

                if not 1 <= top_k <= candidate_k:

                    raise ValueError(
                        "require 1 <= top_k <= candidate_k"
                    )

                if not documents:
                    return []

                by_id = {
                    d.id: d
                    for d in documents
                }

                if len(by_id) != len(documents):

                    raise ValueError(
                        "evidence IDs must be unique"
                    )

            # STEP 2: BM25 keyword retrieval.
            with span("bm25_search"):

                sparse = dict(
                    BM25(documents).search(
                        query,
                        candidate_k
                    )
                )

            # STEP 3: Dense vector retrieval.
            with span("dense_retrieval"):

                dense = dict(
                    self.dense.search(
                        query,
                        documents,
                        candidate_k
                    )
                )

            # STEP 4: Fuse keyword and vector rankings.
            with span("rank_fusion"):

                fused = reciprocal_rank_fusion([
                    list(sparse),
                    list(dense)
                ])

            # STEP 5: Select fused candidates.
            with span("candidate_selection"):

                ids = list(fused)[:candidate_k]

            rerank_scores = {}

            # STEP 6: Cross-Encoder reranking.
            if rerank and ids:

                with span("reranking"):

                    values = self.reranker.score(
                        query,
                        [by_id[i] for i in ids]
                    )

                    if len(values) != len(ids):

                        raise ValueError(
                            "reranker returned an "
                            "unexpected number of scores"
                        )

                    rerank_scores = dict(zip(ids, values))

                    ids.sort(
                        key=lambda i: (

                            -rerank_scores[i],

                            -fused[i],

                            i

                        )
                    )

            # STEP 7: Return top-K evidence.
            with span("top_k_result_construction"):

                return [
                    SearchHit(

                        document=by_id[i],

                        bm25_score=sparse.get(i),

                        vector_score=dense.get(i),

                        rrf_score=fused[i],

                        rerank_score=rerank_scores.get(i)

                    )

                    for i in ids[:top_k]
                ]


# =============================================
# 7. RETRIEVER CACHING
# =============================================

@lru_cache(maxsize=1)
def _load_retriever() -> HybridRetriever:

    # Executes during the first retrieval only,
    # unless the cache is cleared.

    with span("retriever_cold_start"):

        return HybridRetriever(

            QdrantDenseSearch(),

            CrossEncoderReranker()

        )


_load_lock = Lock()


def get_retriever() -> HybridRetriever:

    # Prevent multiple simultaneous model loads.
    with span("get_retriever"):

        with _load_lock:

            return _load_retriever()