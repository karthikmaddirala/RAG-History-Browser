# LLMOps — Evaluation

The `llmops/` package is an **offline** evaluation pipeline for the retrieval and generation quality of the system. It runs against your real `chroma_data` DB (not the test DB), so populate it first:

```bash
python scripts/load_chrome_history.py --full
```

Metrics are tracked in **MLflow** (SQLite backend at `mlflow.db`).

---

## Running an eval

```bash
python llmops/run_eval.py                     # retrieval metrics only (domain-based)
python llmops/run_eval.py --judge             # + LLM-as-judge answer quality + faithfulness
python llmops/run_eval.py --ragas             # full RAGAS two-phase eval
python llmops/run_eval.py --label "top_k=20"  # tag this run in MLflow
python llmops/run_eval.py --k 20              # override retrieval depth

mlflow ui                                     # view runs (see run_eval.py header for the port/URI)
```

Eval cases live in **`llmops/eval_dataset.json`**.

---

## Three evaluation modes

### 1. Retrieval metrics (default) — `eval_runner.py`

Domain-based, so the eval is **stable across days** without maintaining exact URLs. For each case it runs `retrieval.retrieve(query, k)` and compares result domains against the case's `expected_domains`.

| Metric | Definition |
|---|---|
| **Domain Recall** | Of the expected domains, what fraction appeared in top-k? |
| **Domain Precision** | Of the k results returned, what fraction are from expected domains? |
| **Domain MRR** | Reciprocal rank of the first result from an expected domain. |
| **Latency (ms)** | Wall-clock retrieval time (avg + p95). |

Cases with an empty `expected_domains` (results legitimately span many sites) are skipped for recall/precision but still timed.

### 2. LLM-as-judge — `--judge` (`llm_judge.py`)

Generates an answer for each case from the retrieved context, then scores it with the LLM:

- **Answer quality (1–5)** — is the response helpful, accurate, well-formed?
- **Faithfulness (0–1)** — are all claims grounded in the retrieved context? Unsupported ("hallucinated") claims are listed.

Full per-case outputs (context + answer + score + reasons + hallucinated claims) are logged to MLflow as an `answers.md` artifact.

### 3. RAGAS — `--ragas` (`ragas_eval.py`)

Standard two-phase RAG evaluation via the RAGAS framework:

```
Phase 1 — Retrieval
  Context Precision   — are retrieved chunks relevant and well-ranked?
  Context Recall      — does retrieved context cover the ground-truth answer?

Phase 2 — Generation
  Faithfulness        — are answer claims grounded in the context?
  Answer Relevancy    — does the answer address the question asked?
```

RAGAS uses each case's `ground_truth` (a description of what a correct answer should contain — not an exact string) for Context Recall.

---

## Eval dataset format

`llmops/eval_dataset.json`:

```json
{
  "version": "3.0",
  "cases": [
    {
      "id": "youtube-videos",
      "query": "YouTube videos I watched recently",
      "expected_domains": ["youtube.com"],
      "ground_truth": "The user recently watched YouTube videos. The answer should list specific video titles with their visit dates, all sourced from youtube.com.",
      "notes": "Domain check makes sense — YouTube content always comes from youtube.com"
    }
  ]
}
```

| Field | Used by | Notes |
|---|---|---|
| `query` | all | The evaluated question. |
| `expected_domains` | retrieval metrics | Domain-level ground truth. Empty = skip recall/precision. |
| `ground_truth` | RAGAS Context Recall | Describes a correct answer; not an exact match. |
| `notes` | humans | Why the case is shaped this way. |

Add cases as your history grows to broaden coverage.

---

## MLflow tracking

Each run logs aggregate metrics, per-case metrics, and (with `--judge`) an `answers.md` artifact. Use MLflow to compare runs when you tune the pipeline — `TOP_K`, embedding model, reranking, prompt changes — so improvements are measured, not guessed.

See **[DECISIONS.md §12](../DECISIONS.md)** for why the eval is domain-based rather than URL-based.
