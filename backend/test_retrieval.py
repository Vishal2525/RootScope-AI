import math
import pytest
from bm25 import BM25, tokenize
from evidence import EvidenceDocument, build_evidence
from retrieval import HybridRetriever, reciprocal_rank_fusion
from evaluation import recall_at_k, precision_at_k, reciprocal_rank


DOCS = [EvidenceDocument("D1", "DB_CONN_TIMEOUT payment-service", "log"),
        EvidenceDocument("D2", "All database connections occupied", "runbook"),
        EvidenceDocument("D3", "payment-service deployment successful", "log"),
        EvidenceDocument("D4", "database resource saturation", "runbook")]


class FakeDense:
    def search(self, query, documents, top_k):
        return [(i, s) for i, s in [("D2", .94), ("D4", .86), ("D1", .78)] if i in {d.id for d in documents}][:top_k]


class FakeReranker:
    def score(self, query, documents):
        return [{"D2": .97, "D1": .85, "D4": .72, "D3": .19}[d.id] for d in documents]


def test_tokenize_technical_identifiers():
    assert tokenize("DB_CONN_TIMEOUT payment-service") == ["db_conn_timeout", "db", "conn", "timeout", "payment-service", "payment", "service"]


def test_bm25_exact_match():
    assert BM25(DOCS).search("DB_CONN_TIMEOUT payment-service")[0][0] == "D1"


def test_idf_rare_terms():
    engine = BM25(DOCS)
    assert engine.idf("db_conn_timeout") > engine.idf("database")


def test_bm25_no_match():
    assert BM25(DOCS).search("unmatchedkeyword") == []


def test_bm25_empty_corpus():
    assert BM25([]).search("timeout") == []


def test_rrf_dry_run():
    scores = reciprocal_rank_fusion([["D1", "D3", "D2"], ["D2", "D4", "D1"]])
    assert math.isclose(scores["D1"], 1/61 + 1/63)
    assert scores["D1"] == scores["D2"]
    assert scores["D3"] == scores["D4"]
    assert list(scores) == ["D1", "D2", "D3", "D4"]


def test_rrf_duplicate_ids_do_not_vote_twice():
    assert reciprocal_rank_fusion([["D1", "D1"]]) == {"D1": 1/61}


def test_rrf_empty():
    assert reciprocal_rank_fusion([[], []]) == {}


def test_hybrid_reranker_promotes_semantic_evidence():
    retriever = HybridRetriever(FakeDense(), FakeReranker())
    hits = retriever.search("DB_CONN_TIMEOUT payment-service", DOCS, 2, 4)
    assert [h.document.id for h in hits] == ["D2", "D1"]
    assert hits[0].bm25_score is None
    assert hits[0].vector_score == .94


def test_hybrid_without_rerank():
    hits = HybridRetriever(FakeDense(), FakeReranker()).search("DB_CONN_TIMEOUT payment-service", DOCS, 2, 4, False)
    assert hits[0].document.id == "D1"
    assert all(h.rerank_score is None for h in hits)


def test_hybrid_empty():
    assert HybridRetriever(FakeDense(), FakeReranker()).search("timeout", []) == []


def test_hybrid_invalid_limits():
    with pytest.raises(ValueError):
        HybridRetriever(FakeDense(), FakeReranker()).search("timeout", DOCS, 5, 2)


def test_evidence_preserves_provenance():
    log = {"id": "L1", "incident_id": "I1", "timestamp": "2026-12-09T10:00:03Z", "service": "payment-service", "level": "ERROR", "message": "DB_CONN_TIMEOUT", "trace_id": "T1"}
    docs = build_evidence([log])
    assert docs[0].id == "log:L1"
    assert docs[0].metadata["trace_id"] == "T1"
    assert docs[0].metadata["kind"] == "observed"
    assert docs[1].metadata["kind"] == "reference"


def test_long_logs_chunked_without_losing_tail():
    log = {"id": "L1", "incident_id": "I1", "service": "payment", "level": "ERROR", "message": "a"*700 + "END"}
    docs = build_evidence([log], runbooks=[])
    assert len(docs) == 2 and docs[-1].text.endswith("END")
    assert docs[0].id != docs[1].id


def test_metrics():
    assert recall_at_k(["A", "B"], {"B", "C"}, 2) == .5
    assert precision_at_k(["A", "B"], {"B", "C"}, 2) == .5
    assert reciprocal_rank(["A", "B"], {"B"}) == .5


def test_real_models_and_qdrant():
    """Opt in with ROOTSCOPE_REAL_MODELS=1 after installing requirements."""
    import os
    if os.getenv("ROOTSCOPE_REAL_MODELS") != "1":
        pytest.skip("real-model smoke test is opt-in")
    from retrieval import get_retriever
    docs = build_evidence([])
    hits = get_retriever().search("DB_CONN_TIMEOUT database connections", docs, 2, 4)
    assert len(hits) == 2
    assert all(math.isfinite(h.rrf_score) and math.isfinite(h.rerank_score) for h in hits)
    assert any(h.vector_score is not None for h in hits)
    assert all(h.document.id in {d.id for d in docs} for h in hits)
