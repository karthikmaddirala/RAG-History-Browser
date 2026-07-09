# Architecture

This document describes how History RAG is structured and how data flows through it. For *why* each choice was made (alternatives, trade-offs), see **[DECISIONS.md](../DECISIONS.md)**.

<p align="center">
  <img src="workflow.svg" alt="Query workflow" width="100%">
</p>

---

## Components

```
┌───────────────────────────────┐        ┌───────────────────────────────┐
│  History sources              │        │  Clients                      │
│  • Chrome SQLite (sync.py)    │        │  • React frontend (Vite)      │
│  • Chrome extension (MV3)     │        │  • Chrome extension sidepanel │
│  • scripts/load_chrome_...    │        └──────────────┬────────────────┘
└──────────────┬────────────────┘                       │
               │ POST /ingest                            │ POST /chat (stream)
               ▼                                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                            FastAPI backend                                │
│                                                                           │
│  routes/api.py     /ingest  /chat  /sync  /reset  /health                 │
│  pipelines/        ingestion.py · retrieval.py                            │
│  services/         vectorstore · bm25_index · embeddings · reranker       │
│                    llm · time_extractor · sync                            │
│  main.py           lifespan: model-version guard, BM25 rebuild,           │
│                              background sync loop                          │
└───────────────┬──────────────────────────────────────┬────────────────────┘
                │                                        │
                ▼                                        ▼
        ┌───────────────┐                        ┌───────────────┐
        │   ChromaDB    │                        │    Ollama     │
        │ (local disk)  │                        │  (local LLM)  │
        └───────────────┘                        └───────────────┘
```

Everything runs locally. History never leaves the machine; the LLM is a local Ollama model.

---

## Layers

| Module | Responsibility |
|---|---|
| `routes/api.py` | HTTP surface. Owns the agentic `/chat` orchestration and streaming. |
| `pipelines/ingestion.py` | Filters noisy pages, cleans titles, builds doc strings, embeds, upserts, rebuilds BM25. |
| `pipelines/retrieval.py` | Time parsing, dense + sparse retrieval, RRF fusion, URL dedupe. |
| `services/vectorstore.py` | Thin ChromaDB wrapper (`PersistentClient`). |
| `services/bm25_index.py` | In-memory `BM25Okapi`, rebuilt from ChromaDB on startup and after ingest. |
| `services/embeddings.py` | Lazy-loaded `SentenceTransformer` singleton. |
| `services/reranker.py` | Lazy-loaded `CrossEncoder` (`ms-marco-MiniLM-L-6-v2`). |
| `services/llm.py` | Streaming client for Ollama `/api/chat`. |
| `services/time_extractor.py` | Regex temporal-phrase extractor → `(cleaned_query, days_ago)`. |
| `services/sync.py` | Reads Chrome's SQLite DB directly; runs on startup + every 30 min. |
| `config.py` | All configuration via env vars. |
| `main.py` | App lifespan: model-version guard, initial BM25 rebuild, background sync task. |

---

## Data flow: ingestion

`POST /ingest` (or `sync.py` / `load_chrome_history.py`) → `ingestion.ingest(entries)`:

1. **Filter** — skip browser internals (`chrome://`, `about:`), redirect/shortener domains, login/error/generic-title pages.
2. **Extract search queries** — for known engines (Google, Bing, DuckDuckGo, Yahoo, YouTube, Amazon, Reddit) pull the query param and store `"Searched YouTube for: pytorch tutorial"`. Trivial self-searches are dropped.
3. **Clean titles** — strip site-name suffixes (`— Site Name`), hashtags, emojis, collapse whitespace.
4. **Build the doc string** — `"{clean title} — {domain}{path}"`, the unit that gets embedded.
5. **Embed + upsert** — batch-embed (batch size 1000) and upsert into ChromaDB with metadata `{url, title, domain, visit_time, model_version}`. The document `id` is `"{url}#{visit_time}"`.
6. **Rebuild BM25** — the in-memory index is rebuilt from the full collection.

Pages are stored **whole, never chunked** — a title/search query is already an atomic unit (see DECISIONS §2).

---

## Data flow: retrieval

`retrieval.retrieve(query, k)`:

1. **Parse time** — `time_extractor.extract` strips temporal phrases and returns `days_ago`; if present it becomes a `visit_time >= now - (days+1)*86400` filter (half-day buffer so *"yesterday"* covers the full day).
2. **Two paths:**
   - **Time filter present:** fetch *all* docs in the window, then run dense (ChromaDB, filtered) and BM25 (filtered) **within that set** — so nothing in the window is skipped just because it doesn't match the query words.
   - **No filter:** dense search for `k*4` candidates + BM25 across all docs.
3. **RRF fusion** — merge both ranked lists with `score += 1 / (60 + rank)`; scale-invariant, no tuning.
4. **Dedupe by URL** — keep the highest-ranked hit per URL.
5. Return the top `k`.

---

## Data flow: `/chat` (agentic + streaming)

`POST /chat` returns an `application/x-ndjson` stream. Orchestration in `chat_route._stream`:

```
1. yield {"status": "thinking"}            ← opens the HTTP response immediately

2. Router LLM call (temperature=0)         ← decides SEARCH vs ANSWER
      ├─ "ANSWER"          → skip retrieval, answer from conversation
      └─ "SEARCH: <query>" → retrieval.retrieve(query, k=20)
                             → reranker.rerank(...)  → top 15
                             → build context (title + date per hit)

3. Answer LLM call (temperature=0.7, stream)
      for token in llm.stream_chat(...):
          yield {"token": token}

4. yield {"hits": [...], "done": true}     ← final line carries the sources
```

Two separate LLM calls (router + answerer) keep the answerer's context complete before it generates a token, and prevent follow-up questions like *"what were the exact dates?"* from wrongly triggering a new search (see DECISIONS §6, §10). The `{"status": "thinking"}` heartbeat prevents client/proxy timeouts during the router call (DECISIONS §9).

The React frontend reads the stream with a `ReadableStream` reader, splits on newlines, parses each JSON line, and appends `token` values live. Conversation history is held client-side and sent with each request — the backend is stateless (DECISIONS §11).

---

## Index lifecycle & the model-version guard

- **BM25** is built in-memory during `main.py`'s `lifespan` startup and rebuilt after every `ingest()`. If ChromaDB is empty, `_bm25 = None` and BM25 queries return `[]` (safe no-op).
- **Model-version guard:** on startup `main.py` compares the `model_version` stored in ChromaDB metadata against `MODEL_VERSION` in config and warns on a mismatch (queries and stored vectors would be from different models). Fix: delete the Chroma data dir and re-run `load_chrome_history.py --full`. Keep `EMBEDDING_MODEL` and `MODEL_VERSION` in sync.

---

## Configuration

All config is env-driven (`config.py`, loaded from `.env`). Key variables: `EMBEDDING_MODEL` / `MODEL_VERSION` (change together), `CHROMA_PATH`, `TOP_K`, `OLLAMA_MODEL` / `OLLAMA_BASE_URL`, `ENV`, `LOG_LEVEL`. Full reference in **[DEPLOYMENT.md](DEPLOYMENT.md)**.

Tests isolate their DB by setting `CHROMA_PATH=./chroma_test` in `tests/conftest.py` before any app module imports, so the test DB never touches dev data.
