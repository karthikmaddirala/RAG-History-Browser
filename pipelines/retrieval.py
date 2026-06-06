import time
from services import embeddings, vectorstore, bm25_index, time_extractor
from config import TOP_K


def _parse_query(query: str) -> tuple[str, dict | None]:
    """Returns (cleaned_query, time_filter_or_None)."""
    cleaned, days = time_extractor.extract(query)
    if days is None:
        return cleaned, None
    # Add a half-day buffer so "yesterday" always covers the full calendar day
    return cleaned, {"$gte": int(time.time()) - (days + 1) * 86400}


def _rrf(dense_hits, sparse_hits, k_final, c=60):
    """Reciprocal Rank Fusion."""
    scores: dict[str, float] = {}
    meta_by_id: dict[str, dict] = {}
    doc_by_id: dict[str, str] = {}
    distance_by_id: dict[str, float] = {}

    for rank, h in enumerate(dense_hits):
        scores[h["id"]] = scores.get(h["id"], 0) + 1 / (c + rank)
        meta_by_id[h["id"]] = h["metadata"]
        doc_by_id[h["id"]] = h["document"]
        distance_by_id[h["id"]] = h["distance"]

    for rank, h in enumerate(sparse_hits):
        scores[h["id"]] = scores.get(h["id"], 0) + 1 / (c + rank)
        meta_by_id[h["id"]] = h["metadata"]
        doc_by_id.setdefault(h["id"], h["metadata"].get("title", h["id"]))

    fused = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:k_final]
    return [
        {
            "id": i,
            "score": s,
            "metadata": meta_by_id[i],
            "document": doc_by_id[i],
            "distance": distance_by_id.get(i),
        }
        for i, s in fused
    ]


def _dedupe(hits: list[dict]) -> list[dict]:
    """Keep only the highest-ranked hit per URL."""
    seen: set[str] = set()
    out = []
    for h in hits:
        url = h["metadata"].get("url", h["id"])
        if url not in seen:
            seen.add(url)
            out.append(h)
    return out


def retrieve(query: str, k: int = TOP_K):
    cleaned, time_filter = _parse_query(query)
    qvec = embeddings.embed_texts([cleaned])[0]

    if time_filter:
        # ── Time query: get ALL docs in window, rank within that set ────
        # Semantic search alone would miss videos that don't match the query
        # words — we need every doc in the window so nothing is skipped.
        where = {"visit_time": time_filter}
        window_data = vectorstore.get_by_filter(where)
        window_ids  = window_data.get("ids") or []

        if not window_ids:
            return []

        # BM25 ranks by keyword match within the window
        sparse_hits = bm25_index.query(cleaned, k=len(window_ids), time_filter=time_filter)

        # Dense ranks by semantic similarity within the window
        fetch_k = min(len(window_ids), max(vectorstore.collection.count(), 1))
        raw = vectorstore.query(qvec, k=fetch_k, where=where)
        _ids  = (raw.get("ids")       or [[]])[0]
        _meta = (raw.get("metadatas") or [[]])[0]
        _docs = (raw.get("documents") or [[]])[0]
        _dist = (raw.get("distances") or [[]])[0]
        dense_hits = [
            {"id": _ids[i], "metadata": _meta[i], "document": _docs[i], "distance": _dist[i]}
            for i in range(len(_ids))
        ]

        fused = _rrf(dense_hits, sparse_hits, k_final=len(window_ids))
        return _dedupe(fused)[:k]

    else:
        # ── No time filter: pure semantic search ────────────────────────
        fetch_k = min(k * 4, max(vectorstore.collection.count(), 1))
        raw = vectorstore.query(qvec, k=fetch_k)
        _ids  = (raw.get("ids")       or [[]])[0]
        _meta = (raw.get("metadatas") or [[]])[0]
        _docs = (raw.get("documents") or [[]])[0]
        _dist = (raw.get("distances") or [[]])[0]
        dense_hits = [
            {"id": _ids[i], "metadata": _meta[i], "document": _docs[i], "distance": _dist[i]}
            for i in range(len(_ids))
        ]
        sparse_hits = bm25_index.query(cleaned, k=fetch_k)
        fused = _rrf(dense_hits, sparse_hits, k_final=fetch_k)
        return _dedupe(fused)[:k]
