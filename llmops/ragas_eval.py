"""
RAGAS evaluation pipeline for History RAG.

Implements the standard two-phase RAG evaluation framework:

  Phase 1 — Retrieval Quality
    context_precision  — of what was retrieved, how much is relevant to the query?
    context_recall     — does the retrieved context cover what's needed to answer?

  Phase 2 — Generation Quality
    faithfulness       — are all answer claims grounded in the retrieved context?
    answer_relevancy   — does the generated answer actually address the question?

Uses local Ollama LLM + sentence-transformers embeddings — no OpenAI API key needed.

Usage:
  python llmops/ragas_eval.py
  python llmops/ragas_eval.py --label "after-reranker"
  python llmops/ragas_eval.py --k 15

MLflow:
  Each run is logged to sqlite:///mlflow.db under the "history-rag" experiment.
  View with: mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5001
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

EVAL_DATASET = Path(__file__).parent / "eval_dataset.json"
_DB_PATH     = Path(__file__).parent.parent / "mlflow.db"

_ANSWER_SYSTEM = (
    "You are a personal assistant with access to the user's browsing history. "
    "Given a list of pages the user visited, write a short natural response. "
    "Mention every page title and its date. Be conversational and concise. "
    "Do not speculate. Do not repeat pages. If context is empty, say so."
)


# ── Dataset ───────────────────────────────────────────────────────────────────

def _load_cases() -> list[dict]:
    with open(EVAL_DATASET) as f:
        return json.load(f)["cases"]


# ── LLM + Embeddings wrappers for RAGAS ───────────────────────────────────────

def _build_ragas_llm():
    """Wrap local Ollama LLM for RAGAS."""
    from ragas.llms import LangchainLLMWrapper
    from langchain_ollama import ChatOllama
    from config import OLLAMA_BASE_URL, OLLAMA_MODEL

    llm = ChatOllama(base_url=OLLAMA_BASE_URL, model=OLLAMA_MODEL, temperature=0.0)
    return LangchainLLMWrapper(llm)


def _build_ragas_embeddings():
    """
    Use the same sentence-transformers model already in the project.
    Avoids pulling an extra Ollama embedding model.
    """
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from langchain_huggingface import HuggingFaceEmbeddings
    from config import EMBEDDING_MODEL

    emb = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    return LangchainEmbeddingsWrapper(emb)


# ── Core pipeline ─────────────────────────────────────────────────────────────

def build_samples(k: int = 10) -> list[dict]:
    """
    For each eval case:
      1. Run the retriever to get context chunks
      2. Generate an answer using the LLM
      3. Return a dict with {user_input, response, retrieved_contexts, reference}
         ready to be wrapped in a RAGAS SingleTurnSample.
    """
    from pipelines.retrieval import retrieve
    from routes.api import _build_context
    from services.llm import chat

    cases   = _load_cases()
    samples = []

    for case in cases:
        print(f"  [{case['id']}] retrieving...", end=" ", flush=True)

        hits        = retrieve(case["query"], k=k)
        sorted_hits = sorted(hits[:k], key=lambda h: h["metadata"].get("visit_time", 0), reverse=True)

        # RAGAS expects retrieved_contexts as a flat list of strings — one per chunk
        retrieved_contexts = [
            h.get("document") or h["metadata"].get("title") or h["metadata"].get("url", "")
            for h in sorted_hits
        ]

        # Generate the answer the same way the /chat endpoint does
        context_str = _build_context(sorted_hits)
        answer = chat(
            [
                {"role": "system", "content": _ANSWER_SYSTEM},
                {"role": "user",   "content": f"Context:\n{context_str}\n\nQuestion: {case['query']}"},
            ],
            temperature=0.3,
        )

        samples.append({
            "id":                  case["id"],
            "user_input":          case["query"],
            "response":            answer,
            "retrieved_contexts":  retrieved_contexts,
            "reference":           case.get("ground_truth", ""),
        })
        print("done")

    return samples


def run_ragas_eval(k: int = 10) -> tuple[dict, object]:
    """
    Run the full RAGAS pipeline and return (aggregate_metrics, ragas_result).

    Metrics computed:
      Phase 1 — Retrieval
        LLMContextPrecisionWithoutReference  (no ground truth needed)
        ContextRecall                        (uses ground_truth as reference)

      Phase 2 — Generation
        Faithfulness                         (claim verification against context)
        ResponseRelevancy                    (does the answer address the query?)
    """
    from ragas import evaluate, EvaluationDataset, SingleTurnSample
    from ragas.metrics import (
        LLMContextPrecisionWithoutReference,
        ContextRecall,
        Faithfulness,
        ResponseRelevancy,
    )

    ragas_llm = _build_ragas_llm()
    ragas_emb = _build_ragas_embeddings()

    # Wire the local LLM and embeddings into every metric
    metrics = [
        LLMContextPrecisionWithoutReference(llm=ragas_llm),
        ContextRecall(llm=ragas_llm),
        Faithfulness(llm=ragas_llm),
        ResponseRelevancy(llm=ragas_llm, embeddings=ragas_emb),
    ]

    raw_samples = build_samples(k=k)
    samples = [
        SingleTurnSample(
            user_input         = s["user_input"],
            response           = s["response"],
            retrieved_contexts = s["retrieved_contexts"],
            reference          = s["reference"],
        )
        for s in raw_samples
    ]

    dataset = EvaluationDataset(samples=samples)

    print("\nRunning RAGAS evaluation (this calls the LLM multiple times)...")
    result = evaluate(dataset=dataset, metrics=metrics)

    df = result.to_pandas()

    def _safe_mean(col):
        if col in df.columns:
            return round(float(df[col].dropna().mean()), 3)
        return None

    aggregate = {
        "context_precision": _safe_mean("llm_context_precision_without_reference"),
        "context_recall":    _safe_mean("context_recall"),
        "faithfulness":      _safe_mean("faithfulness"),
        "answer_relevancy":  _safe_mean("response_relevancy"),
    }

    return aggregate, result, raw_samples


# ── MLflow logging ────────────────────────────────────────────────────────────

def log_to_mlflow(label: str, aggregate: dict, result, raw_samples: list[dict]):
    import mlflow
    from config import EMBEDDING_MODEL, TOP_K, OLLAMA_MODEL

    mlflow.set_tracking_uri(f"sqlite:///{_DB_PATH}")
    mlflow.set_experiment("history-rag")

    with mlflow.start_run(run_name=f"ragas_{label}" if label else "ragas"):
        # Parameters — what was configured for this run
        mlflow.log_param("embedding_model", EMBEDDING_MODEL)
        mlflow.log_param("top_k",           TOP_K)
        mlflow.log_param("llm_model",       OLLAMA_MODEL)
        mlflow.log_param("eval_framework",  "ragas")
        if label:
            mlflow.set_tag("label", label)

        # Aggregate metrics
        for key, val in aggregate.items():
            if val is not None:
                mlflow.log_metric(key, val)

        # Per-case scores as a readable artifact
        df = result.to_pandas()
        lines = ["# RAGAS Eval — Per-Case Results\n"]
        lines.append(df.to_markdown(index=False))
        lines.append("\n\n---\n\n## Full Answers\n")

        for s in raw_samples:
            lines.append(f"### [{s['id']}]  {s['user_input']}\n")
            lines.append("**Answer:**")
            lines.append(s["response"])
            lines.append("")

        mlflow.log_text("\n".join(lines), "ragas_results.md")

    print(f"\n  Logged to MLflow — run label: '{label or 'ragas'}'")


# ── CLI ───────────────────────────────────────────────────────────────────────

def print_report(aggregate: dict):
    print("\n" + "=" * 55)
    print("  RAGAS Evaluation Results")
    print("-" * 55)
    print("  Phase 1 — Retrieval Quality")
    print(f"    Context Precision:  {aggregate['context_precision']:.3f}  (relevant chunks / total retrieved)")
    print(f"    Context Recall:     {aggregate['context_recall']:.3f}   (needed info covered by context)")
    print("  Phase 2 — Generation Quality")
    print(f"    Faithfulness:       {aggregate['faithfulness']:.3f}   (claims grounded in context)")
    print(f"    Answer Relevancy:   {aggregate['answer_relevancy']:.3f}  (answer addresses the query)")
    print("=" * 55)
    print("  Interpretation:")
    print("    1.0 = perfect   |   0.0 = completely wrong")
    print("    Faithfulness < 0.7 → LLM is hallucinating")
    print("    Context Precision < 0.5 → retriever returning noise")
    print("    Context Recall < 0.5 → retriever missing key pages")
    print("=" * 55)
    print("  View full run: mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5001")
    print("=" * 55)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="RAGAS evaluation for History RAG")
    parser.add_argument("--label", default="",  help="Label for this MLflow run")
    parser.add_argument("--k",     default=10, type=int, help="Top-k for retrieval")
    args = parser.parse_args()

    print("\nRunning two-phase RAGAS evaluation...")
    print("  Phase 1: Context Precision + Context Recall")
    print("  Phase 2: Faithfulness + Answer Relevancy\n")

    aggregate, result, raw_samples = run_ragas_eval(k=args.k)
    log_to_mlflow(args.label, aggregate, result, raw_samples)
    print_report(aggregate)
