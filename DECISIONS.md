# Architecture Decision Records — BrowseRAG

This document explains every significant design decision in this project, the alternatives considered, and why the chosen approach was taken. Written for portfolio documentation and interview preparation.

---

## 1. Hybrid Retrieval: BM25 + Dense Vectors + RRF

**Decision:** Run BM25 and dense vector search in parallel, then fuse results with Reciprocal Rank Fusion.

**Why not vector search alone?**
Dense embeddings capture semantic meaning but struggle with exact keyword matches. Searching for `RecursiveCharacterTextSplitter` or `llama3.2:1b` — the embedding model may not rank exact matches first because it generalises meaning. BM25 is term-frequency based, so it nails exact and rare keyword matches that dense search misses.

**Why not BM25 alone?**
BM25 has no semantic understanding. "What did I watch on YouTube?" would fail to match a document titled "Introduction to PyTorch — youtube.com/watch" because none of the query words appear in the document.

**Why RRF over weighted sum?**
A weighted sum like `0.7 * dense_score + 0.3 * bm25_score` requires the two scores to be on the same scale, which they never are. BM25 scores are unbounded; cosine similarity is 0–1. Normalising them introduces another hyperparameter. RRF uses only rank position (`1 / (k + rank)`), which is scale-invariant and requires no tuning. It has been shown empirically to match or beat weighted combinations in most retrieval benchmarks.

**Files:** `pipelines/retrieval.py`, `services/bm25_index.py`

---

## 2. No Document Chunking

**Decision:** Store each web page as a single document (title + domain + path), never split.

**Why?**
RAG chunking exists to handle long documents (PDFs, articles, books) that exceed a model's context window. Web page titles and search queries are already atomic units — typically 10–60 tokens. A title like `"Searched Google for: pytorch tutorial"` or `"RecursiveCharacterTextSplitter — langchain.com/docs"` is the most meaningful representation of that page. Splitting it would destroy meaning.

**What about page body content?**
Not ingested by design. Page bodies would require fetching live content or storing full HTML — adding complexity and privacy concerns. The title, domain, and search query extracted from the URL already carry high information density about what the user was doing.

---

## 3. Reranker Without Score Threshold

**Decision:** Use a cross-encoder reranker to sort candidates, but pass the top 15 to the LLM without applying a score cutoff.

**What was tried first:**
A fixed threshold of `-5.0` on the cross-encoder score. Any hit below this was filtered out as irrelevant.

**Why it was removed:**
Cross-encoder scores are query-dependent, not absolute. For a listing query like *"what did I do last week?"*, the model scores ALL documents low because the query is not semantically similar to any specific page title — but every page from that week IS relevant. The threshold was silently discarding correct results for listing queries.

**Final approach:**
Retrieve 20 candidates, rerank all of them, pass top 15 to the LLM. The LLM is better at judging contextual relevance than a fixed numeric threshold.

**Files:** `services/reranker.py`, `routes/api.py`

---

## 4. Embedding Model: all-MiniLM-L6-v2

**Decision:** Use `sentence-transformers/all-MiniLM-L6-v2` as the embedding model.

**Specs:** 22M parameters, 384-dimensional output, ~14ms per query (warm, CPU).

**Why not all-mpnet-base-v2?**
`all-mpnet-base-v2` scores higher on semantic similarity benchmarks but is 4× slower on CPU. For a local app where every query goes through the embedding model in the hot path, the latency difference matters. The improvement in retrieval quality for browsing history queries (short, informal text) did not justify the tradeoff.

**Why not OpenAI text-embedding-3?**
Browsing history is private data. Sending it to an external API introduces privacy concerns and ongoing cost. Local inference with MiniLM achieves good enough quality for this domain.

**Files:** `services/embeddings.py`, `config.py` (`EMBEDDING_MODEL`, `MODEL_VERSION`)

---

## 5. Vector Store: ChromaDB (Local) over Pinecone / Weaviate

**Decision:** Use ChromaDB with `PersistentClient` (stores to disk locally).

**Why not a hosted vector database?**
- **Privacy:** Browsing history is sensitive personal data. It should not leave the user's machine.
- **Latency:** Local ChromaDB query latency is ~5ms. Any hosted option adds 50–200ms network round-trip.
- **Cost:** No per-query cost, no API keys, no account setup.
- **Scale:** This dataset is <100k documents. ChromaDB handles millions; there is no performance reason to choose a hosted alternative.

**ChromaDB-specific tradeoffs:**
- No distributed replication (fine — single-user, single-machine app)
- No built-in full-text search (solved by the BM25 index running in parallel)
- Simple Python API with metadata filtering support needed for time-range queries

**Files:** `services/vectorstore.py`

---

## 6. LLM-Based Retrieval Routing (Agentic RAG Pattern)

**Decision:** Before every query, call the LLM to decide whether to retrieve from the vector store (`SEARCH: <query>`) or answer directly from conversation history (`ANSWER`).

**Why not always retrieve?**
Always retrieving causes two classes of errors:

1. **Follow-up questions break.** If the user asks *"what were the exact dates?"* after a first response, blindly retrieving on that question returns unrelated documents about dates rather than the dates already present in the conversation.
2. **Conversational turns get polluted.** A question like *"summarise what you just said"* retrieves new unrelated documents and confuses the answer.

**Why not a keyword heuristic / regex?**
A regex that detects follow-up phrases (e.g., matching "exact", "that", "first one") is brittle and misses cases. The LLM understands the full conversation context — it can tell whether the new question refers to something already discussed or requires new information. Regex cannot.

**Cost of two LLM calls:**
The routing call is fast because it generates only 1–5 tokens (`SEARCH: google searches last week`). `temperature=0` makes it deterministic and fast. The latency overhead is ~3–5 seconds on local hardware but prevents incorrect answers, which is a better tradeoff for correctness.

**Files:** `routes/api.py` (`_AGENT_SYSTEM`, `chat_route`)

---

## 7. Local LLM via Ollama (qwen2.5:7b)

**Decision:** Use Ollama to run `qwen2.5:7b` locally rather than calling the Claude or OpenAI API.

**Why local?**
- **Privacy:** Browsing history should not be sent to external APIs.
- **Cost:** No per-token billing. Relevant for a demo running hundreds of queries.
- **Offline operation:** Works without internet.

**Why qwen2.5:7b over llama3.2:3b / llama3.2:1b?**
The routing call requires the model to reliably output a specific format (`SEARCH: <query>` or `ANSWER`). Tested all three models:
- `llama3.2:1b` — frequently went off-format, started answering instead of routing
- `llama3.2:3b` — better but still inconsistent on ambiguous queries
- `qwen2.5:7b` — consistently follows the structured output format; known for strong instruction following

**Files:** `services/llm.py`, `config.py` (`OLLAMA_MODEL`, `OLLAMA_BASE_URL`)

---

## 8. Reading Chrome SQLite Directly vs. Extension History API

**Decision:** The background sync service reads Chrome's SQLite `History` file directly instead of using `chrome.history.search()`.

**Why not the extension API?**
- `chrome.history.search()` returns at most 100 results per call and requires pagination
- It has an implicit rate limit
- It does not support ordering by `visit_time` across all history efficiently

**Why SQLite copy-before-read?**
Chrome holds an exclusive write lock on the `History` file while running. Opening it directly causes a `database is locked` error. The solution: copy it to a temp file first (`shutil.copy2`), then query the copy. This is the standard approach for reading live Chrome databases.

**Hardcoded profile path tradeoff:**
`Profile 29` is hardcoded in `services/sync.py`. The correct profile was identified by checking which `History` file had the most recent modification time across all Chrome profiles. A production version would auto-detect the most recently active profile.

**Files:** `services/sync.py`

---

## 9. NDJSON Streaming over Server-Sent Events (SSE)

**Decision:** Stream responses as newline-delimited JSON (`application/x-ndjson`) rather than using the SSE (`text/event-stream`) standard.

**Why not SSE?**
SSE requires a specific wire format (`data: ...\n\n`) and the frontend typically uses the `EventSource` API which only supports `GET` requests. Sending request body (query + conversation history) over SSE would require workarounds. NDJSON over a `POST` request is simpler.

**NDJSON format used:**
```
{"token": "It"}
{"token": " looks"}
...
{"hits": [...], "done": true}
```
Each line is valid JSON. The frontend reads the stream with `ReadableStream`, splits on newlines, and parses each line. The final `done` line carries the retrieved hits for potential UI display.

**Heartbeat pattern:**
The first thing the server yields is `{"status": "thinking"}`. This opens the HTTP connection immediately, preventing browser/proxy timeouts during the ~10s LLM routing call that happens before any tokens are generated.

**Files:** `routes/api.py`, `frontend/src/App.jsx`

---

## 10. Two LLM Calls per Query vs. Single Call

**Decision:** Separate the routing decision (call 1) from the answer generation (call 2).

**Alternative considered:** One LLM call that outputs the search query, executes retrieval, then continues generating the answer.

**Why two calls?**
A single call would require the model to commit to a search query before seeing the retrieval results, then somehow incorporate the results mid-generation. This is not how standard LLM APIs work — you cannot inject context mid-stream.

**The two-call pattern:**
1. **Router call** (`temperature=0`, ~1–5 tokens output): Decides `SEARCH: <query>` or `ANSWER`. Fast, deterministic.
2. **Answer call** (`temperature=0.7`, streaming): Receives the full conversation history + injected retrieval results. Generates the final response token by token.

This clean separation means the answerer always has complete context before generating a single token, producing more coherent responses.

**Files:** `routes/api.py`

---

## 11. Session Memory: Client-Side State, Not Server-Side Sessions

**Decision:** Store conversation history in React state (`useState`) on the frontend. Send the full history array with every request.

**Why not server-side sessions (Redis, DB)?**
- Single-user local app — no need for multi-session persistence
- Keeps the backend stateless and easier to restart during development
- No session ID management, no session expiry logic
- History is only meaningful within a browser tab — losing it on refresh is acceptable

**How it works:**
```js
const history = messages   // capture full conversation before adding new message
fetch('/chat', { body: JSON.stringify({ query, history }) })
```
Backend receives `history`, passes last N messages to both LLM calls. No server-side storage required.

**Scaling note:** For a multi-user production version, sessions would move to Redis or a DB with a session token. The backend interface (`history: list[ChatMessage]`) is already designed to accept this without changes.

**Files:** `frontend/src/App.jsx`, `routes/api.py` (`ChatRequest.history`)

---

## 12. LLMOps Evaluation Pipeline

**Decision:** Build an offline evaluation pipeline with domain-based retrieval metrics and LLM-as-judge, tracked in MLflow.

**Why evaluate at all for a personal project?**
Without evaluation, changes to the retrieval pipeline (threshold, k, model) are made blindly. The eval dataset (`llmops/eval_dataset.json`) gives a repeatable signal for whether a change helped or hurt.

**Why domain-based metrics over URL matching?**
Exact URL matching would require the eval DB to contain those exact URLs, which changes daily. Domain-level matching (did `youtube.com` appear in results for a YouTube query?) is stable across days and doesn't require DB maintenance.

**Metrics tracked:**
- **Domain Recall** — of expected domains, what fraction appeared?
- **Domain Precision** — of returned results, what fraction are from expected domains?
- **Domain MRR** — reciprocal rank of first expected-domain result
- **Latency (ms)** — wall-clock retrieval time
- **Answer quality (1–5)** — custom LLM judge
- **Faithfulness** — hallucination detection via claim verification

**Files:** `llmops/eval_runner.py`, `llmops/run_eval.py`, `llmops/experiment_tracker.py`
