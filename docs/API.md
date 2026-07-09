# API Reference

Base URL (dev): `http://localhost:8000`. The Vite frontend proxies `/chat`, `/ingest`, etc. to this origin. CORS is open (`allow_origins=["*"]`) for local development.

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | [`/chat`](#post-chat) | Agentic query → streamed answer + sources (NDJSON) |
| `POST` | [`/ingest`](#post-ingest) | Batch-embed and store history entries |
| `POST` | [`/sync`](#post-sync) | Trigger a background Chrome-history sync |
| `POST` | [`/reset`](#post-reset) | Wipe the collection and rebuild the BM25 index |
| `GET`  | [`/health`](#get-health) | Store counts and last-sync timestamp |

---

## POST `/chat`

Runs the agentic RAG pipeline and **streams** the response as newline-delimited JSON (`application/x-ndjson`). Not a single JSON body — read it as a stream.

### Request

```json
{
  "query": "GitHub repos I visited recently",
  "history": [
    { "role": "user", "content": "what did I search last week?" },
    { "role": "assistant", "content": "You searched for ..." }
  ]
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `query` | string | yes | The user's question. |
| `history` | array of `{role, content}` | no | Prior turns. `role` is `"user"` or `"assistant"`. Sent by the client each turn (stateless backend). |

### Response stream

Each line is a standalone JSON object:

```
{"status": "thinking"}
{"token": "Based"}
{"token": " on"}
{"token": " your"}
...
{"hits": [ ... ], "done": true}
```

| Line | Meaning |
|---|---|
| `{"status": "thinking"}` | Sent immediately to open the connection while the router LLM call runs. |
| `{"token": "..."}` | One chunk of the streamed answer. Concatenate in order. |
| `{"hits": [...], "done": true}` | Final line. `hits` are the retrieved sources (empty if the router chose `ANSWER` or nothing matched). |

Each hit:

```json
{
  "id": "https://github.com/karthikmaddirala#1783250000",
  "score": 0.0312,
  "document": "karthikmaddirala — github.com/karthikmaddirala",
  "distance": 0.41,
  "metadata": {
    "url": "https://github.com/karthikmaddirala",
    "title": "karthikmaddirala · GitHub",
    "domain": "github.com",
    "visit_time": 1783250000,
    "model_version": "mpnet-v1"
  },
  "rerank_score": 4.72
}
```

### Consuming the stream

**curl** (raw NDJSON):
```bash
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"query": "YouTube videos I watched recently"}'
```

**JavaScript** (as the frontend does):
```js
const res = await fetch('/chat', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ query, history }),
})
const reader = res.body.getReader()
const dec = new TextDecoder()
let buf = ''
while (true) {
  const { done, value } = await reader.read()
  if (done) break
  buf += dec.decode(value, { stream: true })
  const lines = buf.split('\n'); buf = lines.pop()
  for (const ln of lines) {
    if (!ln.trim()) continue
    const obj = JSON.parse(ln)
    if (obj.token !== undefined) appendToAnswer(obj.token)
    if (obj.hits) showSources(obj.hits)
  }
}
```

> **Field name:** the request field is `query`, not `message`.

---

## POST `/ingest`

Batch-embed and upsert history entries. Noisy pages are filtered server-side (see [ARCHITECTURE.md](ARCHITECTURE.md#data-flow-ingestion)); the returned count reflects entries actually stored, which may be fewer than submitted.

### Request

```json
{
  "entries": [
    { "url": "https://example.com/article", "title": "Some Article — Example", "visit_time": 1783250000 }
  ]
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `entries[].url` | string | yes | Page URL. |
| `entries[].title` | string \| null | no | Page title. |
| `entries[].visit_time` | int | no | Unix seconds. Defaults to `0`. |

### Response

```json
{ "ingested": 87 }
```

---

## POST `/sync`

Kicks off a Chrome-history sync in the background (reads Chrome's SQLite DB via `services/sync.py`) and returns immediately.

```json
{ "status": "started" }
```

---

## POST `/reset`

Deletes and recreates the ChromaDB collection, then rebuilds the (now empty) BM25 index. Destructive — clears all stored history.

```json
{ "status": "ok" }
```

---

## GET `/health`

```json
{
  "status": "ok",
  "chromadb_count": 4439,
  "bm25_index_size": 4439,
  "last_sync_unix": 1783374463
}
```

| Field | Meaning |
|---|---|
| `chromadb_count` | Documents stored in ChromaDB. |
| `bm25_index_size` | Documents in the in-memory BM25 index (should match `chromadb_count`). |
| `last_sync_unix` | Unix timestamp of the last successful background sync, or `null`. |
