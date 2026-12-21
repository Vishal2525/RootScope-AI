from uuid import uuid4

from qdrant_client import QdrantClient, models

from tenant_scope import TenantScope


# Create an isolated in-memory vector database
client = QdrantClient(":memory:")

client.create_collection(
    collection_name="tenant_demo",

    vectors_config=models.VectorParams(
        size=3,
        distance=models.Distance.COSINE
    )
)


# Two organizations
company_a = uuid4()
company_b = uuid4()


scope_a = TenantScope(company_a, uuid4())

scope_b = TenantScope(company_b, uuid4())

# Another incident belonging to Company A
scope_a_other = TenantScope(company_a, uuid4())


# Add evidence
client.upsert(
    collection_name="tenant_demo",
    points=[

        models.PointStruct(
            id=1,
            vector=[1.0, 0.0, 0.0],
            payload=scope_a.evidence_payload(
                "Company A payment failure"
            )
        ),

        models.PointStruct(
            id=2,
            vector=[1.0, 0.0, 0.0],
            payload=scope_b.evidence_payload(
                "Company B private payment failure"
            )
        ),

        models.PointStruct(
            id=3,
            vector=[1.0, 0.0, 0.0],
            payload=scope_a_other.evidence_payload(
                "Another Company A incident"
            )
        )
    ]
)


# Search within Company A's selected incident
results = client.query_points(
    collection_name="tenant_demo",
    query=[1.0, 0.0, 0.0],

    query_filter=scope_a.qdrant_filter(),

    with_payload=True,
    limit=10
).points


assert len(results) == 1
assert results[0].id == 1

print("PASS: Cross-tenant evidence excluded")
print("PASS: Other incident evidence excluded")


# Verify BM25 document filtering
documents = [

    scope_a.evidence_payload("Payment failure"),

    scope_b.evidence_payload("Private payment logs"),

    scope_a_other.evidence_payload("Other incident")
]

filtered = scope_a.filter_documents(documents)

assert len(filtered) == 1

print("PASS: BM25 document scope verified")


# Verify workflow identifiers
run_id = uuid4()

assert scope_a.thread_id(run_id) != scope_b.thread_id(run_id)

print("PASS: Workflow thread IDs isolated")

print("ALL TENANT ISOLATION CHECKS PASSED")