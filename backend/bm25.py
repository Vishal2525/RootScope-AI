"""BM25 from first principles: TF, IDF, length normalization."""
import math
import re
from collections import Counter
from evidence import EvidenceDocument


def tokenize(text: str) -> list[str]:
    # Preserve technical identifiers (DB_CONN_TIMEOUT, payment-service).
    # Also index their individual components for partial keyword matching.
    tokens = re.findall(r"[a-z0-9]+(?:[_-][a-z0-9]+)*", text.lower())
    result = []
    for token in tokens:
        result.append(token)
        if "_" in token or "-" in token:
            result.extend(re.split(r"[_-]", token))
    return result


class BM25:
    def __init__(self, documents: list[EvidenceDocument], k1=1.5, b=0.75):
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("k1 must be positive and b must be between 0 and 1")
        self.documents = documents
        self.k1, self.b = k1, b
        corpus = [tokenize(doc.text) for doc in documents]
        self.tf = [Counter(tokens) for tokens in corpus]
        self.lengths = [len(tokens) for tokens in corpus]
        self.avgdl = sum(self.lengths) / len(corpus) if corpus else 0.0
        # Document frequency: count documents containing each term once.
        self.df = Counter(term for tokens in corpus for term in set(tokens))
        self.n = len(corpus)

    def idf(self, term: str) -> float:
        df = self.df[term]
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def score(self, query: str, index: int) -> float:
        if not self.avgdl:
            return 0.0
        score = 0.0
        # Treat each query term once; repeated terms do not inflate its weight.
        for term in dict.fromkeys(tokenize(query)):
            frequency = self.tf[index][term]
            if not frequency:
                continue
            normalization = self.k1 * (1 - self.b + self.b * self.lengths[index] / self.avgdl)
            score += self.idf(term) * frequency * (self.k1 + 1) / (frequency + normalization)
        return score

    def search(self, query: str, top_k=10) -> list[tuple[str, float]]:
        if top_k <= 0:
            return []
        ranked = [(doc.id, self.score(query, i)) for i, doc in enumerate(self.documents)]
        # A zero-score document is not a keyword match.
        return sorted((x for x in ranked if x[1] > 0), key=lambda x: (-x[1], x[0]))[:top_k]
