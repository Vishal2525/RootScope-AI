"""Evaluate retrieval using labeled relevant IDs (not LLM answers)."""
from evidence import build_evidence
from bm25 import BM25
from retrieval import get_retriever


def recall_at_k(ranked_ids, relevant_ids, k):
    return len(set(ranked_ids[:k]) & set(relevant_ids)) / len(set(relevant_ids)) if relevant_ids else 0.0


def precision_at_k(ranked_ids, relevant_ids, k):
    return len(set(ranked_ids[:k]) & set(relevant_ids)) / k if k > 0 else 0.0


def reciprocal_rank(ranked_ids, relevant_ids):
    relevant = set(relevant_ids)
    return next((1 / rank for rank, doc in enumerate(ranked_ids, 1) if doc in relevant), 0.0)


def main():
    docs = build_evidence([])
    cases = [
        ("DB_CONN_TIMEOUT", {"runbook:database-pool"}),
        ("all database connections occupied", {"runbook:database-pool"}),
        ("cache requests taking too long", {"runbook:redis"}),
        ("expired authentication token", {"runbook:auth"}),
        ("unhealthy upstream returns 503", {"runbook:gateway"}),
    ]
    retriever = get_retriever()
    bm25 = BM25(docs)
    totals = {name: [] for name in ("BM25", "Dense", "Hybrid RRF", "Hybrid + rerank")}
    k = 2
    for query, relevant in cases:
        rankings = {
            "BM25": [i for i, _ in bm25.search(query, k)],
            "Dense": [i for i, _ in retriever.dense.search(query, docs, k)],
            "Hybrid RRF": [h.document.id for h in retriever.search(query, docs, k, 4, False)],
            "Hybrid + rerank": [h.document.id for h in retriever.search(query, docs, k, 4, True)],
        }
        print(f"\nQuery: {query}")
        for name, ids in rankings.items():
            totals[name].append((recall_at_k(ids, relevant, k), precision_at_k(ids, relevant, k), reciprocal_rank(ids, relevant)))
            print(f"  {name}: {ids}")
    print("\nMethod                   Recall@2  Precision@2  MRR@2")
    for name, scores in totals.items():
        r, p, m = (sum(col) / len(scores) for col in zip(*scores))
        print(f"{name:24} {r:8.3f} {p:12.3f} {m:7.3f}")
    print("Toy runbook-only evaluation; expand with labeled real incident evidence.")


if __name__ == "__main__":
    main()
