"""
Gap Analyzer — sentence-transformer embeddings + cosine similarity.

Model: all-MiniLM-L6-v2
- 5x faster than all-mpnet-base-v2 with half the vector dimensions (384 vs 768)
- Accuracy tradeoff is acceptable for sentence-level overlap detection
- Threshold tuning would require a labelled dataset; using spec default of 0.72

Cosine similarity is computed as dot product on L2-normalised vectors,
which sentence-transformers normalises by default via normalize_embeddings=True.

Chunk embedding cache: keyed by SHA-256 of the content string. Re-encoding the
same content on every request wastes ~50–200ms per call. The cache is unbounded
in-process memory — fine for a single-worker dev server, would need an LRU or
Redis layer in production.
"""

import hashlib
import numpy as np
from sentence_transformers import SentenceTransformer
import spacy

_model: SentenceTransformer | None = None
_nlp = None
_chunk_cache: dict[str, tuple[list[str], np.ndarray]] = {}
SIMILARITY_THRESHOLD = 0.72
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return _model


def _get_nlp():
    global _nlp
    if _nlp is None:
        _nlp = spacy.load("en_core_web_sm", disable=["ner", "tagger", "lemmatizer"])
    return _nlp


def _chunk_content(text: str) -> list[str]:
    """Split content into sentence-level chunks using spaCy sentencizer.
    Filters chunks shorter than 5 words — too short to carry meaningful signal.
    """
    nlp = _get_nlp()
    doc = nlp(text)
    return [s.text.strip() for s in doc.sents if len(s.text.split()) >= 5]


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    # vectors are already L2-normalised — dot product == cosine similarity
    return float(np.dot(a, b))


def _get_chunk_embeddings(content: str, model: SentenceTransformer) -> tuple[list[str], np.ndarray]:
    """Return (chunks, embeddings) for content, using the in-process cache."""
    key = hashlib.sha256(content.encode()).hexdigest()
    if key not in _chunk_cache:
        chunks = _chunk_content(content)
        if chunks:
            embeddings = model.encode(chunks, normalize_embeddings=True)
        else:
            embeddings = np.empty((0, model.get_sentence_embedding_dimension()))
        _chunk_cache[key] = (chunks, embeddings)
    return _chunk_cache[key]


def analyze_gaps(sub_queries: list[dict], content: str) -> list[dict]:
    """
    For each sub-query dict {"type": ..., "query": ...},
    compute max cosine similarity against all content chunks.
    Returns the same dicts enriched with "covered" and "similarity_score".
    """
    model = _get_model()

    chunks, chunk_embeddings = _get_chunk_embeddings(content, model)
    if not chunks:
        return [
            {**sq, "covered": False, "similarity_score": 0.0}
            for sq in sub_queries
        ]

    query_texts = [sq["query"] for sq in sub_queries]
    query_embeddings = model.encode(query_texts, normalize_embeddings=True)

    result = []
    for sq, q_emb in zip(sub_queries, query_embeddings):
        similarities = [_cosine_similarity(q_emb, c_emb) for c_emb in chunk_embeddings]
        max_sim = max(similarities)
        result.append({
            **sq,
            "covered": max_sim >= SIMILARITY_THRESHOLD,
            "similarity_score": round(max_sim, 4),
        })

    return result
