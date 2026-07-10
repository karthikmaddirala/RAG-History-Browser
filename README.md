# Browsing History RAG

> Ask questions about your own browsing history in plain English and get accurate, grounded answers — powered by an LLM-routed hybrid-retrieval pipeline and a local LLM. Nothing leaves your machine.

A local RAG system that continuously syncs your Chrome history, retrieves the most relevant pages with **hybrid search** (dense vectors + BM25 + Reciprocal Rank Fusion + cross-encoder reranking), and answers with a **local Ollama LLM** — streamed token-by-token into a React chat UI.

<p align="center">
  <img src="docs/workflow.svg" alt="History RAG query workflow" width="100%">
</p>

---

## What it does

Type a question like *"GitHub repos I visited recently"* or *"what did I search on Google last week?"* and the system:

1. **Routes** the query with the LLM — it decides whether to search your history or answer from the conversation so far (a.k.a. adaptive / agentic RAG).
2. **Extracts time** — phrases like *"last week"* become a `visit_time` filter.
3. **Retrieves** with dense (ChromaDB) + sparse (BM25) search in parallel, fused with RRF and deduped by URL.
4. **Reranks** the candidates with a cross-encoder and keeps the top 15.
5. **Generates** a natural-language answer with Ollama, **streamed** to the UI as NDJSON.

The frontend is a dark, animated chat interface: a hero prompt with suggested queries, streaming markdown answers, and a live connection indicator.

## Screenshots

Ask anything about your Chrome history — in plain English:

![History RAG — home](docs/screenshots/ui-home.png)

Grounded answers with real dates, retrieved from your own history:

![History RAG — grounded answer](docs/screenshots/ui-answer.png)

Multi-turn follow-ups — the agent answers from chat memory, no re-search:

![History RAG — follow-up](docs/screenshots/ui-followup.png)

---

## Quick start

```bash
# 1. Backend
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
ollama pull qwen2.5:7b                               # or set OLLAMA_MODEL in .env
uvicorn main:app --reload                            # http://localhost:8000

# 2. Load your Chrome history (see docs/DEPLOYMENT.md to set your profile path)
python scripts/load_chrome_history.py --full

# 3. Frontend
cd frontend && npm install && npm run dev            # http://localhost:5173
```

Full setup, Chrome-profile configuration, the extension, and Windows auto-start are in **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

---

## Documentation

| Doc | What's inside |
|---|---|
| **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** | System components, the ingestion + retrieval + chat data flows, the LLM query router, streaming design |
| **[docs/API.md](docs/API.md)** | Every endpoint, request/response schemas, the NDJSON streaming format |
| **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** | Prerequisites, config reference, loading history, the Chrome extension, Windows auto-start |
| **[docs/LLMOPS.md](docs/LLMOPS.md)** | Offline evaluation — retrieval metrics, RAGAS, the LLM judge, MLflow tracking |
| **[DECISIONS.md](DECISIONS.md)** | Architecture decision records — every significant design choice, the alternatives, and why |

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19 + Vite, framer-motion, streaming `fetch` reader |
| API | FastAPI, Pydantic v2, NDJSON `StreamingResponse` |
| Vector store | ChromaDB (`PersistentClient`, local disk) |
| Embeddings | sentence-transformers (`EMBEDDING_MODEL`, default `all-mpnet-base-v2`) |
| Sparse index | BM25Okapi (`rank-bm25`, in-memory, rebuilt from ChromaDB) |
| Fusion | Reciprocal Rank Fusion (RRF) |
| Reranker | CrossEncoder `ms-marco-MiniLM-L-6-v2` |
| LLM | Ollama (`OLLAMA_MODEL`, default `qwen2.5:7b`, local) |
| Ingestion | Direct read of Chrome's SQLite history + Chrome extension (MV3) |
| Evaluation | Custom retrieval metrics + RAGAS + LLM judge, tracked in MLflow |
| Tests | pytest, httpx |

---

## How retrieval works

Hybrid search beats either method alone:

- **Dense** (vector) search captures meaning — *"ML tutorials"* matches *"machine learning courses"* — but misses exact/rare keywords.
- **BM25** nails exact keyword and rare-term matches — `RecursiveCharacterTextSplitter`, `qwen2.5:7b` — but has no semantic understanding.
- **RRF** fuses the two ranked lists using rank position only (`1 / (k + rank)`), so it needs no score normalization or tuning.
- A **cross-encoder** then reranks the fused candidates for a final ordering; the top 15 go to the LLM (no score threshold — the LLM decides relevance).

Time-aware queries (*"yesterday"*, *"last week"*) take a dedicated path: the window is fetched first, then dense + BM25 rank **within** that window, so every result is guaranteed to be in range. See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** and **[DECISIONS.md](DECISIONS.md)** for the full rationale.

---

## Project structure

```
├── frontend/               # React + Vite chat UI (streams /chat)
│   └── src/App.jsx
├── extension/              # Chrome extension (MV3) — alternative history source
│   ├── background.js
│   └── manifest.json
├── pipelines/
│   ├── ingestion.py        # URL filter → title clean → embed → ChromaDB upsert → BM25 rebuild
│   └── retrieval.py        # time parse → dense + BM25 → RRF → dedupe → top-k
├── services/
│   ├── vectorstore.py      # ChromaDB wrapper
│   ├── bm25_index.py       # in-memory BM25, rebuilt from ChromaDB
│   ├── embeddings.py       # lazy SentenceTransformer singleton
│   ├── reranker.py         # lazy CrossEncoder
│   ├── llm.py              # Ollama /api/chat streaming client
│   ├── time_extractor.py   # natural-language time → days_ago
│   └── sync.py             # background loop: reads Chrome SQLite, ingests new entries
├── routes/api.py           # /chat (agentic + streaming), /ingest, /sync, /reset, /health
├── main.py                 # FastAPI app, lifespan, BM25 rebuild, model-version guard
├── config.py               # all config via env vars
├── llmops/                 # offline eval: retrieval metrics, RAGAS, LLM judge, MLflow
├── scripts/                # load_chrome_history.py, Windows auto-start
└── tests/                  # pytest integration + unit tests
```

---

## Tests

```bash
pytest tests/ -v                      # full integration suite (isolated chroma_test DB)
pytest tests/test_ingestion.py -v     # ingestion unit tests (no server/DB needed)
```

---

## Roadmap

| Version | Status | Highlights |
|---|---|---|
| v0.1.0 | Done | Hybrid retrieval (dense + BM25 + RRF), time-aware filtering |
| v0.2.0 | Done | LLM query routing, cross-encoder rerank, streaming answers, React frontend, LLMOps eval |
| Next | Planned | Per-query intent classification, analytics dashboard, session summaries |
