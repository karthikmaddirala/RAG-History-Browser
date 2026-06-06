# Browsing History RAG

> Ask questions about your own browsing history in plain English and get accurate, cited answers — powered by a local hybrid retrieval pipeline and a local LLM.

A Chrome extension that continuously syncs your browsing history into a local RAG backend. The backend combines **dense vector search** (ChromaDB), **sparse BM25 keyword search**, and **Reciprocal Rank Fusion** to retrieve the most relevant pages, then uses **Ollama** to generate a natural language answer — all running locally with no data sent to the cloud.

---

## Demo

| Ask about your history | Get a cited answer |
|---|---|
| *"YouTube videos I watched recently"* | Lists every video title with the date you visited |
| *"Land Rover Autobiography info I searched for"* | Surfaces those specific search queries and pages |
| *"AI engineering topics I looked at last week"* | Retrieves articles, docs, and courses from that window |

The Chrome extension sidepanel gives you a chat interface directly in your browser.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Chrome Extension (MV3)                   │
│  background.js  — syncs on install, on visit, every 30 min │
│  sidepanel.js   — chat UI, triggers sync on open           │
└────────────────────────┬────────────────────────────────────┘
                         │  POST /ingest   POST /chat
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                     FastAPI Backend                         │
│                                                             │
│  Ingestion Pipeline                                         │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  URL filter → title clean → embed → ChromaDB upsert │   │
│  │                                 → BM25 index rebuild │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Retrieval Pipeline                                         │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Time expression parse                              │   │
│  │       ↓                                             │   │
│  │  Dense search (ChromaDB)  +  Sparse search (BM25)  │   │
│  │       ↓                          ↓                  │   │
│  │       └──────── RRF Fusion ──────┘                  │   │
│  │                    ↓                                │   │
│  │            Top-k hits → Ollama LLM → Answer         │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────┐
│                      LLMOps Layer                           │
│  RAGAS eval  —  Context Precision / Recall                  │
│              —  Faithfulness / Answer Relevancy             │
│  MLflow      —  experiment tracking, metric history         │
└─────────────────────────────────────────────────────────────┘
```

---

## Features

- **Hybrid retrieval** — Dense (sentence-transformers) + Sparse (BM25) + Reciprocal Rank Fusion gives better recall than either approach alone
- **Time-aware queries** — "yesterday", "last week", "this morning" are parsed and converted to ChromaDB metadata filters before retrieval
- **Smart ingestion** — skips login pages, redirects, and browser internals; extracts search queries from Google/YouTube/Bing URLs; cleans titles of emojis and site-name suffixes
- **Local-first** — ChromaDB persists vectors on disk; Ollama runs the LLM locally; no data leaves your machine
- **Background sync** — the extension syncs incrementally on every page visit; the server runs a periodic background loop as a safety net
- **RAGAS evaluation** — two-phase retrieval + generation evaluation logged to MLflow for iterative improvement

---

## Tech Stack

| Layer | Technology |
|---|---|
| Chrome Extension | Manifest V3, background service worker, Side Panel API |
| API | FastAPI, Pydantic v2 |
| Vector store | ChromaDB (persistent, local) |
| Embeddings | sentence-transformers `all-mpnet-base-v2` |
| Sparse index | BM25Okapi (rank-bm25, in-memory) |
| Fusion | Reciprocal Rank Fusion (RRF) |
| LLM | Ollama (`llama3.2:3b`, local) |
| Evaluation | RAGAS, MLflow |
| Tests | pytest, httpx |

---

## Project Structure

```
├── extension/              # Chrome extension (MV3)
│   ├── background.js       # Sync logic — incremental history push
│   ├── sidepanel.js        # Chat UI
│   └── manifest.json
│
├── pipelines/
│   ├── ingestion.py        # URL filter, title clean, embed, upsert
│   └── retrieval.py        # Time parse → dense + BM25 → RRF → top-k
│
├── services/
│   ├── vectorstore.py      # ChromaDB wrapper
│   ├── bm25_index.py       # In-memory BM25 index
│   ├── embeddings.py       # Lazy-loaded SentenceTransformer singleton
│   ├── llm.py              # Ollama chat client
│   ├── time_extractor.py   # Natural language time → unix timestamp
│   ├── reranker.py         # Cross-encoder reranker (built, not yet wired)
│   └── sync.py             # Background sync loop
│
├── routes/api.py           # POST /ingest, POST /chat, POST /sync, GET /health
├── main.py                 # FastAPI app, lifespan, logging, model version check
├── config.py               # All config from env vars
│
├── llmops/
│   ├── ragas_eval.py       # Two-phase RAGAS evaluation pipeline
│   ├── eval_runner.py      # Per-case retrieval metrics
│   ├── experiment_tracker.py # MLflow logging
│   ├── llm_judge.py        # Custom faithfulness + quality judge
│   ├── run_eval.py         # CLI entry point
│   └── eval_dataset.json   # Eval cases with ground truth
│
├── scripts/
│   ├── load_chrome_history.py  # Reads Chrome SQLite DB, posts to /ingest
│   ├── start_server.bat        # Windows: starts server in production mode
│   └── register_startup.ps1   # Windows: registers Task Scheduler at login
│
└── tests/
    └── test_pipeline.py    # Ingest + retrieve integration tests
```

---

## Setup

### Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) running locally
- Google Chrome

```bash
ollama pull llama3.2:3b
```

### Install

```bash
git clone https://github.com/karthikmaddirala/history-rag-app
cd history-rag-app
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
# Edit .env if needed — defaults work out of the box for local dev
```

### Run

```bash
uvicorn main:app --reload
```

### Load your Chrome history

```bash
python scripts/load_chrome_history.py --full
```

> **Note:** The script reads from `%LOCALAPPDATA%\Google\Chrome\User Data\Profile 1\History`.
> Update the path in `scripts/load_chrome_history.py` line 23 if your Chrome profile differs
> (check `chrome://version` → Profile Path).

### Install the Chrome Extension

1. Open `chrome://extensions`
2. Enable **Developer Mode**
3. Click **Load unpacked** → select the `extension/` folder
4. Open any page — the extension syncs automatically
5. Click the extension icon → open side panel → start chatting

---

## API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/ingest` | Batch ingest history entries (embed + store) |
| `POST` | `/chat` | Natural language query → retrieved hits + LLM answer |
| `POST` | `/sync` | Trigger a background Chrome history sync |
| `GET` | `/health` | ChromaDB count, BM25 size, last sync timestamp |

**Chat request/response:**
```json
POST /chat
{ "query": "YouTube videos I watched this week" }

{
  "answer": "This week you watched 3 YouTube videos: ...",
  "hits": [{ "metadata": { "title": "...", "url": "...", "visit_time": 1234567890 }, ... }]
}
```

---

## Retrieval Design

### Why hybrid search?

- **Dense search** (ChromaDB) is good at semantic similarity — "ML tutorials" matches "machine learning courses" — but misses exact keyword matches and is sensitive to embedding quality.
- **BM25** is good at exact keyword matching and rare terms but misses semantic similarity.
- **RRF** fuses both ranked lists without requiring score normalization, consistently outperforming either alone.

### Time-aware retrieval

Queries like *"videos I watched yesterday"* go through a dedicated path:

1. `time_extractor` strips the temporal phrase and returns `days_ago`
2. A `where: {visit_time: {$gte: ...}}` filter is applied to ChromaDB
3. BM25 is also filtered to the same time window
4. RRF fuses within that window, so every result is guaranteed to be in the right time range

### Ingestion quality

Raw Chrome history is noisy. The ingestion pipeline:
- Skips login pages, 404s, redirect services, and browser internals
- Extracts the actual search query from Google/YouTube/Bing/Amazon URLs (`?q=`, `?search_query=`)
- Strips emojis, hashtags, and site-name suffixes from page titles
- Stores a clean doc string like `"Searched YouTube for: pytorch tutorial"` for embedding

---

## Evaluation (LLMOps)

Two-phase RAGAS evaluation with MLflow experiment tracking:

```
Phase 1 — Retrieval Quality
  Context Precision  — of retrieved pages, how many are relevant to the query?
  Context Recall     — does retrieved context cover what's needed to answer?

Phase 2 — Generation Quality
  Faithfulness       — are all claims in the answer grounded in the retrieved context?
  Answer Relevancy   — does the answer actually address the question asked?
```

```bash
# Run eval (server must be running with data loaded)
python llmops/run_eval.py --ragas --label "baseline"

# View results in MLflow UI
mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5001
```

---

## Tests

```bash
pytest tests/ -v
```

Integration tests spin up an isolated ChromaDB at `./chroma_test` (never touches dev data).

---

## Windows Auto-Start

To have the server start automatically at login:

```powershell
# Run as Administrator
.\scripts\register_startup.ps1
```

This registers a Task Scheduler entry that launches `start_server.bat` at login.

---

## Roadmap

| Version | Status | Features |
|---|---|---|
| v0.1.0 | Done | History sync, hybrid retrieval (dense + BM25 + RRF), time-aware filtering |
| v0.1.1 | Done | LLM-powered answers via Ollama, background sync, RAGAS evaluation |
| v0.2.0 | Planned | Wire cross-encoder reranker, per-query intent classification |
| v0.3.0 | Planned | Analytics dashboard, query history, session summaries |
