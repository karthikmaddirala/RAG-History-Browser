from sentence_transformers import CrossEncoder

_model: CrossEncoder | None = None

def _get_model() -> CrossEncoder:
    global _model
    if _model is None:
        _model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    return _model

def rerank(query: str, hits: list[dict]) -> list[dict]:
    """Score each hit against the query and return hits sorted by cross-encoder score."""
    if not hits:
        return []
    pairs = [(query, h["document"]) for h in hits]
    scores = _get_model().predict(pairs)
    for hit, score in zip(hits, scores):
        hit["rerank_score"] = float(score)
    return sorted(hits, key=lambda h: h["rerank_score"], reverse=True)
