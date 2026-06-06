import time

# Known entries ingested once for the whole session
ENTRIES = [
    {"url": "https://docs.python.org",   "title": "Python Documentation",      "visit_time": int(time.time()) - 1 * 86400},
    {"url": "https://github.com",         "title": "GitHub code repository",    "visit_time": int(time.time()) - 3 * 86400},
    {"url": "https://arxiv.org/ml",       "title": "Machine Learning Papers",   "visit_time": int(time.time()) - 10 * 86400},
    {"url": "https://old-site.com",       "title": "Old visited site",          "visit_time": int(time.time()) - 60 * 86400},
]

KNOWN_URLS = {e["url"] for e in ENTRIES}


def test_ingest(client):
    response = client.post("/ingest", json={"entries": ENTRIES})
    assert response.status_code == 200
    assert response.json() == {"ingested": len(ENTRIES)}


def test_retrieve_returns_known_urls(client):
    response = client.post("/chat", json={"query": "python programming"})
    assert response.status_code == 200
    hits = response.json()["hits"]
    assert len(hits) > 0
    for hit in hits:
        assert hit["metadata"]["url"] in KNOWN_URLS


def test_retrieve_hit_has_required_fields(client):
    response = client.post("/chat", json={"query": "github"})
    hits = response.json()["hits"]
    assert len(hits) > 0
    for hit in hits:
        assert "id" in hit
        assert "score" in hit
        assert "metadata" in hit
        meta = hit["metadata"]
        assert "url" in meta
        assert "title" in meta
        assert "domain" in meta
        assert "visit_time" in meta



def test_retrieve_time_filter_excludes_old(client):
    """'last week' filter should exclude the 60-day-old entry."""
    response = client.post("/chat", json={"query": "last week sites"})
    hits = response.json()["hits"]
    returned_urls = {h["metadata"]["url"] for h in hits}
    assert "https://old-site.com" not in returned_urls


def test_ingest_deduplication(client):
    """Re-ingesting the same URL should not increase the count in ChromaDB."""
    from services import vectorstore
    before = len(vectorstore.collection.get()["ids"])

    client.post("/ingest", json={"entries": [ENTRIES[0]]})

    after = len(vectorstore.collection.get()["ids"])
    assert after == before


def test_ingest_missing_title_falls_back_to_url(client):
    entry = {"url": "https://no-title.com", "visit_time": int(time.time())}
    response = client.post("/ingest", json={"entries": [entry]})
    assert response.status_code == 200
    assert response.json()["ingested"] == 1
